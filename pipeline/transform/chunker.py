"""
Module de découpage (Chunking) du corpus — AskEService.
À implémenter dans le Milestone 3 : ingestion PDF (PyMuPDF / OCR),
enrichissement avec les métadonnées PostgreSQL, puis chunking et embedding.
"""

import hashlib
import logging
from typing import Any

from pipeline.config import PipelineSettings

logger = logging.getLogger(__name__)

DEFAULT_MAX_WORDS = 500
DEFAULT_OVERLAP_WORDS = 60


def chunk_text(
    text: str,
    max_words: int = DEFAULT_MAX_WORDS,
    overlap_words: int = DEFAULT_OVERLAP_WORDS,
) -> list[str]:
    """Découpe un texte en morceaux de max_words mots avec chevauchement overlap_words."""
    if max_words <= 0:
        raise ValueError("max_words doit être strictement positif")
    if overlap_words < 0 or overlap_words >= max_words:
        raise ValueError("overlap_words doit être compris entre 0 et max_words - 1")

    words = text.split()
    if not words:
        return []

    step = max_words - overlap_words
    chunks = []
    for start in range(0, len(words), step):
        piece = words[start : start + max_words]
        if not piece:
            break
        chunks.append(" ".join(piece))
        if start + max_words >= len(words):
            break
    return chunks


def build_chunks(
    record: dict[str, Any],
    max_words: int = DEFAULT_MAX_WORDS,
    overlap_words: int = DEFAULT_OVERLAP_WORDS,
) -> list[dict[str, Any]]:
    """
    Transforme un document JSON en liste de chunks avec métadonnées traçables.
    Utilisé par les tests unitaires et sera enrichi au Milestone 3.
    """
    text = str(record.get("text") or "")
    url = str(record.get("source_url") or record.get("url") or "")
    doc_id = str(record.get("doc_id") or "")
    base_id = doc_id or (hashlib.sha256(url.encode("utf-8")).hexdigest()[:12] if url else "source")

    chunks = []
    for index, piece in enumerate(chunk_text(text, max_words, overlap_words)):
        chunks.append(
            {
                "chunk_id": f"{base_id}_{index:03d}",
                "source_url": url,
                "title": str(record.get("title") or ""),
                "author": str(record.get("author") or ""),
                "date": str(record.get("date") or ""),
                "language": str(record.get("language") or "unknown"),
                "collected_at": str(record.get("cleaned_at") or ""),
                "content_hash": hashlib.sha256(piece.encode("utf-8")).hexdigest(),
                "text": piece,
            }
        )
    return chunks


def chunk_all(settings: PipelineSettings | None = None) -> list[str]:
    """
    Tâche de chunking — À implémenter au Milestone 3.
    Lira les notice_*.json depuis MinIO askeservice-clean/documents/,
    ingérera les PDF (PyMuPDF / OCR selon routage),
    enrichira chaque chunk avec les métadonnées PostgreSQL (category, target_field, professor…),
    puis sauvegardera les chunks dans MinIO askeservice-chunks/.
    """
    logger.info("chunk_all() : implémentation prévue au Milestone 3 (PDF + embedding).")
    return []
