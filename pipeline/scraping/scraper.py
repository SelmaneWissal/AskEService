import hashlib
import json
import logging
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests

from pipeline.config import PipelineSettings

logger = logging.getLogger(__name__)

ESERVICES_INTERNAL_MARKER = "/apps/eservices/internal/"


def requires_authentication(url: str) -> bool:
    return ESERVICES_INTERNAL_MARKER in url


def slugify_url(url: str) -> str:
    parsed = urlparse(url)
    raw = f"{parsed.netloc}{parsed.path}".strip("/") or "page"
    slug = "".join(char if char.isalnum() else "-" for char in raw.lower())
    cleaned = "-".join(part for part in slug.split("-") if part)
    return cleaned[:120] or "page"


def robots_allowed(url: str, settings: PipelineSettings) -> bool:
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"

    try:
        response = requests.get(
            robots_url,
            timeout=settings.timeout_seconds,
            headers={"User-Agent": settings.user_agent},
        )
    except requests.RequestException as exc:
        logger.warning("robots.txt inaccessible (%s) : %s", robots_url, exc)
        return False

    if response.status_code >= 500:
        logger.warning("robots.txt indisponible (%s) : HTTP %s", robots_url, response.status_code)
        return False

    if response.status_code >= 400:
        logger.warning("robots.txt absent (%s) : HTTP %s", robots_url, response.status_code)
        return True

    parser = RobotFileParser()
    parser.parse(response.text.splitlines())
    return parser.can_fetch(settings.user_agent, url)


def build_session(settings: PipelineSettings) -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": settings.user_agent})

    if settings.eservices_session_cookie:
        session.headers["Cookie"] = settings.eservices_session_cookie
        logger.info("Session e-Services configurée à partir du cookie local.")
        return session

    if settings.eservices_username and settings.eservices_password:
        response = session.post(
            settings.eservices_login_url,
            data={
                "login": settings.eservices_username,
                "password": settings.eservices_password,
            },
            timeout=settings.timeout_seconds,
            allow_redirects=True,
        )
        response.raise_for_status()
        if 'id="login"' in response.text:
            raise PermissionError(
                "Connexion e-Services échouée : vérifiez ESERVICES_USERNAME et ESERVICES_PASSWORD."
            )
        logger.info("Connexion e-Services réussie.")

    return session


def fetch_page(
    url: str,
    settings: PipelineSettings,
    session: requests.Session | None = None,
) -> dict[str, str]:
    if requires_authentication(url) and not settings.has_eservices_credentials:
        raise PermissionError(
            "Identifiants e-Services absents : renseignez ESERVICES_USERNAME/ESERVICES_PASSWORD "
            "ou ESERVICES_SESSION_COOKIE dans .env."
        )

    if not robots_allowed(url, settings):
        raise PermissionError(f"robots.txt interdit la collecte : {url}")

    http = session or build_session(settings)
    response = http.get(url, timeout=settings.timeout_seconds)
    response.raise_for_status()

    if requires_authentication(url) and 'id="login"' in response.text:
        raise PermissionError(
            "La session e-Services n'est pas authentifiée : la page de connexion a été renvoyée."
        )

    return {
        "url": url,
        "status_code": str(response.status_code),
        "content_type": response.headers.get("Content-Type", ""),
        "html": response.text,
        "collected_at": datetime.now(UTC).isoformat(),
        "content_hash": hashlib.sha256(response.content).hexdigest(),
    }


def save_raw(page: dict[str, str], settings: PipelineSettings) -> Path:
    date_prefix = page["collected_at"][:10]
    target_dir = settings.raw_dir / date_prefix
    target_dir.mkdir(parents=True, exist_ok=True)

    slug = slugify_url(page["url"])
    html_path = target_dir / f"{slug}.html"
    html_path.write_text(page["html"], encoding="utf-8")

    metadata = {key: value for key, value in page.items() if key != "html"}
    metadata_path = target_dir / f"{slug}.meta.json"
    metadata_path.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return html_path


def scrape(settings: PipelineSettings | None = None) -> list[str]:
    settings = settings or PipelineSettings.from_env()

    if not settings.scrape_urls:
        logger.warning("SCRAPE_URLS est vide : aucune page à collecter.")
        return []

    session = requests.Session()
    session.headers.update({"User-Agent": settings.user_agent})
    auth_ready = settings.has_eservices_credentials
    if auth_ready:
        try:
            session = build_session(settings)
        except (PermissionError, requests.RequestException) as exc:
            logger.error("Initialisation de la session e-Services impossible : %s", exc)
            auth_ready = False

    saved_paths = []
    errors = 0
    for index, url in enumerate(settings.scrape_urls):
        if requires_authentication(url) and not auth_ready:
            errors += 1
            logger.error("Page interne ignorée faute d'authentification e-Services : %s", url)
            continue
        if index > 0:
            time.sleep(settings.delay_seconds)
        try:
            page = fetch_page(url, settings, session=session)
            saved_paths.append(str(save_raw(page, settings)))
        except (PermissionError, requests.RequestException) as exc:
            errors += 1
            logger.error("Échec de collecte pour %s : %s", url, exc)

    if errors and not saved_paths:
        raise RuntimeError(f"Aucune page collectée ({errors} erreur(s)).")

    logger.info("%d page(s) collectée(s).", len(saved_paths))
    return saved_paths
