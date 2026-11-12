"""
Module de nettoyage et de préparation du corpus — AskEService.
Nettoie les pages HTML brutes, structure les annonces par lot (Batching LLM)
et enregistre chaque avis structuré dans PostgreSQL avec le lien vers son PDF dans MinIO.
Génère également les données nettoyées dans MinIO (askeservice-clean).
"""

import contextlib
import hashlib
import json
import logging
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup
from pypdf import PdfReader

from pipeline.config import PipelineSettings

logger = logging.getLogger(__name__)

REMOVED_TAGS = (
    "script",
    "style",
    "noscript",
    "nav",
    "header",
    "footer",
    "form",
    "aside",
    "iframe",
)
WHITESPACE_RE = re.compile(r"\s+")


def extract_item_news_id(item: dict[str, Any]) -> str:
    """Extrait de manière robuste et déterministe l'identifiant unique d'une annonce."""
    if item.get("id_news"):
        return str(item["id_news"])

    news_url = item.get("news_url") or ""
    if "idNews=" in news_url:
        q = parse_qs(urlparse(news_url).query)
        if q.get("idNews"):
            return str(q["idNews"][0])

    detail_url = item.get("detail_url") or ""
    if "idNotif=" in detail_url:
        q = parse_qs(urlparse(detail_url).query)
        if q.get("idNotif"):
            return f"notif_{q['idNotif'][0]}"

    pdfs = item.get("attached_pdfs", [])
    if pdfs and pdfs[0].get("filename"):
        m = re.search(r"news_(\d+)_", pdfs[0]["filename"])
        if m:
            return m.group(1)

    title = str(item.get("title") or "")
    date_str = str(item.get("date") or "")
    h = hashlib.md5((title + date_str).encode("utf-8")).hexdigest()
    return f"notif_{h[:8]}"


def detect_language(text: str) -> str:
    """Détecte la langue principale du texte (fr, ar, en, etc.)."""
    if len(text) < 20:
        return "unknown"

    try:
        # pyrefly: ignore[missing-import]
        from langdetect import detect

        return detect(text)
    except Exception:
        return "fr"


def clean_html(html: str, url: str = "") -> dict[str, str]:
    """Nettoie une page HTML brute en retirant scripts, styles et balises de navigation."""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else ""

    for tag in soup.find_all(REMOVED_TAGS):
        tag.decompose()

    main = soup.find("main") or soup.find("article") or soup.body or soup
    text = WHITESPACE_RE.sub(" ", main.get_text(separator=" ")).strip()

    return {
        "title": title,
        "url": url,
        "text": text,
        "language": detect_language(text),
        "cleaned_at": datetime.now(UTC).isoformat(),
    }


def clean_raw_file(raw_path: Path, settings: PipelineSettings) -> Path:
    """Nettoie un fichier HTML unitaire et le sauvegarde dans clean/."""
    html = raw_path.read_text(encoding="utf-8")
    metadata_path = raw_path.with_suffix(".meta.json")
    url = raw_path.stem

    if metadata_path.exists():
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        url = metadata.get("url", url)

    record = clean_html(html, url=url)
    target_dir = settings.clean_dir / raw_path.parent.name
    target_dir.mkdir(parents=True, exist_ok=True)
    clean_path = target_dir / f"{raw_path.stem}.json"
    clean_path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return clean_path


def extract_pdf_text(pdf_path: Path) -> str:
    """Extrait le texte brut paginé d'un document PDF avec pypdf."""
    if not pdf_path.exists():
        return ""

    try:
        reader = PdfReader(str(pdf_path))
        pages_text: list[str] = []
        for idx, page in enumerate(reader.pages):
            page_content = page.extract_text() or ""
            cleaned_page = WHITESPACE_RE.sub(" ", page_content).strip()
            if cleaned_page:
                pages_text.append(f"[Page {idx + 1}] {cleaned_page}")
        return "\n\n".join(pages_text)
    except Exception as exc:
        logger.warning("Erreur lors de l'extraction PDF de %s : %s", pdf_path.name, exc)
        return ""


