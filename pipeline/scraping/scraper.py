"""
Module de collecte (Scraping) pour AskEService — e-Services ENSAH.
Collecte les avis et notifications sur plusieurs pages (par ex. les 20 premières pages),
explore les actualités associées (newsDetails.php), télécharge les pièces jointes PDF
et sauvegarde les données brutes (HTML + PDF) ainsi que les métadonnées structurées.
"""

import hashlib
import json
import logging
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from pipeline.config import PipelineSettings

logger = logging.getLogger(__name__)

NOTIFICATIONS_BASE_URL = "https://ensah.ma/apps/eservices/internal/members/common/notifications.php"
LOGIN_URL = "https://ensah.ma/apps/eservices/public/login.php"
LOGIN_ACTION_URL = "https://ensah.ma/apps/eservices/public/loginAction.php"

# Motifs d'URLs internes nécessitant authentification
_INTERNAL_PATTERNS = [
    "/internal/",
    "/members/",
    "/etudiant/",
    "/enseignant/",
    "/admin/",
]


def sanitize_filename(name: str) -> str:
    """Nettoie une chaîne pour en faire un nom de fichier valide sous Windows/Linux."""
    clean = re.sub(r'[\\/*?:"<>|]', "_", name).strip()
    return clean[:100] or "document"


def build_session(settings: PipelineSettings) -> requests.Session:
    """Initialise et configure la session HTTP avec authentification e-Services."""
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": settings.user_agent
            or "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
        }
    )

    # 1. Utilisation prioritaire du cookie de session PHPSESSID si fourni
    cookie_value = settings.eservices_session_cookie or os.getenv("ENSAH_COOKIE")
    if cookie_value:
        cookie_clean = cookie_value.strip()
        if "PHPSESSID=" in cookie_clean:
            cookie_clean = cookie_clean.split("PHPSESSID=")[-1].split(";")[0]
        session.cookies.set("PHPSESSID", cookie_clean, domain="ensah.ma", path="/")
        session.headers["Cookie"] = f"PHPSESSID={cookie_clean}"
        logger.info("Session e-Services initialisée avec cookie PHPSESSID.")

    # 2. Authentification par identifiants (login / mot de passe)
    username = settings.eservices_username or os.getenv("ENSAH_USERNAME")
    password = settings.eservices_password or os.getenv("ENSAH_PASSWORD")

    # Si aucun cookie n'est fourni ou si login direct demandé
    if not cookie_value and username and password:
        login_url = settings.eservices_login_url or LOGIN_ACTION_URL
        try:
            resp = session.post(
                login_url,
                data={"login": username, "password": password},
                timeout=settings.timeout_seconds,
                allow_redirects=True,
            )
            if "error=" in resp.url or '<form id="login">' in resp.text:
                raise PermissionError(
                    "Connexion e-Services échouée (identifiants refusés ou session invalide)."
                )
            logger.info("Connexion e-Services réussie.")
        except PermissionError:
            raise
        except requests.RequestException as exc:
            logger.error("Erreur réseau lors de la connexion e-Services : %s", exc)

    return session


def ensure_authenticated_session(
    session: requests.Session,
    settings: PipelineSettings,
    check_url: str = NOTIFICATIONS_BASE_URL,
) -> bool:
    """
    Vérifie si la session actuelle est valide.
    Si elle est expirée, tente une reconnexion automatique avec les identifiants.
    """
    try:
        resp = session.get(check_url, timeout=settings.timeout_seconds, allow_redirects=True)
        if "login.php" not in resp.url and '<form id="login">' not in resp.text:
            return True
        logger.warning("Session expirée. Tentative de reconnexion...")
    except requests.RequestException:
        pass

    username = settings.eservices_username or os.getenv("ENSAH_USERNAME")
    password = settings.eservices_password or os.getenv("ENSAH_PASSWORD")
    if username and password:
        try:
            # Supprimer l'éventuel header Cookie manuel pour laisser requests gérer le nouveau
            session.headers.pop("Cookie", None)
            login_url = settings.eservices_login_url or LOGIN_ACTION_URL
            resp = session.post(
                login_url,
                data={"login": username, "password": password},
                timeout=settings.timeout_seconds,
                allow_redirects=True,
            )
            if "error=" not in resp.url and '<form id="login">' not in resp.text:
                logger.info("Reconnexion e-Services réussie.")
                return True
        except requests.RequestException as exc:
            logger.error("Échec de la reconnexion automatique : %s", exc)

    return False


