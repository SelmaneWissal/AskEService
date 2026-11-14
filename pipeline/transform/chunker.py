"""Module de découpage (Chunking) du corpus — AskEService.

Lit les fiches nettoyées (MinIO ``askeservice-clean`` ou fallback local), enrichit le
texte avec le corps de l'annonce et le contenu des PDF, puis produit des chunks avec
des métadonnées traçables pour l'indexation ChromaDB.
"""

import hashlib
import json
import logging
import re
import tempfile
from pathlib import Path
from typing import Any

from pipeline.config import PipelineSettings

logger = logging.getLogger(__name__)

DEFAULT_MAX_WORDS = 500
DEFAULT_OVERLAP_WORDS = 80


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


def _metadata_value(record: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = record.get(key)
        if value not in (None, ""):
            return str(value)
    return ""


def build_chunks(
    record: dict[str, Any],
    max_words: int = DEFAULT_MAX_WORDS,
    overlap_words: int = DEFAULT_OVERLAP_WORDS,
) -> list[dict[str, Any]]:
    """Transforme un document en liste de chunks avec métadonnées traçables."""
    text = str(record.get("text") or "")
    url = _metadata_value(record, "source_url", "url")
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
                "date": _metadata_value(record, "date", "publication_date"),
                "category": str(record.get("category") or ""),
                "target_field": str(record.get("target_field") or ""),
                "module_or_subject": str(record.get("module_or_subject") or ""),
                "event_date": str(record.get("event_date") or ""),
                "deadline": str(record.get("deadline") or ""),
                "language": str(record.get("language") or "unknown"),
                "collected_at": _metadata_value(record, "cleaned_at", "date"),
                "content_hash": hashlib.sha256(piece.encode("utf-8")).hexdigest(),
                "text": piece,
            }
        )
    return chunks


def extract_pdf_text(pdf_path: Path) -> str:
    """Extrait le texte d'un PDF avec routage intelligent (natif → VLM pour les scans).

    Tente d'abord le routage intelligent via ``vlm_extractor`` (PyMuPDF natif pour
    les pages texte, Gemini VLM pour les pages scannées / tableaux complexes).
    En cas d'indisponibilité du VLM, retombe sur PyMuPDF seul puis pypdf.
    """
    if not pdf_path.exists():
        return ""

    # ── Routage intelligent (natif + VLM pour les scans) ──────────────────────
    try:
        from pipeline.transform.vlm_extractor import extract_pdf_with_intelligent_routing

        text, stats = extract_pdf_with_intelligent_routing(
            pdf_path,
            min_chars_threshold=40,
            enable_vlm=True,
        )
        if stats.get("routed_to_vlm"):
            logger.info(
                "Extraction VLM utilisée pour %s : %d page(s) VLM / %d page(s) native(s).",
                pdf_path.name,
                stats.get("vlm_pages", 0),
                stats.get("native_pages", 0),
            )
        if text:
            return text
    except Exception as exc:
        logger.warning(
            "Routage VLM indisponible pour %s, fallback PyMuPDF/pypdf : %s",
            pdf_path.name,
            exc,
        )

    # ── Fallback 1 : PyMuPDF seul (sans VLM) ──────────────────────────────────
    try:
        import fitz
    except ImportError:
        fitz = None  # type: ignore[assignment]

    if fitz is not None:
        try:
            document = fitz.open(str(pdf_path))
            try:
                pages = [page.get_text("text").strip() for page in document]
            finally:
                document.close()
            text = "\n\n".join(
                f"[Page {index}] {page}" for index, page in enumerate(pages, start=1) if page
            )
            if text:
                return text
        except Exception as exc:
            logger.warning("Extraction PyMuPDF impossible pour %s : %s", pdf_path.name, exc)

    # ── Fallback 2 : pypdf ─────────────────────────────────────────────────────
    try:
        from pypdf import PdfReader
    except ImportError:
        return ""

    try:
        reader = PdfReader(str(pdf_path))
        pages_text = []
        for index, page in enumerate(reader.pages, start=1):
            content = (page.extract_text() or "").strip()
            if content:
                pages_text.append(f"[Page {index}] {content}")
        return "\n\n".join(pages_text)
    except Exception as exc:
        logger.warning("Extraction pypdf impossible pour %s : %s", pdf_path.name, exc)
        return ""