def clean_notification_item(
    item: dict[str, Any],
    raw_dir: Path,
) -> dict[str, Any]:
    """
    Fusionne les métadonnées de l'annonce HTML avec le texte extrait de ses PDF
    pour créer une unité documentaire riche pour le système RAG.
    """
    title = (item.get("title") or "").strip()
    sender = (item.get("sender") or "").strip()
    author = (item.get("author") or sender).strip()
    date = (item.get("date") or "").strip()
    body_text = WHITESPACE_RE.sub(" ", item.get("body_text") or "").strip()
    source_url = item.get("news_url") or item.get("detail_url") or ""

    pdf_texts = []
    attached_pdfs = item.get("attached_pdfs", [])

    for att in attached_pdfs:
        pdf_path_str = att.get("local_path")
        if pdf_path_str:
            p = Path(pdf_path_str)
            if not p.is_absolute():
                p = raw_dir / "pdfs" / p.name
            if p.exists():
                text = extract_pdf_text(p)
                if text:
                    pdf_texts.append(
                        f"--- Document PDF joint : {att.get('original_docname', p.name)} ---\n{text}"
                    )

    combined_pdf_text = "\n\n".join(pdf_texts)

    content_blocks = [
        f"Avis / Notification e-Services : {title}",
        f"Auteur / Expéditeur : {author}",
        f"Date de publication : {date}",
    ]
    if body_text and body_text != title:
        content_blocks.append(f"Texte de l'annonce : {body_text}")
    if combined_pdf_text:
        content_blocks.append(f"Contenu officiel extrait des pièces jointes :\n{combined_pdf_text}")

    full_document_text = "\n\n".join(content_blocks)
    doc_id = f"notif_{abs(hash(title + date)) % 1000000:06d}"

    return {
        "doc_id": doc_id,
        "title": title,
        "author": author,
        "sender": sender,
        "date": date,
        "source_url": source_url,
        "page_number": item.get("page", 1),
        "has_pdf": len(pdf_texts) > 0,
        "pdf_count": len(attached_pdfs),
        "language": detect_language(full_document_text),
        "text": full_document_text,
        "pdf_raw_text": combined_pdf_text,
        "announcement_body": body_text,
        "cleaned_at": datetime.now(UTC).isoformat(),
    }


