import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


def split_urls(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class PipelineSettings:
    data_dir: Path
    scrape_urls: list[str] = field(default_factory=list)
    user_agent: str = "AskEServiceBot/0.1"
    delay_seconds: float = 1.5
    timeout_seconds: float = 20.0
    scrape_max_pages: int = 20
    eservices_login_url: str = "https://ensah.ma/apps/eservices/public/loginAction.php"
    eservices_username: str | None = None
    eservices_password: str | None = None
    eservices_session_cookie: str | None = None

    # Configuration MinIO Data Lake (S3 Compatible)
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_secure: bool = False
    minio_bucket_raw: str = "askeservice-raw"
    minio_bucket_clean: str = "askeservice-clean"
    minio_bucket_chunks: str = "askeservice-chunks"

    # Configuration du chunking et de l'index vectoriel
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    chroma_path: Path = Path("./data/index/chroma")
    chroma_collection: str = "askeservice_chunks"
    top_k: int = 4
    chunk_max_words: int = 500
    chunk_overlap_words: int = 80

    @classmethod
    def from_env(cls) -> "PipelineSettings":
        load_dotenv()
        return cls(
            data_dir=Path(os.getenv("DATA_DIR", "./data")),
            scrape_urls=split_urls(os.getenv("SCRAPE_URLS", "")),
            user_agent=os.getenv("SCRAPE_USER_AGENT", "AskEServiceBot/0.1"),
            delay_seconds=float(os.getenv("SCRAPE_DELAY_SECONDS", "1.5")),
            timeout_seconds=float(os.getenv("SCRAPE_TIMEOUT_SECONDS", "20")),
            scrape_max_pages=int(os.getenv("SCRAPE_MAX_PAGES", "20")),
            eservices_login_url=os.getenv(
                "ESERVICES_LOGIN_URL",
                "https://ensah.ma/apps/eservices/public/loginAction.php",
            ),
            eservices_username=os.getenv("ESERVICES_USERNAME") or None,
            eservices_password=os.getenv("ESERVICES_PASSWORD") or None,
            eservices_session_cookie=os.getenv("ESERVICES_SESSION_COOKIE") or None,
            minio_endpoint=os.getenv("MINIO_ENDPOINT", "localhost:9000"),
            minio_access_key=os.getenv("MINIO_ACCESS_KEY", "minioadmin"),
            minio_secret_key=os.getenv("MINIO_SECRET_KEY", "minioadmin"),
            minio_secure=os.getenv("MINIO_SECURE", "false").lower() in ("true", "1", "yes"),
            minio_bucket_raw=os.getenv("MINIO_BUCKET_RAW", "askeservice-raw"),
            minio_bucket_clean=os.getenv("MINIO_BUCKET_CLEAN", "askeservice-clean"),
            minio_bucket_chunks=os.getenv("MINIO_BUCKET_CHUNKS", "askeservice-chunks"),
            embedding_model=os.getenv(
                "EMBEDDING_MODEL",
                "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
            ),
            chroma_path=Path(os.getenv("CHROMA_PATH", "./data/index/chroma")),
            chroma_collection=os.getenv("CHROMA_COLLECTION", "askeservice_chunks"),
            top_k=int(os.getenv("TOP_K", "4")),
            chunk_max_words=int(os.getenv("CHUNK_MAX_WORDS", "500")),
            chunk_overlap_words=int(os.getenv("CHUNK_OVERLAP_WORDS", "80")),
        )

    @property
    def has_eservices_credentials(self) -> bool:
        if self.eservices_session_cookie:
            return True
        return bool(self.eservices_username and self.eservices_password)

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def clean_dir(self) -> Path:
        return self.data_dir / "clean"

    @property
    def chunks_dir(self) -> Path:
        return self.data_dir / "chunks"
