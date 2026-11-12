import logging
import re
from pathlib import Path
from typing import Any

from backend.api.schemas import AskResponse, Source
from backend.core.config import Settings
from backend.core.config import settings as default_settings
from backend.services.llm import GeminiLLM
from backend.services.prompt import NOT_FOUND_ANSWER, build_prompt
from backend.services.types import RetrievedChunk

logger = logging.getLogger(__name__)

# Filières connues à l'ENSAH pour la détection automatique de filtre
KNOWN_FIELDS = [
    "CP1",
    "CP2",
    "AP1",
    "AP2",
    "GI1",
    "GI2",
    "GI3",
    "GEER1",
    "GEER2",
    "GEER3",
    "GC1",
    "GC2",
    "GC3",
    "TDIA1",
    "TDIA2",
    "TDIA3",
    "GM1",
    "GM2",
    "GM3",
]


class RAGError(RuntimeError):
    pass


def _tokenize(text: str) -> list[str]:
    """Tokenisation simple et robuste insensible à la casse pour BM25."""
    return re.findall(r"\w+", text.lower(), re.UNICODE)


def detect_metadata_filters(question: str) -> dict[str, Any] | None:
    """Détecte les filtres de métadonnées pertinents (filière, catégorie) dans la question."""
    q_upper = question.upper()
    for field in KNOWN_FIELDS:
        # Correspondance par mot entier (ex: 'GEER1', 'GI2')
        if re.search(rf"\b{re.escape(field)}\b", q_upper):
            return {"target_field": field}

    q_lower = question.lower()
    if any(k in q_lower for k in ["emploi du temps", "planning"]):
        return {"category": "Emploi du temps"}
    if any(k in q_lower for k in ["examen", "contrôle", "ds"]):
        return {"category": "Examen / Contrôle"}
    if "rattrapage" in q_lower:
        return {"category": "Rattrapage"}
    if "report" in q_lower:
        return {"category": "Report d'évaluation"}

    return None


