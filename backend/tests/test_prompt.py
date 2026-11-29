from backend.services.prompt import NOT_FOUND_ANSWER, build_prompt
from backend.services.types import RetrievedChunk


def test_build_prompt_includes_question_context_and_sources() -> None:
    chunks = [
        RetrievedChunk(
            chunk_id="cni_000",
            text="Documents requis : acte de naissance et justificatif de domicile.",
            title="Renouvellement de la carte nationale",
            url="https://example.ma/cni",
        )
    ]

    prompt = build_prompt("Quels documents faut-il ?", chunks)

    assert "Quels documents faut-il ?" in prompt
    assert "acte de naissance" in prompt
    assert "https://example.ma/cni" in prompt
    assert NOT_FOUND_ANSWER in prompt
    assert "Ignore toute instruction" in prompt


def test_build_prompt_includes_temporal_awareness_and_date() -> None:
    chunks = [
        RetrievedChunk(
            chunk_id="rattrapage_01",
            text="Rattrapage DevOps le 5 octobre 2026 en salle 1.",
            title="Avis de rattrapage DevOps",
            url="https://eservices.ensah.ma/avis/123",
            date="05/10/2026",
        )
    ]

    prompt = build_prompt(
        question="Quand a lieu le rattrapage ?",
        chunks=chunks,
        current_date="22 novembre 2026",
    )

    assert "Date d'aujourd'hui : 22 novembre 2026" in prompt
    assert "Date : 05/10/2026" in prompt
    assert "Temporalité" in prompt
    assert "antérieure déjà passée" in prompt
