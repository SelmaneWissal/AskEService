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


class _FakeMinIOLake:
    def __init__(self, settings=None) -> None:
        self.bucket_raw = "askeservice-raw"
        self.storage: dict[str, object] = {}

    def ensure_buckets(self) -> None:
        return None

    def get_known_news_ids(self) -> set[str]:
        return set()

    def get_json(self, bucket: str, key: str):
        return self.storage.get(key)

    def put_json(self, bucket: str, key: str, data) -> bool:
        self.storage[key] = data
        return True

    def upload_file(self, bucket: str, key: str, file_path: Path) -> bool:
        return True


def _notif_table_html(items: list[tuple[str, str]]) -> str:
    rows = "".join(
        f"<tr><td>Admin</td><td><span class='font-weight-bold'>{title}</span></td>"
        f"<td>2026-12-05</td><td><a href='notificationDetails.php?idNotif={nid}'>Voir</a></td></tr>"
        for nid, title in items
    )
    return f"<html><body><table id='tableAffichage'><tr><th>Exp</th><th>Titre</th><th>Date</th><th>Action</th></tr>{rows}</table></body></html>"


def test_scrape_creates_checkpoint_and_stops_early_on_incremental_run(
    monkeypatch,
    tmp_path: Path,
) -> None:
    fake_lake = _FakeMinIOLake()
    monkeypatch.setattr("pipeline.storage.minio_client.MinIODataLake", lambda s: fake_lake)
    monkeypatch.setattr("pipeline.scraping.scraper.time.sleep", lambda seconds: None)

    pages = {
        "page=1": _notif_table_html([("101", "Avis 101"), ("100", "Avis 100")]),
        "page=2": _notif_table_html([("99", "Avis 99")]),
        "idNotif=101": "<html><body><div class='container-fluid'><a href='newsDetails.php?idNews=501'>Détail</a></div></body></html>",
        "idNotif=100": "<html><body><div class='container-fluid'><a href='newsDetails.php?idNews=500'>Détail</a></div></body></html>",
        "idNotif=99": "<html><body><div class='container-fluid'><a href='newsDetails.php?idNews=499'>Détail</a></div></body></html>",
        "idNews=501": "<html><body><div class='container-fluid'>Contenu 501</div></body></html>",
        "idNews=500": "<html><body><div class='container-fluid'>Contenu 500</div></body></html>",
        "idNews=499": "<html><body><div class='container-fluid'>Contenu 499</div></body></html>",
    }

    requested_urls: list[str] = []

    class _RoutingSession:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}

        def get(self, url: str, timeout: float = 15.0):
            requested_urls.append(url)
            for key, body in pages.items():
                if key in url:
                    return FakeResponse(text=body, url=url)
            return FakeResponse(text="<html><body></body></html>", url=url)

    settings = make_settings(tmp_path, delay_seconds=0.0, scrape_max_pages=2)
    monkeypatch.setattr("pipeline.scraping.scraper.build_session", lambda s: _RoutingSession())
    monkeypatch.setattr(
        "pipeline.scraping.scraper.ensure_authenticated_session", lambda sess, s, **kw: True
    )

    # 1. Lancement initial : parcourt les 2 pages et crée checkpoint.json
    scrape(settings, max_pages=2)
    checkpoint_file = tmp_path / "checkpoint.json"
    assert checkpoint_file.exists()
    assert fake_lake.storage["checkpoint.json"]["known_notif_ids"] == ["100", "101", "99"]
    assert fake_lake.storage["checkpoint.json"]["last_id_notif"] == "101"

    # Simuler la persistance du catalogue dans MinIO pour le run 2
    import json

    fake_lake.storage["metadata_corpus_20pages.json"] = json.loads(
        (tmp_path / "clean" / "notifications.json").read_text(encoding="utf-8")
    )

    # 2. Lancement incrémental : un nouvel avis 102 en page 1, puis page 2 entièrement connue -> arrêt anticipé
    pages["page=1"] = _notif_table_html([("102", "Avis 102"), ("101", "Avis 101")])
    pages["idNotif=102"] = (
        "<html><body><div class='container-fluid'><a href='newsDetails.php?idNews=502'>Détail</a></div></body></html>"
    )
    pages["idNews=502"] = "<html><body><div class='container-fluid'>Contenu 502</div></body></html>"
    requested_urls.clear()

    scrape(settings, max_pages=5)

    # Vérifie que 101 et 99 n'ont généré aucune requête détail, et que les pages 3..5 n'ont pas été appelées
    assert any("page=1" in u for u in requested_urls)
    assert any("page=2" in u for u in requested_urls)
    assert not any("page=3" in u for u in requested_urls)
    assert not any("idNotif=101" in u for u in requested_urls)
    assert not any("idNotif=99" in u for u in requested_urls)
    assert fake_lake.storage["checkpoint.json"]["last_id_notif"] == "102"
    assert fake_lake.storage["checkpoint.json"]["total_catalog_items"] == 4
