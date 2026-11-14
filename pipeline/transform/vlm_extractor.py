"""Module d'extraction PDF avec Routage Intelligent vers Vision-Language Model (VLM).

Combine la vitesse de PyMuPDF (fitz) pour le texte natif avec la puissance
multimodale de Gemini Vision pour les pages scannées, images et tableaux complexes.
Inclut le découpage de tableaux Markdown avec préservation des en-têtes.
"""

import io
import logging
import os
from pathlib import Path
from typing import Any

try:
    import pymupdf as fitz
except ImportError:
    try:
        import fitz
    except ImportError:
        fitz = None

logger = logging.getLogger(__name__)

# Prompt détaillé avec consignes strictes d'extraction et structuration des tableaux
VLM_SYSTEM_PROMPT = """Tu es un système expert de Vision et d'Extraction Documentaire pour l'université ENSAH (École Nationale des Sciences Appliquées d'Al-Hoceima).
Tu analyses l'image haute résolution d'une page de document officiel (arabe et/ou français).

CONSIGNES STRICTES D'EXTRACTION :
1. TRANSCRIPTION EXHAUSTIVE ET FIDÈLE :
   - Ne résume pas. Transcris fidèlement l'intégralité du texte (titres, paragraphes, dates, références, en-têtes officiels, cachets, signatures et annotations).
   - Respecte scrupuleusement la langue d'origine (arabe standard, français, bilingue).

2. STRUCTURE DES TABLEAUX (OBLIGATOIRE EN SYNTAXE MARKDOWN) :
   - Tout tableau, grille de notes, planning, calendrier ou liste tabulaire DOIT être converti en TABLEAU MARKDOWN STRICT (| Col 1 | Col 2 | ... |).
   - Pour les cellules fusionnées (comme une ville ou une plage de dates s'appliquant à plusieurs lignes) : RÉPÈTE SYSTÉMATIQUEMENT la valeur sur chaque ligne correspondante. Aucune cellule ne doit rester implicite ou vide.
   - Ne coupe jamais une ligne de tableau.

3. MÉTADONNÉES CLÉS À EXTRAIRE EN TÊTE DE PAGE :
   Produis en haut de ta réponse un bloc de métadonnées clair :
   ### Métadonnées du document :
   - **Titre / Objet** : [Titre exact de l'annonce ou objet du document]
   - **Organisme / Émetteur** : [Ministère, Délégation, Département, Direction de l'ENSAH]
   - **Dates clés** : [Période d'application, dates d'examens ou de campagnes]
   - **Établissements / Filières concernés** : [Repérer impérativement les mentions de l'ENSAH, de son internat/cité universitaire, ou des filières comme GEER, GI, TDIA, GM, GC, CP]
   - **Signataire(s)** : [Nom(s), titre(s), fonction(s) figurant en bas ou sur les cachets]

4. CORPS ET TABLEAU :
   - Insère ensuite la transcription intégrale du document, avec les tableaux complets en syntaxe Markdown.
"""


def render_page_to_jpeg(page, dpi: int = 150) -> bytes:
    """Convertit une page PyMuPDF en image JPEG de qualité optimale pour VLM."""
    pix = page.get_pixmap(dpi=dpi)
    return pix.tobytes("jpeg")


def transcribe_page_with_vlm(
    image_bytes: bytes,
    api_key: str | None = None,
    model: str = "gemini-3.5-flash",
) -> str:
    """Transcrit une image scannée ou un tableau via Gemini Vision (VLM)."""
    key = api_key or os.getenv("GEMINI_API_KEY")
    if not key or not key.strip() or len(key.strip()) < 10:
        logger.warning("Clé GEMINI_API_KEY absente : extraction VLM désactivée.")
        return ""

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=key.strip())
        part = types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg")

        response = client.models.generate_content(
            model=model,
            contents=[VLM_SYSTEM_PROMPT, part],
        )
        return (response.text or "").strip()
    except Exception as exc:
        logger.warning("Erreur lors de l'appel Gemini VLM pour l'image : %s", exc)
        return ""


def transcribe_pdf_with_vlm(
    pdf_bytes: bytes,
    api_key: str | None = None,
    model: str = "gemini-3.5-flash",
) -> str:
    """Transcrit l'intégralité d'un document PDF scanné via Gemini VLM en un seul appel multimodal.

    Envoie le fichier PDF complet (application/pdf) directement à Gemini au lieu de découper
    page par page. Permet au VLM de préserver la continuité des tableaux multi-pages,
    d'associer les en-têtes et signatures de fin, et d'optimiser les quotas et la latence.
    """
    key = api_key or os.getenv("GEMINI_API_KEY")
    if not key or not key.strip() or len(key.strip()) < 10:
        logger.warning("Clé GEMINI_API_KEY absente : extraction VLM désactivée.")
        return ""

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=key.strip())
        part = types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf")

        response = client.models.generate_content(
            model=model,
            contents=[VLM_SYSTEM_PROMPT, part],
        )
        return (response.text or "").strip()
    except Exception as exc:
        logger.warning("Erreur lors de l'appel Gemini VLM pour le PDF complet : %s", exc)
        return ""