class RAGService:
    def __init__(self, settings: Settings | None = None, llm: GeminiLLM | None = None) -> None:
        self.settings = settings or default_settings
        self.llm = llm or GeminiLLM(
            api_key=self.settings.gemini_api_key,
            model=self.settings.gemini_model,
        )
        self._embedder = None
        self._bm25_index = None
        self._bm25_doc_ids: list[str] = []
        self._bm25_corpus_size: int = 0

    def _get_embedder(self):
        if self._embedder is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:
                raise RAGError(
                    "sentence-transformers n'est pas installé : pip install -r requirements/rag.txt"
                ) from exc
            self._embedder = SentenceTransformer(self.settings.embedding_model)
        return self._embedder

    def _ensure_bm25_index(self, collection) -> None:
        """Construit ou met à jour l'index lexical BM25 en mémoire à partir de ChromaDB."""
        try:
            from rank_bm25 import BM25Okapi
        except ImportError:
            logger.info("rank-bm25 non installé : recherche BM25 désactivée.")
            return

        total_docs = collection.count()
        if self._bm25_index is not None and self._bm25_corpus_size == total_docs:
            return

        all_items = collection.get(include=["documents"])
        doc_ids = all_items.get("ids") or []
        documents = all_items.get("documents") or []

        if not documents:
            self._bm25_index = None
            self._bm25_doc_ids = []
            self._bm25_corpus_size = 0
            return

        tokenized_corpus = [_tokenize(doc or "") for doc in documents]
        self._bm25_index = BM25Okapi(tokenized_corpus)
        self._bm25_doc_ids = doc_ids
        self._bm25_corpus_size = len(documents)
        logger.info("Index lexical BM25 initialisé avec %d documents.", len(documents))

    def retrieve(
        self,
        question: str,
        top_k: int | None = None,
        filter_metadata: dict[str, Any] | None = None,
        alpha: float = 0.65,
    ) -> list[RetrievedChunk]:
        """
        Recherche Hybride :
        1. Filtre par métadonnées (filière, catégorie) détecté ou fourni.
        2. Recherche Dense (Embeddings ChromaDB) -> score sémantique (similarité cosinus).
        3. Recherche Lexicale (BM25) -> score sur les mots-clés exacts (ex: codes, noms, salles).
        4. Fusion pondérée : Score = alpha * Score_dense + (1 - alpha) * Score_BM25.
        """
        k = top_k or self.settings.top_k
        index_path = Path(self.settings.chroma_path)

        if not index_path.exists():
            logger.info("Index ChromaDB absent : %s", index_path)
            return []

        try:
            import chromadb
        except ImportError as exc:
            raise RAGError(
                "chromadb n'est pas installé : pip install -r requirements/rag.txt"
            ) from exc

        try:
            client = chromadb.PersistentClient(path=str(index_path))
            collection = client.get_collection(self.settings.chroma_collection)

            # Détection de filtre métadonnées
            where_clause = filter_metadata or detect_metadata_filters(question)

            # 1. Recherche Dense Vectorielle
            query_embedding = (
                self._get_embedder()
                .encode(
                    question,
                    normalize_embeddings=True,
                )
                .tolist()
            )

            # On prend un sur-ensemble (3 * k candidats) pour permettre la réorganisation hybride
            candidate_k = min(max(k * 3, 10), max(collection.count(), 1))

            dense_results = None
            if where_clause:
                try:
                    dense_results = collection.query(
                        query_embeddings=[query_embedding],
                        n_results=candidate_k,
                        where=where_clause,
                        include=["documents", "metadatas", "distances"],
                    )
                except Exception as exc:
                    logger.debug(
                        "Recherche filtrée avec where=%s infructueuse : %s", where_clause, exc
                    )

            # Fallback sans filtre si aucun résultat ou pas de filtre
            if not dense_results or not (dense_results.get("ids") or [[]])[0]:
                dense_results = collection.query(
                    query_embeddings=[query_embedding],
                    n_results=candidate_k,
                    include=["documents", "metadatas", "distances"],
                )

            dense_chunks = self._to_chunks(dense_results)
            dense_map: dict[str, RetrievedChunk] = {c.chunk_id: c for c in dense_chunks}

            # 2. Recherche Lexicale BM25
            self._ensure_bm25_index(collection)
            bm25_scores_map: dict[str, float] = {}

            if self._bm25_index is not None and self._bm25_doc_ids:
                q_tokens = _tokenize(question)
                if q_tokens:
                    raw_scores = self._bm25_index.get_scores(q_tokens)
                    max_bm25 = max(raw_scores) if len(raw_scores) > 0 else 0.0
                    # Normalisation min-max des scores BM25 dans [0, 1]
                    for doc_id, score in zip(self._bm25_doc_ids, raw_scores, strict=False):
                        if max_bm25 > 0:
                            bm25_scores_map[doc_id] = round(float(score / max_bm25), 4)
                        else:
                            bm25_scores_map[doc_id] = 0.0

            # 3. Fusion Hybride des Scores
            fused_chunks: list[RetrievedChunk] = []
            for chunk_id, chunk in dense_map.items():
                s_dense = chunk.score if chunk.score is not None else 0.0
                s_bm25 = bm25_scores_map.get(chunk_id, 0.0)

                # Formule hybride : Score = alpha * Dense + (1 - alpha) * BM25
                hybrid_score = round(alpha * s_dense + (1.0 - alpha) * s_bm25, 4)

                fused_chunks.append(
                    RetrievedChunk(
                        chunk_id=chunk.chunk_id,
                        text=chunk.text,
                        title=chunk.title,
                        url=chunk.url,
                        score=hybrid_score,
                    )
                )

            # Tri par score hybride décroissant et sélection du top-k
            fused_chunks.sort(key=lambda c: c.score or 0.0, reverse=True)
            return fused_chunks[:k]

        except RAGError:
            raise
        except Exception as exc:
            raise RAGError(f"Recherche dans ChromaDB impossible : {exc}") from exc

    @staticmethod
    def _to_chunks(results: dict) -> list[RetrievedChunk]:
        ids = (results.get("ids") or [[]])[0]
        documents = (results.get("documents") or [[]])[0]
        metadatas = (results.get("metadatas") or [[]])[0]
        distances = (results.get("distances") or [[]])[0]

        chunks = []
        for chunk_id, document, metadata, distance in zip(
            ids, documents, metadatas, distances, strict=False
        ):
            if not document:
                continue
            metadata = metadata or {}
            score = None if distance is None else round(1 - float(distance), 4)
            chunks.append(
                RetrievedChunk(
                    chunk_id=str(metadata.get("chunk_id") or chunk_id),
                    text=str(document),
                    title=str(metadata.get("title") or ""),
                    url=str(metadata.get("source_url") or metadata.get("url") or ""),
                    score=score,
                )
            )
        return chunks

    @staticmethod
    def _to_sources(chunks: list[RetrievedChunk]) -> list[Source]:
        sources = []
        seen_urls = set()
        for chunk in chunks:
            if not chunk.url or chunk.url in seen_urls:
                continue
            seen_urls.add(chunk.url)
            sources.append(
                Source(
                    title=chunk.title or chunk.url,
                    url=chunk.url,
                    chunk_id=chunk.chunk_id,
                    score=chunk.score,
                )
            )
        return sources

    def _is_relevant(self, chunk: RetrievedChunk) -> bool:
        if chunk.score is None:
            return True
        return chunk.score >= self.settings.rag_min_score

    def ask(self, question: str, top_k: int | None = None) -> AskResponse:
        chunks = [chunk for chunk in self.retrieve(question, top_k) if self._is_relevant(chunk)]
        if not chunks:
            return AskResponse(answer=NOT_FOUND_ANSWER, sources=[], found=False)

        answer = self.llm.generate(build_prompt(question, chunks))
        return AskResponse(
            answer=answer,
            sources=self._to_sources(chunks),
            found=True,
            model=self.llm.model,
        )
