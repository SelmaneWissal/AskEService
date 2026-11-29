import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator
from starlette.requests import Request
from starlette.responses import Response

from backend.api.routes import router
from backend.core.config import settings
from backend.core.index_bootstrap import ensure_chroma_index
from backend.core.telemetry import JSONLogFormatter, ensure_user_feedback_table, set_request_id

log_format = os.getenv("LOG_FORMAT", "text").lower()
if log_format == "json":
    handler = logging.StreamHandler()
    handler.setFormatter(JSONLogFormatter())
    logging.root.handlers = [handler]
    logging.root.setLevel(settings.log_level.upper())
else:
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialisation au démarrage : index ChromaDB et buckets MinIO locaux."""
    try:
        if ensure_chroma_index(
            settings.chroma_path,
            settings.index_archive_url,
            settings.index_archive_sha256,
        ):
            logger.info("Index ChromaDB prêt : %s", settings.chroma_path)
        else:
            logger.warning("Index ChromaDB absent : %s", settings.chroma_path)
    except Exception as exc:
        logger.error("Préparation de l'index ChromaDB impossible : %s", exc)

    try:
        ensure_user_feedback_table()
    except Exception as exc:
        logger.warning("Table des feedbacks indisponible au démarrage : %s", exc)

    if settings.environment.lower() != "production":
        try:
            from pipeline.config import PipelineSettings
            from pipeline.storage.minio_client import MinIODataLake

            lake = MinIODataLake(PipelineSettings.from_env())
            lake.ensure_buckets()
            logger.info("Buckets MinIO vérifiés/créés avec succès.")
        except Exception as exc:
            logger.warning("MinIO non disponible au démarrage : %s", exc)
    yield


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="API RAG pour l'assistant conversationnel des e-services.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    req_id = set_request_id(request.headers.get("X-Request-ID"))
    response: Response = await call_next(request)
    response.headers["X-Request-ID"] = req_id
    return response


# Instrumentation Prometheus de l'API (RPS, latences, statuts HTTP)
instrumentator = Instrumentator(
    should_group_status_codes=False,
    should_ignore_untemplated=True,
    excluded_handlers=["/metrics", "/api/v1/health"],
)
instrumentator.instrument(app).expose(app, endpoint="/metrics", tags=["monitoring"])

app.include_router(router, prefix="/api/v1")


@app.get("/", include_in_schema=False)
def root() -> dict[str, str]:
    return {"service": settings.app_name, "docs": "/docs", "health": "/api/v1/health"}