def extract_pdf_with_intelligent_routing(
    pdf_source: Path | str | bytes | io.BytesIO,
    min_chars_threshold: int = 40,
    api_key: str | None = None,
    model: str = "gemini-3.5-flash",
    enable_vlm: bool = True,
) -> tuple[str, dict[str, Any]]:
    """Routage Intelligent vers OCR / VLM :

    1. Inspecte le document via PyMuPDF pour détecter la présence de texte natif.
    2. Si toutes les pages ont du texte sélectionnable (>= min_chars_threshold) :
       -> Voie Rapide : Extraction locale native par PyMuPDF (0 appel API, instantané).
    3. Si une ou plusieurs pages sont scannées (< min_chars_threshold) :
       -> Voie VLM : Transmission du DOCUMENT PDF COMPLET en un seul appel à Gemini VLM
          (application/pdf), garantissant la continuité des tableaux et la vision globale.
    """
    if fitz is None:
        logger.warning("PyMuPDF non installé, repli sur extraction minimale.")
        return "", {"error": "pymupdf_missing"}

    if isinstance(pdf_source, (bytes, io.BytesIO)):
        stream_bytes = pdf_source.getvalue() if isinstance(pdf_source, io.BytesIO) else pdf_source
        doc = fitz.open(stream=stream_bytes, filetype="pdf")
    else:
        path = Path(pdf_source)
        if not path.exists():
            return "", {"error": "file_not_found"}
        stream_bytes = path.read_bytes()
        doc = fitz.open(stream=stream_bytes, filetype="pdf")

    total_pages = len(doc)
    native_pages_text: list[str] = []
    scanned_pages = 0

    for idx, page in enumerate(doc, start=1):
        native_text = (page.get_text("text") or "").strip()
        if len(native_text) >= min_chars_threshold:
            native_pages_text.append(f"[Page {idx} (Texte natif)]\n{native_text}")
        else:
            scanned_pages += 1
            if native_text:
                native_pages_text.append(f"[Page {idx}]\n{native_text}")

    doc.close()

    native_count = total_pages - scanned_pages

    # Si le document contient des scans et que le VLM est activé : envoi du PDF COMPLET en 1 appel
    if scanned_pages > 0 and enable_vlm:
        logger.info(
            "Scan détecté (%d/%d page(s) scannée(s)) -> Envoi du document PDF COMPLET à Gemini VLM...",
            scanned_pages,
            total_pages,
        )
        vlm_text = transcribe_pdf_with_vlm(stream_bytes, api_key=api_key, model=model)
        if vlm_text:
            stats = {
                "total_pages": total_pages,
                "native_pages": native_count,
                "scanned_pages": scanned_pages,
                "vlm_pages": scanned_pages,
                "routed_to_vlm": True,
                "vlm_mode": "full_pdf",
            }
            logger.info(
                "Extraction VLM plein PDF réussie pour %d pages (%d scannées)",
                total_pages,
                scanned_pages,
            )
            return vlm_text, stats

    combined_text = "\n\n".join(native_pages_text).strip()
    stats = {
        "total_pages": total_pages,
        "native_pages": native_count,
        "scanned_pages": scanned_pages,
        "vlm_pages": 0,
        "routed_to_vlm": False,
        "vlm_mode": "native",
    }
    logger.info(
        "Extraction PDF terminée : %d pages (Natives: %d, Scannées: %d)",
        total_pages,
        native_count,
        scanned_pages,
    )
    return combined_text, stats


def chunk_markdown_table(table_md: str, max_rows: int = 15) -> list[str]:
    """Principe de Découpage de Tableau (Table Chunking) :

    Si un tableau Markdown dépasse max_rows lignes :
    - Découpe le tableau en blocs de max_rows lignes.
    - Réplique SYSTÉMATIQUEMENT l'en-tête et la ligne séparatrice (|---|---|)
      en tête de chaque chunk.
    Garantit que chaque chunk de tableau conserve le nom et l'alignement de ses colonnes.
    """
    lines = [line.strip() for line in table_md.splitlines() if line.strip()]
    table_lines = [line for line in lines if line.startswith("|") and line.endswith("|")]

    if len(table_lines) < 3:
        # Pas un tableau Markdown complet (moins d'en-tête + séparateur + 1 ligne)
        return [table_md]

    header_line = table_lines[0]
    separator_line = table_lines[1]
    data_rows = table_lines[2:]

    if len(data_rows) <= max_rows:
        return [table_md]

    chunks = []
    for i in range(0, len(data_rows), max_rows):
        batch = data_rows[i : i + max_rows]
        chunk_lines = [header_line, separator_line, *batch]
        chunks.append("\n".join(chunk_lines))

    return chunks
