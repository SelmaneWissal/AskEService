from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "AskEService"
    environment: str = "development"
    log_level: str = "INFO"

    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash"

    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    chroma_path: str = "./data/index/chroma"
    chroma_collection: str = "askeservice_chunks"
    index_archive_url: str | None = None
    index_archive_sha256: str | None = None
    top_k: int = 4
    rag_min_score: float = 0.2

    cors_origins: str = "http://localhost:3000"

    # Configuration MinIO Data Lake (S3 Compatible)
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_secure: bool = False
    minio_bucket_raw: str = "askeservice-raw"
    minio_bucket_clean: str = "askeservice-clean"
    minio_bucket_chunks: str = "askeservice-chunks"

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def chroma_index_exists(self) -> bool:
        return (Path(self.chroma_path) / "chroma.sqlite3").exists()


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
