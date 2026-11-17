from __future__ import annotations

import hashlib
import logging
import shutil
import tarfile
import tempfile
import zipfile
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

CHUNK_SIZE = 1024 * 1024
INDEX_MARKER = "chroma.sqlite3"


class IndexBootstrapError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(CHUNK_SIZE), b""):
            digest.update(block)
    return digest.hexdigest()


def _download(url: str, destination: Path) -> None:
    with requests.get(url, stream=True, timeout=180) as response:
        response.raise_for_status()
        with destination.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                if chunk:
                    handle.write(chunk)


def _validate_target(root: Path, target: Path, name: str) -> None:
    resolved = target.resolve()
    if resolved != root and root not in resolved.parents:
        raise IndexBootstrapError(f"Entrée d'archive invalide : {name}")


def _extract_zip(archive: Path, destination: Path) -> None:
    root = destination.resolve()
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.infolist():
            _validate_target(root, destination / member.filename, member.filename)
        bundle.extractall(destination)


def _extract_tar(archive: Path, destination: Path) -> None:
    root = destination.resolve()
    with tarfile.open(archive) as bundle:
        for member in bundle.getmembers():
            _validate_target(root, destination / member.name, member.name)
        bundle.extractall(destination)


def _extract(archive: Path, destination: Path) -> None:
    if zipfile.is_zipfile(archive):
        _extract_zip(archive, destination)
        return
    if tarfile.is_tarfile(archive):
        _extract_tar(archive, destination)
        return
    raise IndexBootstrapError("Archive d'index non reconnue (zip ou tar attendu).")


def _find_index_root(extracted: Path) -> Path:
    matches = list(extracted.rglob(INDEX_MARKER))
    if not matches:
        return extracted
    return matches[0].parent


def ensure_chroma_index(
    chroma_path: str | Path,
    archive_url: str | None,
    expected_sha256: str | None = None,
) -> bool:
    """Restaure l'index ChromaDB depuis une archive privée s'il est absent."""
    path = Path(chroma_path)
    if (path / INDEX_MARKER).exists():
        return True
    if not archive_url:
        return False

    logger.info("Index ChromaDB absent : téléchargement de l'archive configurée.")
    with tempfile.TemporaryDirectory(prefix="askeservice-index-") as temp_dir:
        temp = Path(temp_dir)
        archive = temp / "chroma-index-archive"
        _download(archive_url, archive)

        if expected_sha256:
            actual = _sha256(archive)
            if actual.lower() != expected_sha256.lower():
                raise IndexBootstrapError("Empreinte SHA-256 de l'archive d'index invalide.")

        extracted = temp / "extracted"
        extracted.mkdir()
        _extract(archive, extracted)

        index_root = _find_index_root(extracted)
        if not (index_root / INDEX_MARKER).exists():
            raise IndexBootstrapError("L'archive ne contient pas un index ChromaDB valide.")

        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            shutil.rmtree(path)
        shutil.copytree(index_root, path)

    logger.info("Index ChromaDB restauré dans %s.", path)
    return True