def clean_all(settings: PipelineSettings | None = None) -> list[str]:
    """
    Tâche principale de nettoyage et de structuration du Milestone 2 :
    1. Récupère le catalogue d'annonces brutes depuis MinIO (ou local).
    2. Identifie les nouveaux avis via PostgreSQL (mode incrémental).
    3. Traite les annonces par lots (Batching de 15) avec structuration LLM (catégorie, filière, professeur...).
    4. Persiste les données structurées dans PostgreSQL (table 'structured_notices').
    5. Sauvegarde le catalogue propre structuré dans MinIO (askeservice-clean).
    """
    settings = settings or PipelineSettings.from_env()
    clean_dir = settings.clean_dir
    raw_dir = settings.raw_dir
    clean_docs_dir = clean_dir / "documents"

    clean_docs_dir.mkdir(parents=True, exist_ok=True)
    cleaned_files: list[str] = []

    # 1. Initialisation de MinIO et PostgreSQL
    from pipeline.storage.database import (
        get_all_structured_notices,
        get_existing_structured_ids,
        init_db,
        upsert_structured_notices,
    )
    from pipeline.storage.minio_client import MinIODataLake
    from pipeline.transform.llm_structurer import structure_notices_batch

    lake = MinIODataLake(settings)
    lake.ensure_buckets()

    try:
        init_db()
    except Exception as exc:
        logger.warning(
            "Connexion PostgreSQL indisponible (continuation en mode MinIO pur) : %s", exc
        )

    # 2. Chargement du catalogue brut depuis MinIO ou copie locale
    corpus_items: list[dict[str, Any]] = []
    with contextlib.suppress(Exception):
        corpus_items = lake.get_json(lake.bucket_raw, "metadata_corpus_20pages.json") or []

    if not corpus_items:
        local_candidate = raw_dir / "metadata_corpus_20pages.json"
        if local_candidate.exists():
            corpus_items = json.loads(local_candidate.read_text(encoding="utf-8"))

    if not corpus_items:
        logger.warning("Aucun avis brut à traiter dans MinIO raw ou local.")
        return cleaned_files

    logger.info("Total avis bruts récupérés : %d", len(corpus_items))

    # Normalisation préalable des identifiants réels
    for item in corpus_items:
        item["id_news"] = extract_item_news_id(item)

    # 3. Filtrage incrémental via PostgreSQL
    existing_pg_ids = get_existing_structured_ids()
    new_items = [item for item in corpus_items if item["id_news"] not in existing_pg_ids]
    logger.info(
        "Filtrage incrémental PostgreSQL : %d nouveaux avis à structurer (%d déjà présents).",
        len(new_items),
        len(existing_pg_ids),
    )

    # 4. Traitement par lot (Batching de 15) avec structuration LLM
    structured_results: list[dict[str, Any]] = []
    batch_size = 15

    for i in range(0, len(new_items), batch_size):
        batch = new_items[i : i + batch_size]
        logger.info(
            "Traitement du lot %d/%d (%d annonces)...",
            (i // batch_size) + 1,
            (len(new_items) + batch_size - 1) // batch_size,
            len(batch),
        )
        batch_structured = structure_notices_batch(batch)
        structured_results.extend(batch_structured)

        # Insertion progressive dans PostgreSQL
        try:
            upsert_structured_notices(batch_structured)
        except Exception as exc:
            logger.warning("Erreur lors de l'insertion PostgreSQL : %s", exc)

        # Pause préventive pour respecter confortablement les quotas d'appels LLM (15 RPM)
        time.sleep(3)

    # 5. Sauvegarde consolidée dans MinIO askeservice-clean
    # Synchronisation directe depuis PostgreSQL (source de vérité relationnelle et dédoublonnée)
    all_clean_catalog = get_all_structured_notices()
    if not all_clean_catalog:
        existing_clean_catalog = lake.get_json(lake.bucket_clean, "structured_notices.json") or []
        existing_keys = {item.get("id_news") for item in existing_clean_catalog}
        all_clean_catalog = [
            n for n in structured_results if n.get("id_news") not in existing_keys
        ] + existing_clean_catalog

    lake.put_json(lake.bucket_clean, "structured_notices.json", all_clean_catalog)
    logger.info(
        "Catalogue propre structuré synchronisé dans s3://%s/structured_notices.json (%d avis au total).",
        lake.bucket_clean,
        len(all_clean_catalog),
    )

    # Sauvegarde locale de compatibilité
    clean_catalog_local = clean_dir / "structured_notices.json"
    clean_catalog_local.write_text(
        json.dumps(all_clean_catalog, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    cleaned_files.append(str(clean_catalog_local))

    # Sauvegarde des fiches documentaires pour le chunker
    raw_by_id = {str(item.get("id_news")): item for item in corpus_items if item.get("id_news")}
    for record in all_clean_catalog:
        raw_item = raw_by_id.get(str(record.get("id_news")), {})
        attached_pdfs = raw_item.get("attached_pdfs") or []
        source_url = raw_item.get("news_url") or raw_item.get("detail_url") or ""
        body_text = raw_item.get("body_text") or ""

        doc_file = clean_docs_dir / f"notice_{record['id_news']}.json"
        doc_file.write_text(
            json.dumps(
                {
                    "doc_id": f"notice_{record['id_news']}",
                    "title": record.get("title", ""),
                    "author": record.get("professor", ""),
                    "date": record.get("publication_date", ""),
                    "category": record.get("category", ""),
                    "target_field": record.get("target_field", ""),
                    "module_or_subject": record.get("module_or_subject", ""),
                    "event_date": record.get("event_date", ""),
                    "deadline": record.get("deadline", ""),
                    "summary": record.get("summary", ""),
                    "extra_info": record.get("extra_info", {}),
                    "source_url": source_url,
                    "body_text": body_text,
                    "attached_pdfs": attached_pdfs,
                    "cleaned_at": record.get("cleaned_at", ""),
                    "text": (
                        f"Titre: {record.get('title')}\n"
                        f"Filière: {record.get('target_field')}\n"
                        f"Catégorie: {record.get('category')}\n"
                        f"Module: {record.get('module_or_subject')}\n"
                        f"Professeur: {record.get('professor')}\n"
                        f"Date publication: {record.get('publication_date')}\n"
                        f"Date événement: {record.get('event_date')}\n"
                        f"Résumé: {record.get('summary')}"
                    ),
                    "has_pdf": record.get("has_pdf", False),
                    "pdf_filename": record.get("pdf_filename"),
                    "pdf_minio_key": record.get("pdf_minio_key"),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        cleaned_files.append(str(doc_file))

    logger.info(
        "Nettoyage et structuration terminés : %d avis structurés dans PostgreSQL et MinIO.",
        len(all_clean_catalog),
    )
    return cleaned_files


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    clean_all()
