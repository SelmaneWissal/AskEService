"""
Client de stockage S3 / MinIO pour les trois couches du Data Lake AskEService :
- askeservice-raw   : HTML bruts, PDF officiels
- askeservice-clean : JSON structurés et nettoyés
- askeservice-chunks: Segments découpés prêts pour l'index vectoriel
"""

import datetime
import json
import logging
import re
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import boto3
import botocore.auth
import requests
from botocore.client import Config
from botocore.exceptions import ClientError

from pipeline.config import PipelineSettings

logger = logging.getLogger(__name__)

# Gestion globale robuste du décalage d'horloge pour botocore/MinIO (WSL/Docker skew).
# Les versions récentes de botocore exposent get_current_datetime ; les anciennes
# (contraintes Airflow 2.10) ne l'ont pas, donc le correctif est optionnel.
_ORIG_BOTO_DATETIME = getattr(botocore.auth, "_orig_get_current_datetime", None) or getattr(
    botocore.auth, "get_current_datetime", None
)
_GLOBAL_SKEW = datetime.timedelta(seconds=0)


def _dynamic_get_current_datetime(remove_tzinfo=True):
    now = _ORIG_BOTO_DATETIME(remove_tzinfo=False) + _GLOBAL_SKEW
    if remove_tzinfo:
        now = now.replace(tzinfo=None)
    return now


if _ORIG_BOTO_DATETIME is not None:
    botocore.auth._orig_get_current_datetime = _ORIG_BOTO_DATETIME
    botocore.auth.get_current_datetime = _dynamic_get_current_datetime


def _sync_clock_skew(endpoint_url: str) -> None:
    """Ajuste dynamiquement l'horloge interne de botocore en fonction du header Date de MinIO."""
    global _GLOBAL_SKEW
    try:
        health_url = f"{endpoint_url}/minio/health/live"
        resp = requests.head(health_url, timeout=3)
        date_header = resp.headers.get("Date")
        if date_header:
            server_time = parsedate_to_datetime(date_header)
            local_utc = datetime.datetime.now(datetime.UTC)
            _GLOBAL_SKEW = server_time - local_utc
    except Exception:
        pass


class MinIODataLake:
    def __init__(self, settings: PipelineSettings | None = None):
        self.settings = settings or PipelineSettings.from_env()

        endpoint = self.settings.minio_endpoint
        protocol = "https" if self.settings.minio_secure else "http"
        endpoint_url = f"{protocol}://{endpoint}" if not endpoint.startswith("http") else endpoint

        _sync_clock_skew(endpoint_url)

        self.s3_client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=self.settings.minio_access_key,
            aws_secret_access_key=self.settings.minio_secret_key,
            config=Config(signature_version="s3v4"),
            region_name="us-east-1",
        )

        self.bucket_raw = self.settings.minio_bucket_raw
        self.bucket_clean = self.settings.minio_bucket_clean
        self.bucket_chunks = self.settings.minio_bucket_chunks

    def ensure_buckets(self) -> None:
        """Crée automatiquement les 3 buckets du Data Lake s'ils n'existent pas."""
        buckets = [self.bucket_raw, self.bucket_clean, self.bucket_chunks]
        for bucket in buckets:
            try:
                self.s3_client.head_bucket(Bucket=bucket)
            except ClientError:
                try:
                    self.s3_client.create_bucket(Bucket=bucket)
                    logger.info("Bucket MinIO créé : %s", bucket)
                except ClientError as exc:
                    logger.error("Impossible de créer le bucket %s : %s", bucket, exc)

    def upload_file(self, bucket: str, key: str, file_path: Path | str) -> bool:
        """Téléverse un fichier local (HTML, PDF, etc.) vers un bucket MinIO."""
        path = Path(file_path)
        if not path.exists():
            logger.error("Fichier introuvable pour upload : %s", path)
            return False

        try:
            self.s3_client.upload_file(str(path), bucket, key)
            logger.info("Fichier uploadé dans s3://%s/%s", bucket, key)
            return True
        except ClientError as exc:
            logger.error("Erreur upload MinIO (s3://%s/%s) : %s", bucket, key, exc)
            return False

    def download_file(self, bucket: str, key: str, target_path: Path | str) -> bool:
        """Télécharge un objet depuis MinIO vers un fichier local."""
        path = Path(target_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.s3_client.download_file(bucket, key, str(path))
            return True
        except ClientError as exc:
            logger.error("Erreur download MinIO (s3://%s/%s) : %s", bucket, key, exc)
            return False

    def put_json(self, bucket: str, key: str, data: Any) -> bool:
        """Enregistre un objet Python directement sous forme de JSON dans MinIO."""
        try:
            body = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
            self.s3_client.put_object(
                Bucket=bucket,
                Key=key,
                Body=body,
                ContentType="application/json; charset=utf-8",
            )
            logger.info("JSON enregistré dans s3://%s/%s", bucket, key)
            return True
        except ClientError as exc:
            logger.error("Erreur put_json MinIO (s3://%s/%s) : %s", bucket, key, exc)
            return False

    def get_json(self, bucket: str, key: str) -> Any | None:
        """Lit et désérialise un fichier JSON depuis MinIO."""
        try:
            response = self.s3_client.get_object(Bucket=bucket, Key=key)
            content = response["Body"].read().decode("utf-8")
            return json.loads(content)
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            log = logger.warning if code in {"NoSuchKey", "404"} else logger.error
            log("Lecture JSON MinIO (s3://%s/%s) : %s", bucket, key, exc)
            return None

    def list_keys(self, bucket: str, prefix: str = "") -> list[str]:
        """Liste les clés (fichiers) présentes dans un bucket donné."""
        try:
            paginator = self.s3_client.get_paginator("list_objects_v2")
            keys = []
            for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
                for obj in page.get("Contents", []):
                    keys.append(obj["Key"])
            return keys
        except ClientError as exc:
            logger.error("Erreur list_keys MinIO (s3://%s) : %s", bucket, exc)
            return []

    def get_known_news_ids(self) -> set[str]:
        """
        Récupère l'ensemble des identifiants (idNews) d'actualités déjà archivés dans MinIO raw.
        Permet au scraper d'ignorer instantanément les anciens avis et de ne traiter que les nouveautés.
        """
        known_ids: set[str] = set()
        try:
            keys = self.list_keys(self.bucket_raw)
            for k in keys:
                matches = re.findall(r"news_(\d+)", k)
                for m in matches:
                    known_ids.add(m)
        except Exception as exc:
            logger.warning("Erreur lors de la récupération des idNews MinIO : %s", exc)

        return known_ids