def _get_lake(settings: PipelineSettings):
    try:
        from pipeline.storage.minio_client import MinIODataLake

        return MinIODataLake(settings)
    except Exception as exc:
        logger.info("MinIO indisponible pour le chunking : %s", exc)
        return None


def _load_raw_catalog(settings: PipelineSettings, lake) -> dict[str, dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if lake is not None:
        try:
            items = lake.get_json(lake.bucket_raw, "metadata_corpus_20pages.json") or []
        except Exception as exc:
            logger.warning("Catalogue brut MinIO indisponible : %s", exc)

    if not items:
        local_path = settings.raw_dir / "metadata_corpus_20pages.json"
        if local_path.exists():
            try:
                items = json.loads(local_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                logger.warning("Catalogue brut local illisible (%s) : %s", local_path, exc)

    return {str(item.get("id_news")): item for item in items if item.get("id_news")}


def _load_clean_records(settings: PipelineSettings, lake) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []

    if lake is not None:
        try:
            keys = lake.list_keys(lake.bucket_clean, prefix="documents/")
            for key in keys:
                data = lake.get_json(lake.bucket_clean, key)
                if isinstance(data, dict):
                    records.append(data)
        except Exception as exc:
            logger.warning("Fiches propres MinIO indisponibles : %s", exc)

    local_docs = settings.clean_dir / "documents"
    if local_docs.exists():
        for path in sorted(local_docs.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                logger.warning("Fiche propre illisible (%s) : %s", path, exc)
                continue
            if isinstance(data, dict):
                records.append(data)

    records = _dedupe_documents(records)
    if records:
        return records

    return _load_legacy_records(settings)


def _load_legacy_records(settings: PipelineSettings) -> list[dict[str, Any]]:
    records = []
    for path in sorted(settings.clean_dir.glob("*/*.json")):
        if path.parent.name == "documents":
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            logger.warning("Fiche propre legacy illisible (%s) : %s", path, exc)
            continue
        if isinstance(data, dict) and data.get("text"):
            records.append(data)

    if records:
        logger.info("Fallback corpus local legacy : %d fiche(s) trouvée(s).", len(records))
    return records


def _dedupe_documents(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_key: dict[str, dict[str, Any]] = {}
    for record in records:
        key = str(record.get("doc_id") or record.get("source_url") or record.get("url") or "")
        if not key:
            continue
        by_key[key] = record
    return list(by_key.values())


def _resolve_pdf_text(
    record: dict[str, Any],
    raw_item: dict[str, Any],
    settings: PipelineSettings,
    lake,
) -> str:
    attachments = record.get("attached_pdfs") or raw_item.get("attached_pdfs") or []
    filename = record.get("pdf_filename") or ""
    if not filename and attachments:
        filename = str(attachments[0].get("filename") or "")

    minio_key = record.get("pdf_minio_key") or raw_item.get("pdf_minio_key") or ""
    if not minio_key and filename:
        minio_key = f"pdfs/{filename}"

    for candidate in (
        settings.raw_dir / "pdfs" / filename if filename else None,
        settings.raw_dir / filename if filename else None,
    ):
        if candidate is not None and candidate.exists():
            return extract_pdf_text(candidate)

    if lake is not None and minio_key:
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                target = Path(tmp_dir) / Path(minio_key).name
                if lake.download_file(lake.bucket_raw, minio_key, target):
                    return extract_pdf_text(target)
        except Exception as exc:
            logger.warning("PDF MinIO indisponible (%s) : %s", minio_key, exc)

    return ""


def _enrich_record(
    record: dict[str, Any],
    raw_by_id: dict[str, dict[str, Any]],
    settings: PipelineSettings,
    lake,
) -> dict[str, Any]:
    doc_id = str(record.get("doc_id") or "")
    news_id = doc_id.removeprefix("notice_") if doc_id.startswith("notice_") else ""
    raw_item = raw_by_id.get(news_id, {}) if news_id else {}

    enriched = dict(record)
    enriched["source_url"] = (
        record.get("source_url")
        or raw_item.get("news_url")
        or raw_item.get("detail_url")
        or record.get("url")
        or ""
    )
    body_text = str(record.get("body_text") or raw_item.get("body_text") or "").strip()

    if not body_text and not news_id:
        enriched["text"] = str(record.get("text") or "").strip()
        return enriched

    pdf_text = _resolve_pdf_text(record, raw_item, settings, lake)
    header = "\n".join(
        line
        for line in (
            f"Titre: {record.get('title') or ''}",
            f"Auteur: {record.get('author') or record.get('professor') or ''}",
            f"Date de publication: {record.get('date') or record.get('publication_date') or ''}",
            f"Catégorie: {record.get('category') or ''}",
            f"Filière: {record.get('target_field') or ''}",
            f"Module: {record.get('module_or_subject') or ''}",
            f"Professeur: {record.get('professor') or ''}",
            f"Date de l'événement: {record.get('event_date') or ''}",
            f"Échéance: {record.get('deadline') or ''}",
            f"Résumé: {record.get('summary') or ''}",
        )
        if line.split(":", 1)[1].strip()
    )

    sections = [header] if header else []
    if body_text:
        sections.append(body_text)
    if pdf_text:
        sections.append(pdf_text)

    enriched["text"] = "\n\n".join(sections).strip()
    return enriched


def _document_key(record: dict[str, Any]) -> str:
    key = str(record.get("doc_id") or "")
    if not key:
        url = _metadata_value(record, "source_url", "url")
        key = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12] if url else "source"
    return re.sub(r"[^A-Za-z0-9_.-]", "_", key)


def _save_chunks(
    settings: PipelineSettings,
    lake,
    document_key: str,
    chunks: list[dict[str, Any]],
) -> Path:
    target_dir = settings.chunks_dir / "documents"
    target_dir.mkdir(parents=True, exist_ok=True)
    local_path = target_dir / f"{document_key}.json"
    local_path.write_text(json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8")

    if lake is not None:
        try:
            lake.put_json(lake.bucket_chunks, f"documents/{document_key}.json", chunks)
        except Exception as exc:
            logger.warning("Upload MinIO des chunks impossible (%s) : %s", document_key, exc)

    return local_path


def chunk_all(settings: PipelineSettings | None = None) -> list[str]:
    """Découpe les fiches propres en chunks traçables (MinIO + copie locale)."""
    settings = settings or PipelineSettings.from_env()
    lake = _get_lake(settings)
    if lake is not None:
        try:
            lake.ensure_buckets()
        except Exception as exc:
            logger.info("Buckets MinIO non vérifiés : %s", exc)
    raw_by_id = _load_raw_catalog(settings, lake)
    records = _load_clean_records(settings, lake)

    if not records:
        logger.warning(
            "Aucune fiche propre à découper (MinIO %s ou %s).",
            settings.minio_bucket_clean,
            settings.clean_dir,
        )
        return []

    saved: list[str] = []
    for record in records:
        enriched = _enrich_record(record, raw_by_id, settings, lake)
        chunks = build_chunks(
            enriched,
            max_words=settings.chunk_max_words,
            overlap_words=settings.chunk_overlap_words,
        )
        if not chunks:
            logger.warning("Aucun chunk produit pour %s.", _document_key(enriched))
            continue
        saved.append(str(_save_chunks(settings, lake, _document_key(enriched), chunks)))

    logger.info(
        "%d fiche(s) découpée(s), %d fichier(s) de chunks produit(s).", len(records), len(saved)
    )
    return saved


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    chunk_all()