def extract_news_details(
    news_url: str,
    session: requests.Session,
    raw_html_dir: Path,
    raw_pdf_dir: Path,
    delay_seconds: float = 0.5,
) -> dict[str, Any]:
    """
    Explore la page d'une actualité (newsDetails.php),
    extrait son contenu textuel précis, son auteur, sa date,
    et télécharge la vraie pièce jointe PDF de l'annonce si elle existe.
    """
    details: dict[str, Any] = {
        "news_url": news_url,
        "author": "",
        "published_at": "",
        "news_body": "",
        "pdf_attachment": None,
    }

    try:
        time.sleep(delay_seconds)
        resp = session.get(news_url, timeout=15)
        if resp.status_code != 200 or "login.php" in resp.url:
            return details

        # Sauvegarder le HTML brut de la page d'actualité
        parsed_url = urlparse(news_url)
        params = parse_qs(parsed_url.query)
        news_id = params.get("idNews", ["doc"])[0]
        html_file = raw_html_dir / f"news_{news_id}.html"
        html_file.write_text(resp.text, encoding="utf-8")

        soup = BeautifulSoup(resp.text, "html.parser")
        content_container = soup.find("div", class_="container-fluid") or soup.find(
            "div", id="content"
        )
        if not content_container:
            return details

        # Nettoyage des menus internes éventuels dans le container
        for nav in content_container.find_all(["nav", "sidebar"]):
            nav.decompose()

        # Extraction de la ligne auteur / date ("publiée le : ... par : ...")
        text_content = content_container.get_text("\n", strip=True)
        date_match = re.search(
            r"publiée le\s*:\s*([0-9/:\sà]+?)(?:\.\s*par\s*:\s*(.+)|$)",
            text_content,
            re.IGNORECASE,
        )
        if date_match:
            details["published_at"] = date_match.group(1).strip()
            if date_match.group(2):
                details["author"] = date_match.group(2).strip()

        details["news_body"] = text_content

        # Recherche de la vraie pièce jointe (en excluant les liens fixes du menu de navigation)
        for link in content_container.find_all("a", href=True):
            href = link["href"].strip()
            link_text = link.get_text(strip=True).lower()

            # Ignore les liens de la barre latérale ou du layout
            if "pfa" in link_text or "collapse-inner" in [
                c for cls in [p.get("class") for p in link.parents if p.get("class")] for c in cls
            ]:
                continue

            is_pdf = (
                href.lower().endswith(".pdf")
                or "getnewsresource.php" in href.lower()
                or "docname=" in href.lower()
            )

            if is_pdf:
                pdf_url = urljoin(news_url, href)
                # Extraire le nom de fichier
                pdf_params = parse_qs(urlparse(pdf_url).query)
                docname = pdf_params.get("docname", [None])[0]
                if not docname:
                    docname = Path(urlparse(pdf_url).path).name
                if not docname.lower().endswith(".pdf"):
                    docname = f"{docname}.pdf"

                clean_filename = sanitize_filename(f"news_{news_id}_{docname}")
                local_pdf_path = raw_pdf_dir / clean_filename

                # Téléchargement si non existant
                if not local_pdf_path.exists():
                    try:
                        time.sleep(delay_seconds)
                        presp = session.get(pdf_url, stream=True, timeout=25)
                        if presp.status_code == 200:
                            with open(local_pdf_path, "wb") as pf:
                                for chunk in presp.iter_content(8192):
                                    pf.write(chunk)
                            logger.info("PDF téléchargé : %s", clean_filename)
                    except requests.RequestException as pexc:
                        logger.warning("Erreur téléchargement PDF %s : %s", pdf_url, pexc)

                details["pdf_attachment"] = {
                    "filename": clean_filename,
                    "original_docname": docname,
                    "url": pdf_url,
                    "local_path": str(local_pdf_path) if local_pdf_path.exists() else None,
                }
                break  # On retient la pièce jointe principale de l'annonce

    except requests.RequestException as exc:
        logger.warning("Erreur lecture actualité %s : %s", news_url, exc)

    return details


