import json
import logging
import re
from datetime import UTC, datetime
from pathlib import Path

from bs4 import BeautifulSoup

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
    if len(text) < 20:
        return "unknown"

    try:
        from langdetect import LangDetectException, detect
    except ImportError:
        return "unknown"

    try:
        return detect(text)
    except LangDetectException:
        return "unknown"


def clean_html(html: str, url: str = "") -> dict[str, str]:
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


def clean_all(settings: PipelineSettings | None = None) -> list[str]:
    settings = settings or PipelineSettings.from_env()
    raw_files = sorted(settings.raw_dir.glob("*/*.html"))

    if not raw_files:
        logger.warning("Aucune page brute dans %s.", settings.raw_dir)
        return []

    cleaned = [str(clean_raw_file(path, settings)) for path in raw_files]
    logger.info("%d page(s) nettoyée(s).", len(cleaned))
    return cleaned
