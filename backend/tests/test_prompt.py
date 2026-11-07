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
