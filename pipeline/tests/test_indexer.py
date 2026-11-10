import json
from pathlib import Path

import pytest

pytest.importorskip("chromadb")

from pipeline.config import PipelineSettings
from pipeline.indexing.indexer import embed_and_index, load_chunks
from pipeline.transform.chunker import build_chunks


def fake_encoder(texts: list[str]) -> list[list[float]]:
    return [
        [float(len(text) % 7), float(sum(ord(char) for char in text) % 11), 1.0] for text in texts
    ]


def write_chunks(tmp_path: Path, records: list[dict]) -> None:
    chunks_dir = tmp_path / "chunks" / "documents"
    chunks_dir.mkdir(parents=True, exist_ok=True)
    for record in records:
        (chunks_dir / f"{record['doc_id']}.json").write_text(
            json.dumps(build_chunks(record, max_words=50, overlap_words=0)),
            encoding="utf-8",
        )


def make_settings(tmp_path: Path) -> PipelineSettings:
    return PipelineSettings(
        data_dir=tmp_path,
        scrape_urls=[],
        chroma_path=tmp_path / "index" / "chroma",
        chroma_collection="test_chunks",
    )


def make_record(doc_id: str, text: str) -> dict:
    return {
        "doc_id": doc_id,
        "source_url": f"https://example.ma/{doc_id}",
        "title": f"Titre {doc_id}",
        "language": "fr",
        "text": text,
    }


def test_embed_and_index_is_incremental(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("pipeline.indexing.indexer._load_chunks_from_minio", lambda settings: [])
    record = make_record("notice_1", "L'examen de mécanique aura lieu le 12 décembre.")
    write_chunks(tmp_path, [record])
    settings = make_settings(tmp_path)

    first = embed_and_index(settings, encoder=fake_encoder)
    second = embed_and_index(settings, encoder=fake_encoder)

    assert first["chunks"] == 1
    assert first["indexed"] == 1
    assert second["indexed"] == 0
    assert second["unchanged"] == 1
    assert second["index_size_bytes"] > 0

    import chromadb

    client = chromadb.PersistentClient(path=str(settings.chroma_path))
    collection = client.get_collection(settings.chroma_collection)
    results = collection.query(
        query_embeddings=[fake_encoder(["examen mécanique"])[0]],
        n_results=1,
        include=["metadatas", "documents"],
    )

    assert results["ids"][0] == ["notice_1_000"]
    assert results["metadatas"][0][0]["source_url"] == "https://example.ma/notice_1"


def test_embed_and_index_prunes_stale_chunks(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("pipeline.indexing.indexer._load_chunks_from_minio", lambda settings: [])
    write_chunks(tmp_path, [make_record("notice_1", "Premier avis.")])
    settings = make_settings(tmp_path)
    embed_and_index(settings, encoder=fake_encoder)

    chunks_dir = tmp_path / "chunks" / "documents"
    for path in chunks_dir.glob("*.json"):
        path.unlink()
    write_chunks(tmp_path, [make_record("notice_2", "Deuxième avis.")])

    stats = embed_and_index(settings, encoder=fake_encoder, prune=True)

    import chromadb

    client = chromadb.PersistentClient(path=str(settings.chroma_path))
    collection = client.get_collection(settings.chroma_collection)
    remaining = collection.get(include=["metadatas"])

    assert stats["pruned"] == 1
    assert remaining["ids"] == ["notice_2_000"]


def test_load_chunks_deduplicates_by_chunk_id(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("pipeline.indexing.indexer._load_chunks_from_minio", lambda settings: [])
    write_chunks(tmp_path, [make_record("notice_1", "Un seul avis.")])
    settings = make_settings(tmp_path)

    chunks = load_chunks(settings)

    assert [chunk["chunk_id"] for chunk in chunks] == ["notice_1_000"]
