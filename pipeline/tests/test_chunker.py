import pytest

from pipeline.transform.chunker import build_chunks, chunk_text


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
