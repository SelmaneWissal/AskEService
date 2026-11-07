import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from backend.api.schemas import AskRequest, AskResponse, HealthResponse
from backend.core.config import Settings, get_settings
from backend.services.llm import LLMError, LLMNotConfiguredError
from backend.services.rag import RAGError, RAGService

logger = logging.getLogger(__name__)

router = APIRouter()

SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_rag_service(settings: SettingsDep) -> RAGService:
    return RAGService(settings=settings)


RAGDep = Annotated[RAGService, Depends(get_rag_service)]


@router.get("/health", response_model=HealthResponse, tags=["system"])
def health(settings: SettingsDep) -> HealthResponse:
    return HealthResponse(
        status="ok",
        environment=settings.environment,
        gemini_configured=settings.gemini_configured,
        chroma_index_exists=settings.chroma_index_exists,
    )


@router.post("/ask", response_model=AskResponse, tags=["rag"])
def ask(payload: AskRequest, service: RAGDep) -> AskResponse:
    logger.info("Question reçue (taille=%d)", len(payload.question))
    try:
        return service.ask(payload.question, top_k=payload.top_k)
    except LLMNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except RAGError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
