import json
from pathlib import Path

import pytest

from pipeline.config import PipelineSettings
from pipeline.transform.chunker import build_chunks, chunk_all, chunk_text, extract_pdf_text


def test_chunk_text_uses_overlap() -> None:
    text = " ".join(f"mot{index}" for index in range(10))

    chunks = chunk_text(text, max_words=4, overlap_words=2)

    assert len(chunks) == 4
    assert chunks[0].split() == ["mot0", "mot1", "mot2", "mot3"]
    assert chunks[1].split()[0] == "mot2"
    assert chunks[-1].split()[-1] == "mot9"


def test_chunk_text_handles_empty_text() -> None:
    assert chunk_text("") == []


def test_chunk_text_rejects_invalid_overlap() -> None:
    with pytest.raises(ValueError):
        chunk_text("un deux trois", max_words=2, overlap_words=2)


def test_build_chunks_produces_traceable_metadata() -> None:
    record = {
        "url": "https://example.ma/demarche-042",
        "title": "Titre de la démarche",
        "language": "fr",
        "cleaned_at": "2026-11-20T10:00:00+00:00",
        "text": " ".join(f"mot{index}" for index in range(10)),
    }

    chunks = build_chunks(record, max_words=6, overlap_words=1)

    assert len(chunks) == 2
    assert chunks[0]["source_url"] == record["url"]
    assert chunks[0]["title"] == record["title"]
    assert chunks[0]["chunk_id"].endswith("_000")
    assert chunks[1]["chunk_id"].endswith("_001")
    assert chunks[0]["content_hash"] != chunks[1]["content_hash"]


def test_build_chunks_propagates_notice_metadata() -> None:
    record = {
        "doc_id": "notice_42",
        "source_url": "https://ensah.ma/news?idNews=42",
        "title": "Examen de mécanique",
        "author": "Pr. Exemple",
        "date": "2026-11-08",
        "category": "Examen / Contrôle",
        "target_field": "GI2",
        "module_or_subject": "Mécanique des fluides",
        "event_date": "2026-12-12",
        "deadline": "2026-12-01",
        "language": "fr",
        "cleaned_at": "2026-11-08T10:00:00+00:00",
        "text": "L'examen aura lieu le 12 décembre.",
    }

    chunks = build_chunks(record, max_words=20, overlap_words=0)

    assert len(chunks) == 1
    assert chunks[0]["chunk_id"] == "notice_42_000"
    assert chunks[0]["source_url"] == record["source_url"]
    assert chunks[0]["category"] == record["category"]
    assert chunks[0]["target_field"] == "GI2"
    assert chunks[0]["deadline"] == "2026-12-01"


def test_chunk_all_uses_legacy_clean_records(tmp_path: Path, monkeypatch) -> None:
    clean_dir = tmp_path / "clean" / "2026-11-07"
    clean_dir.mkdir(parents=True)
    record = {
        "title": "FAQ e-Services",
        "url": "https://example.ma/faq",
        "text": "Question : comment se connecter ? Réponse : avec le CNE.",
        "language": "fr",
        "cleaned_at": "2026-11-07T10:00:00+00:00",
    }
    (clean_dir / "faq.json").write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setattr("pipeline.transform.chunker._get_lake", lambda settings: None)

    saved = chunk_all(PipelineSettings(data_dir=tmp_path, scrape_urls=[]))

    assert len(saved) == 1
    chunks = json.loads(Path(saved[0]).read_text(encoding="utf-8"))
    assert chunks[0]["source_url"] == record["url"]
    assert chunks[0]["title"] == record["title"]


def test_chunk_all_enriches_notice_with_raw_catalog(tmp_path: Path, monkeypatch) -> None:
    docs_dir = tmp_path / "clean" / "documents"
    docs_dir.mkdir(parents=True)
    notice = {
        "doc_id": "notice_42",
        "title": "Examen de mécanique",
        "author": "Pr. Exemple",
        "date": "2026-11-08",
        "category": "Examen / Contrôle",
        "target_field": "GI2",
        "text": "Titre: Examen de mécanique",
    }
    (docs_dir / "notice_42.json").write_text(json.dumps(notice), encoding="utf-8")

    raw_dir = tmp_path / "raw"
    raw_dir.mkdir(parents=True)
    raw_catalog = [
        {
            "id_news": "42",
            "news_url": "https://ensah.ma/news?idNews=42",
            "body_text": "L'examen aura lieu le 12 décembre à 15h.",
            "attached_pdfs": [],
        }
    ]
    (raw_dir / "metadata_corpus_20pages.json").write_text(
        json.dumps(raw_catalog),
        encoding="utf-8",
    )
    monkeypatch.setattr("pipeline.transform.chunker._get_lake", lambda settings: None)

    saved = chunk_all(PipelineSettings(data_dir=tmp_path, scrape_urls=[]))

    assert len(saved) == 1
    chunks = json.loads(Path(saved[0]).read_text(encoding="utf-8"))
    assert chunks[0]["source_url"] == "https://ensah.ma/news?idNews=42"
    assert "12 décembre" in chunks[0]["text"]


def test_extract_pdf_text_reads_content(tmp_path: Path) -> None:
    fitz = pytest.importorskip("fitz")
    pdf_path = tmp_path / "document.pdf"
    document = fitz.open()
    try:
        page = document.new_page()
        page.insert_text((72, 72), "Documents requis pour le retrait du dossier.")
        document.save(str(pdf_path))
    finally:
        document.close()

    text = extract_pdf_text(pdf_path)

    assert "Documents requis" in text


def test_chunk_all_enriches_notice_with_local_pdf(tmp_path: Path, monkeypatch) -> None:
    fitz = pytest.importorskip("fitz")
    pdf_dir = tmp_path / "raw" / "pdfs"
    pdf_dir.mkdir(parents=True)
    pdf_path = pdf_dir / "news_42_document.pdf"
    document = fitz.open()
    try:
        page = document.new_page()
        page.insert_text((72, 72), "Contenu officiel du document joint.")
        document.save(str(pdf_path))
    finally:
        document.close()

    docs_dir = tmp_path / "clean" / "documents"
    docs_dir.mkdir(parents=True)
    notice = {
        "doc_id": "notice_42",
        "title": "Retrait de dossier",
        "pdf_filename": "news_42_document.pdf",
        "text": "Titre: Retrait de dossier",
    }
    (docs_dir / "notice_42.json").write_text(json.dumps(notice), encoding="utf-8")

    raw_dir = tmp_path / "raw"
    (raw_dir / "metadata_corpus_20pages.json").write_text(
        json.dumps(
            [
                {
                    "id_news": "42",
                    "news_url": "https://ensah.ma/news?idNews=42",
                    "body_text": "Annonce de retrait de dossier.",
                    "attached_pdfs": [{"filename": "news_42_document.pdf"}],
                }
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("pipeline.transform.chunker._get_lake", lambda settings: None)

    saved = chunk_all(PipelineSettings(data_dir=tmp_path, scrape_urls=[]))

    chunks = json.loads(Path(saved[0]).read_text(encoding="utf-8"))
    assert "Contenu officiel du document joint." in chunks[0]["text"]
