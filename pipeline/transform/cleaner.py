"""
Module de nettoyage et de préparation du corpus — AskEService.
Extrait le texte des documents PDF collectés, le nettoie et le fusionne
avec les métadonnées extraites des pages HTML pour constituer un corpus
propre prêt pour l'indexation RAG.
"""

import json
import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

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


def detect_language(text: str) -> str:
    """Détecte la langue principale du texte (fr, ar, en, etc.)."""
    if len(text) < 20:
        return "unknown"

    try:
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

    # Extraction du texte des PDFs attachés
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

    # Construction du document RAG structuré avec métadonnées contextuelles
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
    Point d'entrée de la tâche clean_pages du DAG :
    1. Traite le catalogue des notifications et extrait le texte de tous les PDFs associés.
    2. Nettoie les éventuelles pages HTML brutes isolées.
    3. Produit le corpus propre consolidé (data/clean/corpus_rag.json).
    """
    settings = settings or PipelineSettings.from_env()
    clean_dir = settings.clean_dir
    raw_dir = settings.raw_dir
    clean_docs_dir = clean_dir / "documents"

    clean_docs_dir.mkdir(parents=True, exist_ok=True)
    cleaned_files: list[str] = []

    # 1. Vérification du fichier de métadonnées consolidé (issu du scraper)
    metadata_candidates = [
        raw_dir / "metadata_corpus_20pages.json",
        clean_dir / "notifications.json",
    ]

    corpus_items: list[dict[str, Any]] = []
    for candidate in metadata_candidates:
        if candidate.exists():
            try:
                corpus_items = json.loads(candidate.read_text(encoding="utf-8"))
                logger.info(
                    "Chargement des métadonnées depuis %s (%d éléments)",
                    candidate,
                    len(corpus_items),
                )
                break
            except Exception as exc:
                logger.warning("Erreur lecture %s : %s", candidate, exc)

    cleaned_corpus: list[dict[str, Any]] = []

    if corpus_items:
        logger.info("Nettoyage et extraction PDF de %d avis...", len(corpus_items))
        for item in corpus_items:
            cleaned_record = clean_notification_item(item, raw_dir=raw_dir)
            cleaned_corpus.append(cleaned_record)

            # Sauvegarde unitaire
            single_path = clean_docs_dir / f"{cleaned_record['doc_id']}.json"
            single_path.write_text(
                json.dumps(cleaned_record, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            cleaned_files.append(str(single_path))

        # Sauvegarde consolidée du corpus RAG
        corpus_file = clean_dir / "corpus_rag.json"
        corpus_file.write_text(
            json.dumps(cleaned_corpus, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        cleaned_files.append(str(corpus_file))
        logger.info(
            "Corpus RAG nettoyé généré : %s avec %d documents.",
            corpus_file,
            len(cleaned_corpus),
        )

    # 2. Nettoyage des éventuels fichiers HTML bruts résiduels
    raw_html_files = sorted(raw_dir.glob("*/*.html")) + sorted(raw_dir.glob("*.html"))
    for html_file in raw_html_files:
        if "notification" in html_file.name or "news" in html_file.name:
            continue  # Déjà pris en compte par le corpus structuré
        try:
            target_path = clean_raw_file(html_file, settings)
            cleaned_files.append(str(target_path))
        except Exception as exc:
            logger.warning("Erreur nettoyage fichier %s : %s", html_file, exc)

    logger.info("Total des fichiers nettoyés produits : %d", len(cleaned_files))
    return cleaned_files


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    clean_all()
