import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api.routes import router
from backend.core.config import settings

logging.basicConfig(
    level=settings.log_level.upper(),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialisation au démarrage : création des buckets MinIO."""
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

app.include_router(router, prefix="/api/v1")


@app.get("/", include_in_schema=False)
def root() -> dict[str, str]:
    return {"service": settings.app_name, "docs": "/docs", "health": "/api/v1/health"}
