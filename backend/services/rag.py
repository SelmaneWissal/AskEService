import logging
from pathlib import Path

from backend.api.schemas import AskResponse, Source
from backend.core.config import Settings
from backend.core.config import settings as default_settings
from backend.services.llm import GeminiLLM
from backend.services.prompt import NOT_FOUND_ANSWER, build_prompt
from backend.services.types import RetrievedChunk

logger = logging.getLogger(__name__)


class RAGError(RuntimeError):
    pass


class RAGService:
    def __init__(self, settings: Settings | None = None, llm: GeminiLLM | None = None) -> None:
        self.settings = settings or default_settings
        self.llm = llm or GeminiLLM(
            api_key=self.settings.gemini_api_key,
            model=self.settings.gemini_model,
        )
        self._embedder = None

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

    def retrieve(self, question: str, top_k: int | None = None) -> list[RetrievedChunk]:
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
            query_embedding = (
                self._get_embedder()
                .encode(
                    question,
                    normalize_embeddings=True,
                )
                .tolist()
            )
            results = collection.query(
                query_embeddings=[query_embedding],
                n_results=k,
                include=["documents", "metadatas", "distances"],
            )
        except RAGError:
            raise
        except Exception as exc:
            raise RAGError(f"Recherche dans ChromaDB impossible : {exc}") from exc

        return self._to_chunks(results)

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
