"""
Module de persistance PostgreSQL pour les avis structurés — AskEService.
Stocke chaque annonce nettoyée et structurée par le LLM avec ses métadonnées précises
et la référence vers son document PDF dans MinIO.
"""

import logging
import os
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Integer,
    String,
    Text,
    create_engine,
    func,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import declarative_base, sessionmaker

logger = logging.getLogger(__name__)

Base = declarative_base()


class StructuredNotice(Base):
    """Table relationnelle pour les avis e-Services enrichis et structurés."""

    __tablename__ = "structured_notices"

    id = Column(Integer, primary_key=True, autoincrement=True)
    id_news = Column(String(50), unique=True, index=True, nullable=False)
    title = Column(Text, nullable=False)
    category = Column(String(100), default="Information")
    target_field = Column(String(100), default="Général")
    module_or_subject = Column(String(150), default="")
    professor = Column(String(150), default="")
    publication_date = Column(String(100), default="")
    event_date = Column(String(200), default="")
    deadline = Column(String(100), default="")
    summary = Column(Text, default="")
    extra_info = Column(JSON, default=dict)
    has_pdf = Column(Boolean, default=False)
    pdf_filename = Column(String(255), nullable=True)
    pdf_minio_key = Column(String(255), nullable=True)
    html_minio_key = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "id_news": self.id_news,
            "title": self.title,
            "category": self.category,
            "target_field": self.target_field,
            "module_or_subject": self.module_or_subject,
            "professor": self.professor,
            "publication_date": self.publication_date,
            "event_date": self.event_date,
            "deadline": self.deadline,
            "summary": self.summary,
            "extra_info": self.extra_info,
            "has_pdf": self.has_pdf,
            "pdf_filename": self.pdf_filename,
            "pdf_minio_key": self.pdf_minio_key,
            "html_minio_key": self.html_minio_key,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


def get_db_url() -> str:
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "askeservice_db")
    user = os.getenv("POSTGRES_USER", "askeservice")
    password = os.getenv("POSTGRES_PASSWORD", "askeservice_password")
    return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"


def get_engine():
    return create_engine(get_db_url(), pool_pre_ping=True, future=True)


def init_db() -> None:
    """Crée les tables de la base de données PostgreSQL si elles n'existent pas et migre les colonnes."""
    try:
        engine = get_engine()
        Base.metadata.create_all(engine)
        # Migrations légères de colonnes si la table existait déjà
        with engine.connect() as conn:
            from sqlalchemy import text

            conn.execute(
                text(
                    "ALTER TABLE structured_notices ADD COLUMN IF NOT EXISTS module_or_subject VARCHAR(150) DEFAULT '';"
                )
            )
            conn.execute(
                text(
                    "ALTER TABLE structured_notices ADD COLUMN IF NOT EXISTS deadline VARCHAR(100) DEFAULT '';"
                )
            )
            conn.execute(
                text(
                    "ALTER TABLE structured_notices ADD COLUMN IF NOT EXISTS extra_info JSON DEFAULT '{}'::json;"
                )
            )
            conn.commit()
        logger.info("Table PostgreSQL 'structured_notices' vérifiée/créée avec succès.")
    except Exception as exc:
        logger.error("Erreur lors de l'initialisation de PostgreSQL : %s", exc)
        raise


def get_existing_structured_ids() -> set[str]:
    """Récupère l'ensemble des id_news déjà structurés dans PostgreSQL pour l'incrémentalité."""
    try:
        engine = get_engine()
        session_factory = sessionmaker(bind=engine, future=True)
        with session_factory() as session:
            rows = session.query(StructuredNotice.id_news).all()
            return {r[0] for r in rows if r[0]}
    except Exception as exc:
        logger.warning("Impossible de lire les id_news depuis PostgreSQL : %s", exc)
        return set()


def get_all_structured_notices() -> list[dict[str, Any]]:
    """Récupère l'ensemble des avis structurés depuis PostgreSQL (source de vérité dédoublonnée)."""
    try:
        engine = get_engine()
        session_factory = sessionmaker(bind=engine)
        with session_factory() as session:
            rows = session.query(StructuredNotice).order_by(StructuredNotice.id.desc()).all()
            return [r.to_dict() for r in rows]
    except Exception as exc:
        logger.warning("Impossible de lire les avis structurés depuis PostgreSQL : %s", exc)
        return []


def upsert_structured_notices(notices: list[dict[str, Any]]) -> int:
    """Insère ou met à jour un lot d'avis structurés dans PostgreSQL."""
    if not notices:
        return 0

    engine = get_engine()
    session_factory = sessionmaker(bind=engine, future=True)
    saved_count = 0

    with session_factory() as session:
        for n in notices:
            id_news = str(n.get("id_news") or "")
            if not id_news:
                continue

            stmt = insert(StructuredNotice).values(
                id_news=id_news,
                title=n.get("title") or "",
                category=n.get("category") or "Information",
                target_field=n.get("target_field") or "Général",
                module_or_subject=n.get("module_or_subject") or "",
                professor=n.get("professor") or "",
                publication_date=n.get("publication_date") or "",
                event_date=n.get("event_date") or "",
                deadline=n.get("deadline") or "",
                summary=n.get("summary") or "",
                extra_info=n.get("extra_info") if isinstance(n.get("extra_info"), dict) else {},
                has_pdf=bool(n.get("has_pdf")),
                pdf_filename=n.get("pdf_filename"),
                pdf_minio_key=n.get("pdf_minio_key"),
                html_minio_key=n.get("html_minio_key"),
            )

            # On conflict on id_news, do update
            stmt = stmt.on_conflict_do_update(
                index_elements=["id_news"],
                set_={
                    "title": stmt.excluded.title,
                    "category": stmt.excluded.category,
                    "target_field": stmt.excluded.target_field,
                    "module_or_subject": stmt.excluded.module_or_subject,
                    "professor": stmt.excluded.professor,
                    "publication_date": stmt.excluded.publication_date,
                    "event_date": stmt.excluded.event_date,
                    "deadline": stmt.excluded.deadline,
                    "summary": stmt.excluded.summary,
                    "extra_info": stmt.excluded.extra_info,
                    "has_pdf": stmt.excluded.has_pdf,
                    "pdf_filename": stmt.excluded.pdf_filename,
                    "pdf_minio_key": stmt.excluded.pdf_minio_key,
                    "html_minio_key": stmt.excluded.html_minio_key,
                },
            )
            session.execute(stmt)
            saved_count += 1

        session.commit()

    logger.info("%d avis structurés persistés dans PostgreSQL.", saved_count)
    return saved_count
