"""
Module de télémétrie, métriques Prometheus, traçabilité et logs structurés — AskEService.
"""

import json
import logging
import os
import sqlite3
import uuid
from contextvars import ContextVar
from typing import Any

from prometheus_client import Counter, Histogram

logger = logging.getLogger(__name__)

# Context variable pour propager le request_id à travers les couches asynchrones
request_id_ctx: ContextVar[str] = ContextVar("request_id", default="")


def get_request_id() -> str:
    """Retourne le request_id actuel ou en génère un nouveau si absent."""
    req_id = request_id_ctx.get()
    if not req_id:
        req_id = str(uuid.uuid4())
        request_id_ctx.set(req_id)
    return req_id


def set_request_id(req_id: str | None = None) -> str:
    """Définit le request_id courant."""
    val = req_id.strip() if req_id and req_id.strip() else str(uuid.uuid4())
    request_id_ctx.set(val)
    return val


# ---------------------------------------------------------------------------
# Métriques Prometheus Métier & MLOps / RAG
# ---------------------------------------------------------------------------

RAG_REQUESTS_TOTAL = Counter(
    "askeservice_rag_requests_total",
    "Nombre total de requêtes traitées par l'assistant",
    ["intent", "status"],
)

RAG_SEARCH_DURATION_SECONDS = Histogram(
    "askeservice_rag_search_duration_seconds",
    "Durée de la recherche documentaire hybride (Dense ChromaDB + Lexical BM25)",
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0),
)

RAG_LLM_DURATION_SECONDS = Histogram(
    "askeservice_rag_llm_duration_seconds",
    "Durée de la génération par le LLM Gemini",
    buckets=(0.2, 0.5, 1.0, 2.0, 3.0, 5.0, 8.0, 15.0),
)

RAG_CHUNKS_RETRIEVED = Histogram(
    "askeservice_rag_chunks_retrieved",
    "Nombre de passages pertinents retenus pour le contexte RAG",
    buckets=(0, 1, 2, 3, 4, 5, 8, 10),
)

RAG_SOURCE_FOUND_TOTAL = Counter(
    "askeservice_rag_source_found_total",
    "Taux de réponses avec source officielle trouvée vs information absente",
    ["found"],
)

USER_FEEDBACK_TOTAL = Counter(
    "askeservice_user_feedback_total",
    "Nombre de retours utilisateurs reçus sur les réponses",
    ["rating"],
)


# ---------------------------------------------------------------------------
# Formateur de logs JSON structurés
# ---------------------------------------------------------------------------