def _extract_notif_id(detail_url: str | None) -> str | None:
    """Extrait l'identifiant idNotif depuis une URL notificationDetails.php."""
    if not detail_url:
        return None
    params = parse_qs(urlparse(detail_url).query)
    return params.get("idNotif", [None])[0]


def _load_checkpoint(
    checkpoint_path: Path,
    lake: Any,
    existing_catalog: list[dict[str, Any]],
) -> dict[str, Any]:
    """Charge le checkpoint depuis MinIO ou le disque local, avec amorçage depuis le catalogue."""
    checkpoint: dict[str, Any] | None = None
    try:
        checkpoint = lake.get_json(lake.bucket_raw, "checkpoint.json")
    except Exception:
        checkpoint = None

    if not isinstance(checkpoint, dict) and checkpoint_path.exists():
        try:
            checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            checkpoint = None

    if isinstance(checkpoint, dict):
        return checkpoint

    # Amorçage automatique si un catalogue existe déjà sans checkpoint.json
    known_notif_ids = sorted(
        {
            str(notif_id)
            for item in existing_catalog
            if (notif_id := item.get("id_notif") or _extract_notif_id(item.get("detail_url")))
        }
    )
    known_news_ids = sorted(
        {str(item["id_news"]) for item in existing_catalog if item.get("id_news")}
    )
    if not known_notif_ids and not known_news_ids:
        return {}

    return {
        "known_notif_ids": known_notif_ids,
        "known_news_ids": known_news_ids,
        "bootstrapped_from_catalog": True,
    }


def _save_checkpoint(
    checkpoint_path: Path,
    lake: Any,
    merged_catalog: list[dict[str, Any]],
    known_notif_ids: set[str],
    known_news_ids: set[str],
) -> None:
    """Persiste le checkpoint incrémental localement et dans MinIO."""
    last_notif = next(
        (
            item.get("id_notif") or _extract_notif_id(item.get("detail_url"))
            for item in merged_catalog
            if item.get("id_notif") or _extract_notif_id(item.get("detail_url"))
        ),
        None,
    )
    last_news = next(
        (item.get("id_news") for item in merged_catalog if item.get("id_news")),
        None,
    )
    payload = {
        "updated_at": datetime.now(UTC).isoformat(),
        "last_id_notif": last_notif,
        "last_id_news": last_news,
        "known_notif_ids": sorted(known_notif_ids),
        "known_news_ids": sorted(known_news_ids),
        "total_catalog_items": len(merged_catalog),
    }
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    checkpoint_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    try:
        lake.put_json(lake.bucket_raw, "checkpoint.json", payload)
    except Exception as exc:
        logger.warning("Impossible de sauvegarder checkpoint.json dans MinIO : %s", exc)


