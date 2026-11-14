"""Tests unitaires pour pipeline.transform.vlm_extractor.

Couvre :
- chunk_markdown_table : découpage de tableaux Markdown avec préservation des en-têtes
- extract_pdf_with_intelligent_routing : routage natif vs VLM (via mocks)
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from pipeline.transform.vlm_extractor import (
    chunk_markdown_table,
    extract_pdf_with_intelligent_routing,
    render_page_to_jpeg,
    transcribe_pdf_with_vlm,
)

# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

HEADER = "| Ville | Date début | Date fin |"
SEPARATOR = "|-------|------------|----------|"


def _make_table(n_rows: int) -> str:
    """Génère un tableau Markdown avec n_rows lignes de données."""
    lines = [HEADER, SEPARATOR]
    for i in range(1, n_rows + 1):
        lines.append(f"| Ville {i} | 2026-01-{i:02d} | 2026-01-{i + 1:02d} |")
    return "\n".join(lines)


# ──────────────────────────────────────────────────────────────────────────────
# chunk_markdown_table
# ──────────────────────────────────────────────────────────────────────────────


class TestChunkMarkdownTable:
    def test_small_table_no_split(self) -> None:
        """Un tableau avec 5 lignes (< max_rows=15) doit produire 1 seul chunk."""
        table = _make_table(5)
        chunks = chunk_markdown_table(table, max_rows=15)
        assert len(chunks) == 1
        assert HEADER in chunks[0]
        assert SEPARATOR in chunks[0]

    def test_large_table_splits_correctly(self) -> None:
        """Un tableau avec 20 lignes, max_rows=10 → 2 chunks."""
        table = _make_table(20)
        chunks = chunk_markdown_table(table, max_rows=10)
        assert len(chunks) == 2

    def test_every_chunk_preserves_header(self) -> None:
        """Chaque chunk doit contenir l'en-tête et le séparateur."""
        table = _make_table(25)
        chunks = chunk_markdown_table(table, max_rows=10)
        for chunk in chunks:
            assert HEADER in chunk, "L'en-tête doit être répété dans chaque chunk"
            assert SEPARATOR in chunk, "Le séparateur doit être répété dans chaque chunk"

    def test_no_data_rows_returns_original(self) -> None:
        """Un tableau header+séparateur seulement (< 3 lignes pipe) → retourne le texte tel quel."""
        table = f"{HEADER}\n{SEPARATOR}"
        chunks = chunk_markdown_table(table, max_rows=10)
        # 2 lignes seulement (< 3) → retourné comme chunk unique par la fonction
        assert len(chunks) == 1
        assert chunks[0] == table

    def test_empty_string_returns_original(self) -> None:
        """Une chaîne vide retourne le texte tel quel (1 chunk vide)."""
        chunks = chunk_markdown_table("", max_rows=10)
        # Pas de lignes → retourne [table_md] = [""]
        assert len(chunks) == 1
        assert chunks[0] == ""

    def test_non_table_text_returns_as_single_chunk(self) -> None:
        """Du texte brut sans pipes doit être retourné comme un seul chunk."""
        text = "Ceci est un texte ordinaire sans tableau."
        chunks = chunk_markdown_table(text, max_rows=10)
        assert len(chunks) == 1
        assert chunks[0] == text

    def test_exact_boundary(self) -> None:
        """Un tableau avec exactement max_rows lignes → 1 chunk (pas de split)."""
        table = _make_table(10)
        chunks = chunk_markdown_table(table, max_rows=10)
        assert len(chunks) == 1


# ──────────────────────────────────────────────────────────────────────────────
# render_page_to_jpeg & transcribe_pdf_with_vlm
# ──────────────────────────────────────────────────────────────────────────────


class TestTranscribePdfWithVlm:
    def test_missing_api_key_returns_empty(self) -> None:
        """Sans clé API, retourne une chaîne vide sans erreur."""
        with patch.dict("os.environ", {}, clear=True):
            result = transcribe_pdf_with_vlm(b"%PDF-mock", api_key="")
            assert result == ""

    def test_successful_vlm_call(self) -> None:
        """Simule un appel réussi à l'API Gemini avec le PDF complet."""
        mock_response = MagicMock()
        mock_response.text = "| Nom | Note |\n|---|---|\n| Ali | 18 |"

        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response

        with (
            patch("google.genai.Client", return_value=mock_client),
            patch("google.genai.types.Part.from_bytes") as mock_part,
        ):
            mock_part.return_value = MagicMock()
            result = transcribe_pdf_with_vlm(b"%PDF-mock", api_key="valid-test-key-12345")

        assert result == mock_response.text
        mock_client.models.generate_content.assert_called_once()


class TestRenderPageToJpeg:
    def test_returns_bytes(self) -> None:
        """render_page_to_jpeg doit retourner des bytes non vides."""
        # Crée une page fitz minimale via un document en mémoire
        try:
            import fitz
        except ImportError:
            pytest.skip("pymupdf non installé")

        doc = fitz.open()  # document vide en mémoire
        page = doc.new_page(width=200, height=100)
        result = render_page_to_jpeg(page, dpi=72)
        assert isinstance(result, bytes)
        assert len(result) > 0
        doc.close()


# ──────────────────────────────────────────────────────────────────────────────
# extract_pdf_with_intelligent_routing
# ──────────────────────────────────────────────────────────────────────────────