class JSONLogFormatter(logging.Formatter):
    """Formateur produisant des logs JSON pour Azure Log Analytics / Datadog / CloudWatch."""

    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_ctx.get() or getattr(record, "request_id", None),
        }
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)
        # Inclusion des champs personnalisés passés dans extra={...}
        for key, val in record.__dict__.items():
            if key not in (
                "args",
                "asctime",
                "created",
                "exc_info",
                "exc_text",
                "filename",
                "funcName",
                "levelname",
                "levelno",
                "lineno",
                "module",
                "msecs",
                "message",
                "msg",
                "name",
                "pathname",
                "process",
                "processName",
                "relativeCreated",
                "stack_info",
                "thread",
                "threadName",
                "request_id",
            ):
                log_data[key] = val
        return json.dumps(log_data, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Stockage des feedbacks utilisateurs (PostgreSQL avec fallback SQLite)
# ---------------------------------------------------------------------------

SQLITE_FEEDBACK_PATH = os.path.join("data", "user_feedbacks.sqlite3")

POSTGRES_FEEDBACK_DDL = """
CREATE TABLE IF NOT EXISTS user_feedbacks (
    id SERIAL PRIMARY KEY,
    request_id VARCHAR(100) NOT NULL,
    rating VARCHAR(20) NOT NULL,
    comment TEXT,
    question TEXT,
    answer TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
"""

_pg_engine = None


def _get_pg_engine():
    """Construit une seule fois le moteur PostgreSQL partagé."""
    global _pg_engine
    if _pg_engine is None:
        from sqlalchemy import create_engine
        from sqlalchemy.engine import URL

        url = URL.create(
            "postgresql+psycopg2",
            username=os.getenv("POSTGRES_USER", "askeservice"),
            password=os.getenv("POSTGRES_PASSWORD", "askeservice_password"),
            host=os.getenv("POSTGRES_HOST", "localhost"),
            port=int(os.getenv("POSTGRES_PORT", "5432")),
            database=os.getenv("POSTGRES_DB", "askeservice_db"),
        )
        _pg_engine = create_engine(url, pool_pre_ping=True)
    return _pg_engine


def _init_sqlite_feedback_db():
    os.makedirs("data", exist_ok=True)
    with sqlite3.connect(SQLITE_FEEDBACK_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_feedbacks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL,
                rating TEXT NOT NULL,
                comment TEXT,
                question TEXT,
                answer TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


def ensure_user_feedback_table() -> None:
    """Crée la table des feedbacks au démarrage pour que Grafana puisse la requêter immédiatement."""
    if os.getenv("POSTGRES_HOST"):
        try:
            from sqlalchemy import text

            with _get_pg_engine().begin() as conn:
                conn.execute(text(POSTGRES_FEEDBACK_DDL))
            return
        except Exception as exc:
            logger.warning("Impossible de créer la table de feedbacks PostgreSQL : %s", exc)
    _init_sqlite_feedback_db()


def update_user_feedback_comment(request_id: str, comment: str) -> dict[str, Any]:
    """Associe un commentaire au feedback déjà enregistré pour une requête donnée."""
    if os.getenv("POSTGRES_HOST"):
        try:
            from sqlalchemy import text

            with _get_pg_engine().begin() as conn:
                result = conn.execute(
                    text("UPDATE user_feedbacks SET comment = :comment WHERE request_id = :req_id"),
                    {"comment": comment, "req_id": request_id},
                )
                updated = result.rowcount
            if updated:
                return {"status": "updated", "storage": "postgresql", "request_id": request_id}
        except Exception as exc:
            logger.warning("Échec de mise à jour du commentaire PostgreSQL : %s", exc)

    try:
        _init_sqlite_feedback_db()
        with sqlite3.connect(SQLITE_FEEDBACK_PATH) as conn:
            cur = conn.execute(
                "UPDATE user_feedbacks SET comment = ? WHERE request_id = ?",
                (comment, request_id),
            )
            conn.commit()
            updated = cur.rowcount
        if updated:
            return {"status": "updated", "storage": "sqlite", "request_id": request_id}
    except Exception as exc:
        logger.error("Impossible de mettre à jour le commentaire du feedback : %s", exc)
    return {"status": "error", "request_id": request_id}


def save_user_feedback(
    request_id: str,
    rating: str,
    comment: str | None = None,
    question: str | None = None,
    answer: str | None = None,
) -> dict[str, Any]:
    """Enregistre un retour utilisateur (👍 ou 👎) et met à jour les métriques Prometheus."""
    USER_FEEDBACK_TOTAL.labels(rating=rating).inc()

    # Essai dans PostgreSQL si configuré
    pg_host = os.getenv("POSTGRES_HOST")
    if pg_host:
        try:
            from sqlalchemy import text

            with _get_pg_engine().connect() as conn:
                conn.execute(text(POSTGRES_FEEDBACK_DDL))
                conn.execute(
                    text(
                        """
                        INSERT INTO user_feedbacks (request_id, rating, comment, question, answer)
                        VALUES (:req_id, :rating, :comment, :question, :answer);
                        """
                    ),
                    {
                        "req_id": request_id,
                        "rating": rating,
                        "comment": comment or "",
                        "question": question or "",
                        "answer": answer or "",
                    },
                )
                conn.commit()
            logger.info(
                "Feedback enregistré dans PostgreSQL (request_id=%s, rating=%s)", request_id, rating
            )
            return {"status": "saved", "storage": "postgresql", "request_id": request_id}
        except Exception as exc:
            logger.warning(
                "Échec de sauvegarde feedback dans PostgreSQL, bascule vers SQLite : %s", exc
            )

    # Fallback SQLite local
    try:
        _init_sqlite_feedback_db()
        with sqlite3.connect(SQLITE_FEEDBACK_PATH) as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO user_feedbacks (request_id, rating, comment, question, answer)
                VALUES (?, ?, ?, ?, ?)
                """,
                (request_id, rating, comment or "", question or "", answer or ""),
            )
            conn.commit()
            record_id = cur.lastrowid
        logger.info(
            "Feedback enregistré dans SQLite (id=%s, request_id=%s, rating=%s)",
            record_id,
            request_id,
            rating,
        )
        return {"status": "saved", "storage": "sqlite", "id": record_id, "request_id": request_id}
    except Exception as exc:
        logger.error("Impossible de sauvegarder le feedback utilisateur : %s", exc)
        return {"status": "error", "error": str(exc), "request_id": request_id}


def get_user_feedbacks(limit: int = 50) -> list[dict[str, Any]]:
    """Récupère les derniers feedbacks (PostgreSQL si configuré, sinon SQLite)."""
    if os.getenv("POSTGRES_HOST"):
        try:
            from sqlalchemy import text

            with _get_pg_engine().connect() as conn:
                rows = (
                    conn.execute(
                        text(
                            """
                        SELECT id, request_id, rating, comment, question, answer, created_at
                        FROM user_feedbacks
                        ORDER BY id DESC LIMIT :limit
                        """
                        ),
                        {"limit": limit},
                    )
                    .mappings()
                    .all()
                )
            return [dict(row) for row in rows]
        except Exception as exc:
            logger.warning(
                "Échec de lecture des feedbacks PostgreSQL, bascule vers SQLite : %s", exc
            )

    _init_sqlite_feedback_db()
    with sqlite3.connect(SQLITE_FEEDBACK_PATH) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute(
            """
            SELECT id, request_id, rating, comment, question, answer, created_at
            FROM user_feedbacks
            ORDER BY id DESC LIMIT ?
            """,
            (limit,),
        )
        rows = cur.fetchall()
        return [dict(row) for row in rows]