def parse_page_notifications(
    html: str,
    base_url: str,
    page_number: int,
    session: requests.Session,
    raw_html_dir: Path,
    raw_pdf_dir: Path,
    known_news_ids: set[str] | None = None,
    known_notif_ids: set[str] | None = None,
    delay_seconds: float = 0.8,
) -> tuple[list[dict[str, Any]], int]:
    """
    Extrait les notifications d'une page HTML du tableau #tableAffichage.
    Vérifie d'abord les idNotif du checkpoint puis les idNews présents dans MinIO
    pour ignorer les anciens avis sans requête inutile.
    Renvoie la liste des notifications et le nombre de nouveaux avis découverts.
    """
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", id="tableAffichage") or soup.find("table")
    if not table:
        logger.warning("Table des notifications introuvable pour la page %d.", page_number)
        return [], 0

    rows = table.find_all("tr")
    notifications = []
    new_items_count = 0
    known_ids = known_news_ids or set()
    known_notifs = known_notif_ids or set()

    for row in rows[1:]:
        tds = row.find_all("td")
        if len(tds) < 4:
            continue

        sender = tds[0].get_text(strip=True)

        badge = tds[1].find("div", class_="badge")
        status = badge.get_text(strip=True) if badge else "Lu"

        title_tag = tds[1].find("span", class_="font-weight-bold") or tds[1]
        title = title_tag.get_text(" ", strip=True)
        if "Non lu" in title:
            title = title.replace("Non lu", "").strip()

        date = tds[2].get_text(strip=True)
        action_a = tds[3].find("a", href=True)
        detail_url = urljoin(base_url, action_a["href"]) if action_a else None
        notif_id = _extract_notif_id(detail_url)

        item: dict[str, Any] = {
            "page": page_number,
            "sender": sender,
            "title": title,
            "date": date,
            "status": status,
            "detail_url": detail_url,
            "id_notif": notif_id,
            "news_url": None,
            "id_news": None,
            "author": "",
            "body_text": "",
            "attached_pdfs": [],
            "is_new": True,
        }

        if notif_id and notif_id in known_notifs:
            logger.info("Notification #%s déjà dans le checkpoint -> ignorée.", notif_id)
            item["is_new"] = False
            notifications.append(item)
            continue

        # Exploration du détail de la notification pour trouver le lien de la news
        if detail_url and session:
            try:
                time.sleep(delay_seconds)
                detail_resp = session.get(detail_url, timeout=15)
                if detail_resp.status_code == 200 and "login.php" not in detail_resp.url:
                    dsoup = BeautifulSoup(detail_resp.text, "html.parser")
                    dcontent = (
                        dsoup.find("div", class_="container-fluid")
                        or dsoup.find("div", class_="card-body")
                        or dsoup.find("div", id="content")
                    )

                    # Chercher le lien vers newsDetails.php
                    news_link = None
                    news_id = None
                    if dcontent:
                        for a in dcontent.find_all("a", href=True):
                            href = a["href"]
                            if "newsdetails.php" in href.lower():
                                news_link = urljoin(detail_url, href)
                                q_params = parse_qs(urlparse(news_link).query)
                                news_id = q_params.get("idNews", [None])[0]
                                break

                    item["news_url"] = news_link
                    item["id_news"] = news_id

                    # Détection d'idNews déjà présent dans MinIO : on évite tout téléchargement redondant
                    if news_id and news_id in known_ids:
                        logger.info("Actualité #%s déjà archivée dans MinIO -> ignorée.", news_id)
                        item["is_new"] = False
                        notifications.append(item)
                        continue

                    new_items_count += 1

                    if news_link:
                        news_info = extract_news_details(
                            news_url=news_link,
                            session=session,
                            raw_html_dir=raw_html_dir,
                            raw_pdf_dir=raw_pdf_dir,
                            delay_seconds=delay_seconds,
                        )
                        item["author"] = news_info.get("author") or sender
                        item["body_text"] = news_info.get("news_body") or ""
                        if news_info.get("published_at"):
                            item["date"] = news_info["published_at"]
                        if news_info.get("pdf_attachment"):
                            item["attached_pdfs"].append(news_info["pdf_attachment"])
                    elif dcontent:
                        item["body_text"] = dcontent.get_text("\n", strip=True)

            except requests.RequestException as exc:
                logger.warning("Erreur détail notification %s : %s", detail_url, exc)

        notifications.append(item)

    return notifications, new_items_count


