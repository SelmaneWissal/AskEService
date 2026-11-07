from pathlib import Path

import pytest

from pipeline.config import PipelineSettings
from pipeline.scraping.scraper import (
    build_session,
    fetch_page,
    requires_authentication,
    scrape,
)

INTERNAL_URL = "https://ensah.ma/apps/eservices/internal/members/etudiant/rechercheCours.php"
PUBLIC_URL = "https://ensah.ma/apps/eservices/public/faqeservices.php"


def make_settings(tmp_path: Path, **kwargs) -> PipelineSettings:
    defaults = {"data_dir": tmp_path, "scrape_urls": []}
    defaults.update(kwargs)
    return PipelineSettings(**defaults)


def test_requires_authentication_detects_internal_pages() -> None:
    assert requires_authentication(INTERNAL_URL) is True
    assert requires_authentication(PUBLIC_URL) is False


def test_has_eservices_credentials(tmp_path: Path) -> None:
    assert make_settings(tmp_path).has_eservices_credentials is False
    assert (
        make_settings(tmp_path, eservices_session_cookie="PHPSESSID=abc").has_eservices_credentials
        is True
    )
    assert (
        make_settings(
            tmp_path,
            eservices_username="CNE123",
            eservices_password="secret",
        ).has_eservices_credentials
        is True
    )


def test_fetch_internal_page_without_credentials_is_refused(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)

    with pytest.raises(PermissionError, match="Identifiants e-Services absents"):
        fetch_page(INTERNAL_URL, settings)


def test_build_session_uses_cookie(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, eservices_session_cookie="PHPSESSID=abc")

    session = build_session(settings)

    assert session.headers["Cookie"] == "PHPSESSID=abc"


class FakeResponse:
    def __init__(
        self,
        text: str = "<html>OK</html>",
        url: str = INTERNAL_URL,
        status_code: int = 200,
    ) -> None:
        self.text = text
        self.url = url
        self.status_code = status_code
        self.content = text.encode("utf-8")
        self.headers = {"Content-Type": "text/html; charset=utf-8"}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    def __init__(self, response: FakeResponse) -> None:
        self.headers: dict[str, str] = {}
        self.response = response
        self.post_calls: list[dict] = []
        self.get_calls: list[dict] = []

    def post(self, url, data, timeout, allow_redirects):
        self.post_calls.append(
            {
                "url": url,
                "data": data,
                "timeout": timeout,
                "allow_redirects": allow_redirects,
            }
        )
        return self.response

    def get(self, url, timeout):
        self.get_calls.append({"url": url, "timeout": timeout})
        return self.response


def test_build_session_posts_credentials(monkeypatch, tmp_path: Path) -> None:
    fake = FakeSession(FakeResponse())
    monkeypatch.setattr("pipeline.scraping.scraper.requests.Session", lambda: fake)
    settings = make_settings(
        tmp_path,
        eservices_username="CNE123",
        eservices_password="secret",
    )

    session = build_session(settings)

    assert session is fake
    assert fake.post_calls == [
        {
            "url": settings.eservices_login_url,
            "data": {"login": "CNE123", "password": "secret"},
            "timeout": settings.timeout_seconds,
            "allow_redirects": True,
        }
    ]


def test_build_session_detects_failed_login(monkeypatch, tmp_path: Path) -> None:
    fake = FakeSession(
        FakeResponse(
            text='<form id="login"></form>',
            url="https://ensah.ma/apps/eservices/public/login.php?error=-4",
        )
    )
    monkeypatch.setattr("pipeline.scraping.scraper.requests.Session", lambda: fake)
    settings = make_settings(
        tmp_path,
        eservices_username="CNE123",
        eservices_password="wrong",
    )

    with pytest.raises(PermissionError, match="Connexion e-Services échouée"):
        build_session(settings)


def test_fetch_page_rejects_login_page_for_internal_url(
    monkeypatch,
    tmp_path: Path,
) -> None:
    settings = make_settings(tmp_path, eservices_session_cookie="PHPSESSID=abc")
    fake = FakeSession(FakeResponse(text='<form id="login"></form>'))
    monkeypatch.setattr(
        "pipeline.scraping.scraper.robots_allowed",
        lambda url, settings: True,
    )

    with pytest.raises(PermissionError, match="n'est pas authentifiée"):
        fetch_page(INTERNAL_URL, settings, session=fake)


def test_scrape_skips_internal_page_without_credentials(
    monkeypatch,
    tmp_path: Path,
) -> None:
    settings = make_settings(tmp_path, scrape_urls=[INTERNAL_URL, PUBLIC_URL])
    fetched_urls = []

    def fake_fetch(url, settings, session=None):
        fetched_urls.append(url)
        return {
            "url": url,
            "status_code": "200",
            "content_type": "text/html",
            "html": "<html>ok</html>",
            "collected_at": "2026-11-07T10:00:00+00:00",
            "content_hash": "abc",
        }

    monkeypatch.setattr("pipeline.scraping.scraper.time.sleep", lambda seconds: None)
    monkeypatch.setattr("pipeline.scraping.scraper.fetch_page", fake_fetch)

    saved = scrape(settings)

    assert fetched_urls == [PUBLIC_URL]
    assert len(saved) == 1
