import hashlib
import zipfile
from pathlib import Path

import pytest

from backend.core import index_bootstrap
from backend.core.index_bootstrap import IndexBootstrapError, ensure_chroma_index


def test_existing_index_is_kept(tmp_path: Path) -> None:
    index = tmp_path / "chroma"
    index.mkdir()
    (index / "chroma.sqlite3").write_bytes(b"index")

    assert ensure_chroma_index(index, archive_url=None) is True


def test_missing_index_without_archive_returns_false(tmp_path: Path) -> None:
    assert ensure_chroma_index(tmp_path / "absent", archive_url=None) is False


def test_index_is_restored_from_nested_zip(tmp_path: Path, monkeypatch) -> None:
    archive = tmp_path / "index.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("export/chroma/chroma.sqlite3", b"index")
        bundle.writestr("export/chroma/segment/data_level0.bin", b"vectors")

    monkeypatch.setattr(
        index_bootstrap, "_download", lambda url, destination: _copy(archive, destination)
    )

    index = tmp_path / "restored"
    assert ensure_chroma_index(index, archive_url="https://example.test/index.zip") is True
    assert (index / "chroma.sqlite3").read_bytes() == b"index"
    assert (index / "segment" / "data_level0.bin").read_bytes() == b"vectors"


def test_archive_checksum_is_verified(tmp_path: Path, monkeypatch) -> None:
    archive = tmp_path / "index.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("chroma.sqlite3", b"index")

    monkeypatch.setattr(
        index_bootstrap, "_download", lambda url, destination: _copy(archive, destination)
    )

    with pytest.raises(IndexBootstrapError):
        ensure_chroma_index(
            tmp_path / "restored",
            archive_url="https://example.test/index.zip",
            expected_sha256="0" * 64,
        )


def test_valid_checksum_is_accepted(tmp_path: Path, monkeypatch) -> None:
    archive = tmp_path / "index.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("chroma.sqlite3", b"index")

    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    monkeypatch.setattr(
        index_bootstrap, "_download", lambda url, destination: _copy(archive, destination)
    )

    assert (
        ensure_chroma_index(
            tmp_path / "restored",
            archive_url="https://example.test/index.zip",
            expected_sha256=digest,
        )
        is True
    )


def _copy(source: Path, destination: Path) -> None:
    destination.write_bytes(source.read_bytes())