def scrape(settings: PipelineSettings | None = None, max_pages: int | None = None) -> list[str]:
    """
    Point d'entrée principal du pipeline de collecte.
    1. Si des URLs personnalisées spécifiques sont fournies (hors notifications), les collecte directement.
    2. Sinon, collecte de façon robuste les N premières pages (ex. 20 pages) de notifications e-Services,
       leurs actualités et les pièces jointes PDF pour le futur RAG.
    """
    settings = settings or PipelineSettings.from_env()
    max_pages = max_pages or settings.scrape_max_pages or 20

    raw_dir = settings.raw_dir
    clean_dir = settings.clean_dir

    raw_html_dir = raw_dir / "html"
    raw_pdf_dir = raw_dir / "pdfs"
    raw_html_dir.mkdir(parents=True, exist_ok=True)
    raw_pdf_dir.mkdir(parents=True, exist_ok=True)
    clean_dir.mkdir(parents=True, exist_ok=True)

    saved_files: list[str] = []

    # Compatibilité : si des URLs spécifiques ont été configurées dans settings.scrape_urls (ex. tests)
    custom_urls = [u for u in settings.scrape_urls if "notifications" not in u.lower()]
    if custom_urls:
        logger.info("Collecte personnalisée demandée pour %d URL(s).", len(custom_urls))
        session = build_session(settings)
        for url in custom_urls:
            if requires_authentication(url) and not settings.has_eservices_credentials:
                logger.warning("Page ignorée (accès restreint) : %s", url)
                continue
            try:
                page_data = fetch_page(url, settings, session=session)
                filename = sanitize_filename(url) + ".html"
                out_path = raw_html_dir / filename
                out_path.write_text(page_data.get("html", ""), encoding="utf-8")
                saved_files.append(str(out_path))
            except PermissionError:
                logger.warning("Page ignorée (accès restreint) : %s", url)
            except Exception as exc:
                logger.warning("Erreur lors de la collecte de %s : %s", url, exc)
        return saved_files

    # Mode nominal : Scraping complet des 20 premières pages de notifications e-Services
    session = build_session(settings)
    ensure_authenticated_session(session, settings)

    from pipeline.storage.minio_client import MinIODataLake

    lake = MinIODataLake(settings)
    lake.ensure_buckets()

    checkpoint_path = settings.data_dir / "checkpoint.json"
    existing_catalog = lake.get_json(lake.bucket_raw, "metadata_corpus_20pages.json") or []
    checkpoint = _load_checkpoint(checkpoint_path, lake, existing_catalog)

    known_news_ids = lake.get_known_news_ids() | {
        str(x) for x in checkpoint.get("known_news_ids", []) if x
    }
    known_notif_ids = {str(x) for x in checkpoint.get("known_notif_ids", []) if x}
    has_checkpoint = bool(known_notif_ids or known_news_ids or existing_catalog)

    logger.info(
        "Détection checkpoint : %d notification(s) et %d actualité(s) déjà archivées (%s).",
        len(known_notif_ids),
        len(known_news_ids),
        "mode incrémental avec arrêt anticipé" if has_checkpoint else "lancement initial 20 pages",
    )

    logger.info("Début du scraping (max %d pages) de notifications ENSAH...", max_pages)

    all_notifications: list[dict[str, Any]] = []
    total_new_discovered = 0

    for page_num in range(1, max_pages + 1):
        page_url = f"{NOTIFICATIONS_BASE_URL}?page={page_num}"
        logger.info("--- Analyse de la page %d / %d (%s) ---", page_num, max_pages, page_url)

        html_content = ""
        try:
            time.sleep(settings.delay_seconds)
            resp = session.get(page_url, timeout=settings.timeout_seconds)

            # Vérification de déconnexion inopinée
            if "login.php" in resp.url or '<form id="login">' in resp.text:
                logger.warning("Session perdue à la page %d, reconnexion...", page_num)
                if ensure_authenticated_session(session, settings, check_url=page_url):
                    resp = session.get(page_url, timeout=settings.timeout_seconds)

            if resp.status_code == 200 and "login.php" not in resp.url:
                html_content = resp.text
                page_file = raw_html_dir / f"notifications_page_{page_num:02d}.html"
                page_file.write_text(html_content, encoding="utf-8")
                saved_files.append(str(page_file))
            else:
                logger.warning(
                    "Échec d'accès à la page %d (statut HTTP %s)", page_num, resp.status_code
                )
        except requests.RequestException as exc:
            logger.error("Erreur réseau page %d : %s", page_num, exc)

        if not html_content:
            local_copy = raw_html_dir / f"notifications_page_{page_num:02d}.html"
            if local_copy.exists():
                html_content = local_copy.read_text(encoding="utf-8")
                logger.info("Reprise avec copie locale pour la page %d", page_num)

        if html_content:
            page_notifs, new_count = parse_page_notifications(
                html=html_content,
                base_url=page_url,
                page_number=page_num,
                session=session,
                raw_html_dir=raw_html_dir,
                raw_pdf_dir=raw_pdf_dir,
                known_news_ids=known_news_ids,
                known_notif_ids=known_notif_ids,
                delay_seconds=settings.delay_seconds,
            )
            total_new_discovered += new_count
            logger.info(
                "Page %d : %d avis analysés (%d nouveaux, %d déjà archivés dans le checkpoint/MinIO).",
                page_num,
                len(page_notifs),
                new_count,
                len(page_notifs) - new_count,
            )
            all_notifications.extend(page_notifs)

            for item in page_notifs:
                if item.get("id_notif"):
                    known_notif_ids.add(str(item["id_notif"]))
                if item.get("id_news"):
                    known_news_ids.add(str(item["id_news"]))

            if has_checkpoint and page_notifs and new_count == 0:
                logger.info(
                    "Checkpoint atteint à la page %d (aucun nouvel avis) -> arrêt anticipé du scraping.",
                    page_num,
                )
                break

    # Référencer tous les PDF téléchargés lors de cette exécution
    pdf_count = 0
    for notif in all_notifications:
        for att in notif.get("attached_pdfs", []):
            if att.get("local_path") and att["local_path"] not in saved_files:
                saved_files.append(att["local_path"])
                pdf_count += 1

    # Fusion avec le catalogue existant dans MinIO pour conserver l'historique
    existing_ids: set[str] = set()
    for item in existing_catalog:
        for key in ("id_news", "id_notif", "detail_url"):
            if item.get(key):
                existing_ids.add(str(item[key]))

    new_entries = [
        n
        for n in all_notifications
        if not any(
            n.get(key) and str(n[key]) in existing_ids
            for key in ("id_news", "id_notif", "detail_url")
        )
    ]
    merged_catalog = new_entries + existing_catalog

    # Sauvegarde du catalogue consolidé fusionné
    raw_meta_file = raw_dir / "metadata_corpus_20pages.json"
    raw_meta_file.write_text(
        json.dumps(merged_catalog, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    saved_files.append(str(raw_meta_file))

    # Sauvegarde de compatibilité dans clean/ pour notifications.json
    clean_json_path = clean_dir / "notifications.json"
    clean_json_path.write_text(
        json.dumps(merged_catalog, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    saved_files.append(str(clean_json_path))

    _save_checkpoint(
        checkpoint_path=checkpoint_path,
        lake=lake,
        merged_catalog=merged_catalog,
        known_notif_ids=known_notif_ids,
        known_news_ids=known_news_ids,
    )
    saved_files.append(str(checkpoint_path))

    logger.info(
        "Bilan du scraping incrémental : %d nouveaux avis traités, %d nouveaux PDF téléchargés.",
        total_new_discovered,
        pdf_count,
    )

    # Synchronisation des données brutes (HTML + PDF + Métadonnées) dans MinIO Data Lake (askeservice-raw)
    try:
        logger.info(
            "Synchronisation des nouvelles données brutes vers MinIO Data Lake (s3://%s)...",
            lake.bucket_raw,
        )

        if raw_meta_file.exists():
            lake.upload_file(lake.bucket_raw, "metadata_corpus_20pages.json", raw_meta_file)

        html_files = list(raw_html_dir.glob("*.html"))
        for hpath in html_files:
            lake.upload_file(lake.bucket_raw, f"html/{hpath.name}", hpath)

        pdf_files = list(raw_pdf_dir.glob("*.pdf"))
        for ppath in pdf_files:
            lake.upload_file(lake.bucket_raw, f"pdfs/{ppath.name}", ppath)

        logger.info(
            "Synchronisation MinIO terminée : %d nouveaux HTML, %d nouveaux PDF et catalogue à jour dans s3://%s.",
            len(html_files),
            len(pdf_files),
            lake.bucket_raw,
        )

        # Nettoyage automatique des fichiers locaux dans data/raw/
        cleanup_local_raw(raw_dir)

    except Exception as exc:
        logger.warning("Avertissement lors de la synchronisation MinIO : %s", exc)

    return saved_files


def cleanup_local_raw(raw_dir: Path) -> int:
    """
    Supprime tous les fichiers HTML, PDF et JSON temporaires locaux de data/raw/
    après leur transfert dans MinIO, tout en préservant l'arborescence et .gitkeep.
    """
    deleted_count = 0
    for file_path in list(raw_dir.glob("**/*")):
        if file_path.is_file() and file_path.name != ".gitkeep":
            try:
                file_path.unlink()
                deleted_count += 1
            except Exception as exc:
                logger.warning("Impossible de supprimer %s : %s", file_path, exc)

    logger.info(
        "Nettoyage local data/raw/ terminé : %d fichier(s) temporaire(s) supprimé(s).",
        deleted_count,
    )
    return deleted_count


# ---------------------------------------------------------------------------
# Fonctions de compatibilité — utilisées par les tests unitaires existants
# ---------------------------------------------------------------------------


def requires_authentication(url: str) -> bool:
    """Renvoie True si l'URL cible une page interne nécessitant une authentification."""
    parsed = urlparse(url)
    return any(pattern in parsed.path for pattern in _INTERNAL_PATTERNS)


def robots_allowed(url: str, settings: PipelineSettings) -> bool:
    """Vérifie si l'accès à l'URL est autorisé par robots.txt (permissif pour e-Services)."""
    return True


def fetch_page(
    url: str,
    settings: PipelineSettings,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    """
    Récupère une page HTML et renvoie un dict structuré.
    Lève PermissionError si la page est interne et les identifiants absents.
    """
    if requires_authentication(url) and not settings.has_eservices_credentials:
        raise PermissionError("Identifiants e-Services absents pour accéder à cette page.")

    if session is None:
        session = build_session(settings)

    if not robots_allowed(url, settings):
        raise PermissionError(f"Accès refusé par robots.txt : {url}")

    resp = session.get(url, timeout=settings.timeout_seconds)
    resp.raise_for_status()

    if requires_authentication(url) and '<form id="login">' in resp.text:
        raise PermissionError(f"La session n'est pas authentifiée pour : {url}")

    content_hash = hashlib.sha256(resp.content).hexdigest()
    return {
        "url": url,
        "status_code": str(resp.status_code),
        "content_type": resp.headers.get("Content-Type", ""),
        "html": resp.text,
        "collected_at": datetime.now(UTC).isoformat(),
        "content_hash": content_hash,
    }


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )
    settings = PipelineSettings.from_env()
    fichiers = scrape(settings=settings)
    print(f"\nCollecte et synchronisation MinIO terminees : {len(fichiers)} fichier(s) traites.")
