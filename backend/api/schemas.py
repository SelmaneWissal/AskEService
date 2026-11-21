from pydantic import BaseModel, Field


class ChatMessagePayload(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=4000)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    top_k: int | None = Field(default=None, ge=1, le=10)
    history: list[ChatMessagePayload] = Field(default_factory=list, max_length=20)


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
    request_id: str | None = None
    latency_ms: float | None = None


class FeedbackRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=100)
    rating: str = Field(pattern="^(thumbs_up|thumbs_down)$")
    comment: str | None = Field(default=None, max_length=1000)
    question: str | None = Field(default=None, max_length=1000)
    answer: str | None = Field(default=None, max_length=4000)


class FeedbackUpdateRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=100)
    comment: str = Field(min_length=1, max_length=1000)


class FeedbackResponse(BaseModel):
    status: str
    request_id: str
    id: int | None = None
    storage: str | None = None


class HealthResponse(BaseModel):
    status: str
    environment: str
    gemini_configured: bool
    chroma_index_exists: bool