def _make_fake_page(text: str) -> MagicMock:
    """Simule une page fitz avec get_text() retournant `text`."""
    page = MagicMock()
    page.get_text.return_value = text
    # render_to_pixmap / get_pixmap → non utilisé quand text est suffisant
    return page


def _make_fake_fitz_doc(pages_texts: list[str]):
    """Simule un document fitz avec plusieurs pages."""
    mock_doc = MagicMock()
    mock_pages = [_make_fake_page(t) for t in pages_texts]
    mock_doc.__enter__ = MagicMock(return_value=mock_doc)
    mock_doc.__exit__ = MagicMock(return_value=False)
    mock_doc.__iter__ = MagicMock(return_value=iter(mock_pages))
    mock_doc.__len__ = MagicMock(return_value=len(mock_pages))
    mock_doc.page_count = len(mock_pages)

    def load_page(i: int):
        return mock_pages[i]

    mock_doc.load_page = load_page
    return mock_doc


class TestIntelligentRouting:
    def test_file_not_found(self) -> None:
        """Si le fichier n'existe pas, retourne une erreur explicite."""
        _text, stats = extract_pdf_with_intelligent_routing(Path("unexisting_file_12345.pdf"))
        assert stats.get("error") == "file_not_found"

    def test_uses_native_text_when_present(self) -> None:
        """Quand le texte natif est suffisant (≥ seuil), le VLM ne doit pas être appelé."""
        rich_text = "A" * 200  # largement > min_chars_threshold=40

        fake_doc = _make_fake_fitz_doc([rich_text])

        with (
            patch("pipeline.transform.vlm_extractor.fitz") as mock_fitz,
            patch("pipeline.transform.vlm_extractor.transcribe_pdf_with_vlm") as mock_vlm,
        ):
            mock_fitz.open.return_value = fake_doc
            _text, stats = extract_pdf_with_intelligent_routing(
                b"%PDF-mock",
                min_chars_threshold=40,
                enable_vlm=True,
                api_key="fake-key",
            )

        mock_vlm.assert_not_called()
        assert stats["native_pages"] == 1
        assert stats["vlm_pages"] == 0
        assert not stats["routed_to_vlm"]

    def test_calls_vlm_full_pdf_when_scan_detected(self) -> None:
        """Quand une page scannée est détectée, le VLM est appelé avec le PDF COMPLET."""
        scan_text = ""  # Page scannée : pas de texte natif

        fake_doc = _make_fake_fitz_doc([scan_text])
        vlm_response = "| Col A | Col B |\n|-------|-------|\n| val 1 | val 2 |"

        with (
            patch("pipeline.transform.vlm_extractor.fitz") as mock_fitz,
            patch(
                "pipeline.transform.vlm_extractor.transcribe_pdf_with_vlm",
                return_value=vlm_response,
            ) as mock_vlm,
        ):
            mock_fitz.open.return_value = fake_doc
            text, stats = extract_pdf_with_intelligent_routing(
                b"%PDF-mock",
                min_chars_threshold=40,
                enable_vlm=True,
                api_key="fake-key",
            )

        mock_vlm.assert_called_once_with(b"%PDF-mock", api_key="fake-key", model="gemini-3.5-flash")
        assert stats["vlm_pages"] == 1
        assert stats["scanned_pages"] == 1
        assert stats["native_pages"] == 0
        assert stats["routed_to_vlm"]
        assert stats["vlm_mode"] == "full_pdf"
        assert vlm_response in text

    def test_vlm_disabled_skips_vlm_call(self) -> None:
        """Avec enable_vlm=False, même une page scannée ne déclenche pas le VLM."""
        fake_doc = _make_fake_fitz_doc([""])  # page vide = scan

        with (
            patch("pipeline.transform.vlm_extractor.fitz") as mock_fitz,
            patch("pipeline.transform.vlm_extractor.transcribe_pdf_with_vlm") as mock_vlm,
        ):
            mock_fitz.open.return_value = fake_doc
            _text, stats = extract_pdf_with_intelligent_routing(
                b"%PDF-mock",
                min_chars_threshold=40,
                enable_vlm=False,
            )

        mock_vlm.assert_not_called()
        assert stats["vlm_pages"] == 0
        assert stats["scanned_pages"] == 1
        assert not stats["routed_to_vlm"]

    def test_mixed_pages_routes_full_pdf(self) -> None:
        """Un PDF avec 1 page texte + 1 page scan → envoi du PDF entier au VLM pour conserver le contexte."""
        pages = ["A" * 200, ""]  # page texte + page scan

        fake_doc = _make_fake_fitz_doc(pages)
        vlm_resp = "Contenu global extrait du PDF complet"

        with (
            patch("pipeline.transform.vlm_extractor.fitz") as mock_fitz,
            patch(
                "pipeline.transform.vlm_extractor.transcribe_pdf_with_vlm",
                return_value=vlm_resp,
            ) as mock_vlm,
        ):
            mock_fitz.open.return_value = fake_doc
            text, stats = extract_pdf_with_intelligent_routing(
                b"%PDF-mock",
                min_chars_threshold=40,
                enable_vlm=True,
                api_key="fake-key",
            )

        mock_vlm.assert_called_once()
        assert stats["total_pages"] == 2
        assert stats["scanned_pages"] == 1
        assert stats["routed_to_vlm"]
        assert stats["vlm_mode"] == "full_pdf"
        assert text == vlm_resp
