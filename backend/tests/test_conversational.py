from pathlib import Path

from backend.api.schemas import ChatMessagePayload
from backend.core.config import Settings
from backend.services.prompt import build_prompt, format_history
from backend.services.rag import RAGService
from backend.services.types import RetrievedChunk


class FakeEchoLLM:
    model = "fake-echo"

    def __init__(self, response: str = "Réponse avec contexte"):
        self.response = response
        self.last_prompt = ""

    def generate(self, prompt: str) -> str:
        self.last_prompt = prompt
        return self.response


def test_format_history() -> None:
    history = [
        ChatMessagePayload(role="user", content="Comment s'inscrire ?"),
        ChatMessagePayload(role="assistant", content="Via la plateforme e-services."),
    ]
    formatted = format_history(history)
    assert "Utilisateur : Comment s'inscrire ?" in formatted
    assert "Assistant : Via la plateforme e-services." in formatted


def test_build_prompt_with_history() -> None:
    history = [
        ChatMessagePayload(role="user", content="Quelles sont les démarches ?"),
        ChatMessagePayload(role="assistant", content="Consultez le portail."),
    ]
    chunks = [
        RetrievedChunk(
            chunk_id="chunk_1",
            text="Texte explicatif inscription.",
            title="Avis Inscription",
            url="https://ensah.ma/inscription",
        )
    ]
    prompt = build_prompt("donner moi le lien", chunks, history=history)
    assert "Historique récent de la discussion" in prompt
    assert "Quelles sont les démarches ?" in prompt
    assert "Texte explicatif inscription" in prompt
    assert "donner moi le lien" in prompt


def test_condense_query_reformulates(tmp_path: Path) -> None:
    llm = FakeEchoLLM(response="Lien direct vers la plateforme d'inscription de l'ENSAH")
    service = RAGService(
        settings=Settings(chroma_path=str(tmp_path / "index"), gemini_api_key="test-key"),
        llm=llm,
    )
    history = [
        ChatMessagePayload(role="user", content="Quelles sont les démarches pour l'inscription ?"),
        ChatMessagePayload(role="assistant", content="Sur le site de l'ENSAH."),
    ]
    reformulated = service.condense_query("donner moi le lien direct", history)
    assert reformulated == "Lien direct vers la plateforme d'inscription de l'ENSAH"
    assert "Dernière question :" in llm.last_prompt
    assert "donner moi le lien direct" in llm.last_prompt


def test_condense_query_skips_without_history(tmp_path: Path) -> None:
    llm = FakeEchoLLM(response="Never called")
    service = RAGService(
        settings=Settings(chroma_path=str(tmp_path / "index"), gemini_api_key="test-key"),
        llm=llm,
    )
    result = service.condense_query("Question autonome", history=[])
    assert result == "Question autonome"
    assert llm.last_prompt == ""
