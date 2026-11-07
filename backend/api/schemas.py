from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    top_k: int | None = Field(default=None, ge=1, le=10)


class Source(BaseModel):
    title: str
    url: str
    chunk_id: str | None = None
    score: float | None = None


class AskResponse(BaseModel):
    answer: str
    sources: list[Source] = Field(default_factory=list)
    found: bool
    model: str | None = None
    warning: str | None = None


class HealthResponse(BaseModel):
    status: str
    environment: str
    gemini_configured: bool
    chroma_index_exists: bool
