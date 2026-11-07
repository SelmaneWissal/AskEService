import hashlib
import json
import logging
from pathlib import Path

from pipeline.config import PipelineSettings

logger = logging.getLogger(__name__)

DEFAULT_MAX_WORDS = 500
DEFAULT_OVERLAP_WORDS = 60


def chunk_text(
    text: str,
    max_words: int = DEFAULT_MAX_WORDS,
    overlap_words: int = DEFAULT_OVERLAP_WORDS,
) -> list[str]:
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
    record: dict,
    max_words: int = DEFAULT_MAX_WORDS,
    overlap_words: int = DEFAULT_OVERLAP_WORDS,
) -> list[dict]:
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
                "section": "",
                "language": str(record.get("language") or "unknown"),
                "collected_at": str(record.get("cleaned_at") or ""),
                "content_hash": hashlib.sha256(piece.encode("utf-8")).hexdigest(),
                "text": piece,
            }
        )
    return chunks


def chunk_clean_file(clean_path: Path, settings: PipelineSettings) -> Path:
    record = json.loads(clean_path.read_text(encoding="utf-8"))
    chunks = build_chunks(record)
    target_dir = settings.chunks_dir / clean_path.parent.name
    target_dir.mkdir(parents=True, exist_ok=True)
    chunks_path = target_dir / f"{clean_path.stem}.json"
    chunks_path.write_text(
        json.dumps(chunks, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return chunks_path


def chunk_all(settings: PipelineSettings | None = None) -> list[str]:
    settings = settings or PipelineSettings.from_env()
    clean_files = sorted(settings.clean_dir.glob("*/*.json"))

    if not clean_files:
        logger.warning("Aucun fichier propre dans %s.", settings.clean_dir)
        return []

    chunked = [str(chunk_clean_file(path, settings)) for path in clean_files]
    logger.info("%d fichier(s) découpé(s).", len(chunked))
    return chunked
