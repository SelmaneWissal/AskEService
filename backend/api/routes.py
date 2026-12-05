import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException

from backend.api.schemas import (
    AskRequest,
    AskResponse,
    FeedbackRequest,
    FeedbackResponse,
    FeedbackUpdateRequest,
    HealthResponse,
)
from backend.core.config import Settings, get_settings
from backend.core.telemetry import (
    get_request_id,
    get_user_feedbacks,
    save_user_feedback,
    set_request_id,
    update_user_feedback_comment,
)
from backend.services.llm import LLMError, LLMNotConfiguredError
from backend.services.rag import RAGError, RAGService

logger = logging.getLogger(__name__)

router = APIRouter()

SettingsDep = Annotated[Settings, Depends(get_settings)]

_cached_rag_pair: tuple[Settings, RAGService] | None = None


def get_rag_service(settings: SettingsDep) -> RAGService:
    global _cached_rag_pair
    if _cached_rag_pair is not None and _cached_rag_pair[0] is settings:
        return _cached_rag_pair[1]
    service = RAGService(settings=settings)
    _cached_rag_pair = (settings, service)
    return service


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
def ask(
    payload: AskRequest,
    service: RAGDep,
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
) -> AskResponse:
    req_id = set_request_id(x_request_id) if x_request_id else get_request_id()
    logger.info(
        "Question reçue (taille=%d, history_turns=%d, request_id=%s)",
        len(payload.question),
        len(payload.history),
        req_id,
    )
    try:
        response = service.ask(
            payload.question,
            top_k=payload.top_k,
            history=payload.history,
        )
        if not response.request_id:
            response.request_id = req_id
        return response
    except LLMNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except RAGError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/feedback", response_model=FeedbackResponse, tags=["monitoring"])
def submit_feedback(payload: FeedbackRequest) -> FeedbackResponse:
    """Enregistre le retour utilisateur (pouce haut/bas) pour le suivi de la qualité du RAG."""
    logger.info(
        "Feedback reçu (request_id=%s, rating=%s)",
        payload.request_id,
        payload.rating,
    )
    result = save_user_feedback(
        request_id=payload.request_id,
        rating=payload.rating,
        comment=payload.comment,
        question=payload.question,
        answer=payload.answer,
    )
    if result.get("status") == "error":
        raise HTTPException(status_code=500, detail="Enregistrement du feedback impossible")
    return FeedbackResponse(
        status=result.get("status", "saved"),
        request_id=payload.request_id,
        id=result.get("id"),
        storage=result.get("storage"),
    )


@router.patch("/feedback", response_model=FeedbackResponse, tags=["monitoring"])
def update_feedback(payload: FeedbackUpdateRequest) -> FeedbackResponse:
    """Ajoute un commentaire à un feedback existant sans créer de doublon."""
    result = update_user_feedback_comment(
        request_id=payload.request_id,
        comment=payload.comment,
    )
    if result.get("status") == "error":
        raise HTTPException(status_code=500, detail="Mise à jour du feedback impossible")
    return FeedbackResponse(
        status=result.get("status", "updated"),
        request_id=payload.request_id,
        storage=result.get("storage"),
    )


@router.get("/feedback", tags=["monitoring"])
def list_feedbacks(limit: int = 50) -> list[dict]:
    """Liste les derniers retours utilisateurs pour l'analyse de qualité."""
    return get_user_feedbacks(limit=limit)
