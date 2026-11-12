from pathlib import Path

from backend.core.config import Settings
from backend.services.prompt import NOT_FOUND_ANSWER
from backend.services.rag import RAGService
from backend.services.types import RetrievedChunk


class FakeLLM:
    model = "fake-model"

    def generate(self, prompt: str) -> str:
        return "Réponse générée à partir du contexte."


def make_service(tmp_path: Path) -> RAGService:
    settings = Settings(chroma_path=str(tmp_path / "absent"), gemini_api_key="")
    return RAGService(settings=settings)


def test_ask_without_index_returns_not_found(tmp_path: Path) -> None:
    service = make_service(tmp_path)

    response = service.ask("Quels documents pour renouveler la carte nationale ?")

    assert response.found is False
    assert response.sources == []
    assert response.answer == NOT_FOUND_ANSWER


def test_ask_with_chunks_returns_deduplicated_sources(tmp_path: Path, monkeypatch) -> None:
    service = make_service(tmp_path)
    chunks = [
        RetrievedChunk(
            chunk_id="a_000",
            text="Premier extrait.",
            title="Démarche A",
            url="https://example.ma/a",
        ),
        RetrievedChunk(
            chunk_id="a_001",
            text="Deuxième extrait.",
            title="Démarche A",
            url="https://example.ma/a",
        ),
        RetrievedChunk(
            chunk_id="b_000",
            text="Troisième extrait.",
            title="Démarche B",
            url="https://example.ma/b",
        ),
    ]
    monkeypatch.setattr(service, "retrieve", lambda question, top_k=None: chunks)
    monkeypatch.setattr(service, "llm", FakeLLM())

    response = service.ask("Question de test ?")

    assert response.found is True
    assert response.answer == "Réponse générée à partir du contexte."
    assert response.model == "fake-model"
    assert len(response.sources) == 2
    assert response.sources[0].url == "https://example.ma/a"
    assert response.sources[1].url == "https://example.ma/b"


def test_ask_ignores_chunks_below_relevance_threshold(tmp_path: Path, monkeypatch) -> None:
    service = make_service(tmp_path)
    chunks = [
        RetrievedChunk(
            chunk_id="a_000",
            text="Extrait peu pertinent.",
            title="Démarche A",
            url="https://example.ma/a",
            score=0.05,
        )
    ]
    monkeypatch.setattr(service, "retrieve", lambda question, top_k=None: chunks)

    response = service.ask("Question sans rapport ?")

    assert response.found is False
    assert response.sources == []
    assert response.answer == NOT_FOUND_ANSWER


def test_detect_metadata_filters() -> None:
    from backend.services.rag import detect_metadata_filters

    # Test détection filières ENSAH
    assert detect_metadata_filters("Quand aura lieu le contrôle pour GEER1 ?") == {
        "target_field": "GEER1"
    }
    assert detect_metadata_filters("Planning des cours de GI2") == {"target_field": "GI2"}
    assert detect_metadata_filters("Emploi du temps TDIA3") == {"target_field": "TDIA3"}

    # Test détection catégories
    assert detect_metadata_filters("Planning de la semaine prochaine") == {
        "category": "Emploi du temps"
    }
    assert detect_metadata_filters("Quand est prévu le rattrapage ?") == {"category": "Rattrapage"}
    assert detect_metadata_filters("Est-ce qu'il y a un report de séance ?") == {
        "category": "Report d'évaluation"
    }

    # Test question neutre
    assert detect_metadata_filters("Comment contacter l'administration ?") is None
