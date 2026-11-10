"""Indexation des chunks dans ChromaDB avec embeddings multilingues.

Le module est volontairement léger à l'import : ``sentence-transformers`` et
``chromadb`` ne sont chargés qu'au moment de l'indexation, ce qui permet aux tests
d'injecter un encodeur factice sans télécharger de modèle.
"""

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pipeline.config import PipelineSettings

logger = logging.getLogger(__name__)

BATCH_SIZE = 32
METADATA_FIELDS = (
    "chunk_id",
    "source_url",
    "title",
    "author",
    "date",
    "category",
    "target_field",
    "module_or_subject",
    "event_date",
    "deadline",
    "language",
    "collected_at",
    "content_hash",
)

Encoder = Callable[[list[str]], list[list[float]]]


class IndexingError(RuntimeError):
    """Erreur bloquante lors de la construction de l'index vectoriel."""


def _load_chunks_from_minio(settings: PipelineSettings) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    try:
        from pipeline.storage.minio_client import MinIODataLake

        lake = MinIODataLake(settings)
        keys = lake.list_keys(lake.bucket_chunks, prefix="documents/")
        for key in keys:
            data = lake.get_json(lake.bucket_chunks, key)
            if isinstance(data, list):
                chunks.extend(item for item in data if isinstance(item, dict))
    except Exception as exc:
        logger.warning("Chunks MinIO indisponibles, fallback local : %s", exc)
    return chunks


def _load_chunks_from_local(settings: PipelineSettings) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    if not settings.chunks_dir.exists():
        return chunks

    for path in sorted(settings.chunks_dir.glob("**/*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            logger.warning("Fichier de chunks illisible (%s) : %s", path, exc)
            continue
        if isinstance(data, list):
            chunks.extend(item for item in data if isinstance(item, dict))
        elif isinstance(data, dict):
            chunks.append(data)
    return chunks


def load_chunks(settings: PipelineSettings) -> list[dict[str, Any]]:
    """Charge les chunks depuis MinIO puis complète avec les fichiers locaux."""
    by_id: dict[str, dict[str, Any]] = {}
    for chunk in _load_chunks_from_local(settings) + _load_chunks_from_minio(settings):
        chunk_id = str(chunk.get("chunk_id") or "")
        text = str(chunk.get("text") or "")
        if not chunk_id or not text:
            continue
        by_id[chunk_id] = chunk
    return list(by_id.values())


def _build_metadata(chunk: dict[str, Any]) -> dict[str, str]:
    return {field: str(chunk.get(field) or "") for field in METADATA_FIELDS}


def build_default_encoder(model_name: str) -> Encoder:
    """Construit l'encodeur Sentence Transformers (même modèle que le backend)."""
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise IndexingError(
            "sentence-transformers n'est pas installé : pip install -r requirements/rag.txt"
        ) from exc

    model = SentenceTransformer(model_name)

    def encode(texts: list[str]) -> list[list[float]]:
        embeddings = model.encode(
            texts,
            batch_size=BATCH_SIZE,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return embeddings.tolist()

    return encode


def _directory_size(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def embed_and_index(
    settings: PipelineSettings | None = None,
    encoder: Encoder | None = None,
    prune: bool = False,
) -> dict[str, Any]:
    """Calcule les embeddings et met à jour la collection ChromaDB.

    Seuls les chunks dont le ``content_hash`` a changé sont réencodés. Les identifiants
    absents du corpus courant ne sont supprimés que si ``prune=True``.
    """
    settings = settings or PipelineSettings.from_env()
    chunks = load_chunks(settings)
    stats: dict[str, Any] = {
        "chunks": len(chunks),
        "indexed": 0,
        "unchanged": 0,
        "pruned": 0,
        "collection": settings.chroma_collection,
        "path": str(settings.chroma_path),
        "index_size_bytes": 0,
    }

    if not chunks:
        logger.warning(
            "Aucun chunk à indexer (MinIO %s ou %s).",
            settings.minio_bucket_chunks,
            settings.chunks_dir,
        )
        return stats

    try:
        import chromadb
    except ImportError as exc:
        raise IndexingError(
            "chromadb n'est pas installé : pip install -r requirements/rag.txt"
        ) from exc

    settings.chroma_path.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(settings.chroma_path))
    collection = client.get_or_create_collection(
        name=settings.chroma_collection,
        metadata={"hnsw:space": "cosine"},
    )

    existing = collection.get(include=["metadatas"])
    existing_hashes = {
        str(chunk_id): str((metadata or {}).get("content_hash") or "")
        for chunk_id, metadata in zip(
            existing.get("ids") or [],
            existing.get("metadatas") or [],
            strict=False,
        )
    }

    changed = [
        chunk
        for chunk in chunks
        if existing_hashes.get(str(chunk["chunk_id"])) != str(chunk.get("content_hash") or "")
    ]
    stats["unchanged"] = len(chunks) - len(changed)

    if changed:
        encoder = encoder or build_default_encoder(settings.embedding_model)
        for start in range(0, len(changed), BATCH_SIZE):
            batch = changed[start : start + BATCH_SIZE]
            texts = [str(chunk["text"]) for chunk in batch]
            embeddings = encoder(texts)
            collection.upsert(
                ids=[str(chunk["chunk_id"]) for chunk in batch],
                documents=texts,
                embeddings=embeddings,
                metadatas=[_build_metadata(chunk) for chunk in batch],
            )
            stats["indexed"] += len(batch)
            logger.info("Indexation : %d/%d chunk(s).", stats["indexed"], len(changed))

    if prune:
        current_ids = {str(chunk["chunk_id"]) for chunk in chunks}
        stale_ids = [chunk_id for chunk_id in existing_hashes if chunk_id not in current_ids]
        if stale_ids:
            collection.delete(ids=stale_ids)
            stats["pruned"] = len(stale_ids)

    stats["index_size_bytes"] = _directory_size(settings.chroma_path)
    logger.info(
        "Index ChromaDB '%s' à jour : %d chunk(s), %d réindexé(s), %d inchangé(s), %d supprimé(s).",
        settings.chroma_collection,
        stats["chunks"],
        stats["indexed"],
        stats["unchanged"],
        stats["pruned"],
    )
    return stats


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    embed_and_index()
