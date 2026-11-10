"""Évalue le Recall@k de la recherche ChromaDB sur le jeu de questions de référence.

Utilisation (l'index doit être construit et les dépendances RAG installées) :

    python -m pipeline.evaluation.retrieval_eval --top-k 5
"""

import argparse
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.core.config import Settings
from backend.services.rag import RAGService
from backend.services.types import RetrievedChunk

logger = logging.getLogger(__name__)

LEGACY_QUESTIONS = [
    ("Q01", "Qu'est-ce que la plateforme e-Services ?", ("faqeservices.php",)),
    (
        "Q02",
        "Quel identifiant utilisent les étudiants pour se connecter ?",
        ("faqeservices.php",),
    ),
    (
        "Q03",
        "Comment réinitialiser le mot de passe e-Services ?",
        ("faqeservices.php",),
    ),
    (
        "Q04",
        "Comment obtenir un compte e-Services lorsque l'on est étudiant ?",
        ("faqeservices.php",),
    ),
    (
        "Q05",
        "Quelle photo d'identité est acceptée sur e-Services ?",
        ("faqeservices.php",),
    ),
    (
        "Q06",
        "Qui contacter en cas de problème avec e-Services ?",
        ("faqeservices.php",),
    ),
    (
        "Q07",
        "Comment se réinscrire à l'ENSAH et à l'internat ?",
        ("inscription",),
    ),
    (
        "Q08",
        "Comment s'inscrire en première année du cycle préparatoire ?",
        ("inscription",),
    ),
    (
        "Q09",
        "Quelles étapes suivent les admis au CNC pour l'inscription ?",
        ("inscription",),
    ),
    (
        "Q10",
        "Où trouver les formulaires de retrait de dossier ?",
        ("fichiers.php",),
    ),
    (
        "Q11",
        "Quels documents sont nécessaires pour un retrait temporaire du dossier ?",
        ("fichiers.php", "retrait_temporaire"),
    ),
    (
        "Q12",
        "Quels documents sont nécessaires pour un retrait définitif du dossier ?",
        ("fichiers.php", "retrait_definitif"),
    ),
    (
        "Q13",
        "Où trouver la convention et la demande de stage ?",
        ("fichiers.php",),
    ),
]


@dataclass(frozen=True)
class EvaluationQuestion:
    question_id: str
    question: str
    expected_sources: tuple[str, ...]


def build_questions() -> list[EvaluationQuestion]:
    return [
        EvaluationQuestion(question_id, question, expected)
        for question_id, question, expected in LEGACY_QUESTIONS
    ]


def is_hit(chunk: RetrievedChunk, expected_sources: tuple[str, ...]) -> bool:
    haystack = f"{chunk.url} {chunk.title}".lower()
    return any(expected.lower() in haystack for expected in expected_sources)


def evaluate(
    service: RAGService,
    questions: list[EvaluationQuestion] | None = None,
    top_k: int = 5,
) -> dict[str, Any]:
    questions = questions or build_questions()
    details = []

    for item in questions:
        chunks = service.retrieve(item.question, top_k=top_k)
        hit = any(is_hit(chunk, item.expected_sources) for chunk in chunks)
        details.append(
            {
                "id": item.question_id,
                "question": item.question,
                "hit": hit,
                "sources": [chunk.url for chunk in chunks],
            }
        )

    hits = sum(1 for item in details if item["hit"])
    total = len(details)
    return {
        "recall_at_k": round(hits / total, 4) if total else 0.0,
        "hits": hits,
        "total": total,
        "top_k": top_k,
        "details": details,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Évaluation Recall@k du RAG AskEService")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--json", action="store_true", help="Sortie JSON complète")
    args = parser.parse_args()
    if args.top_k <= 0:
        parser.error("--top-k doit être strictement positif")

    logging.basicConfig(level=logging.WARNING)
    settings = Settings()
    index_path = Path(settings.chroma_path)
    if not index_path.exists():
        logger.error(
            "Index ChromaDB absent : %s. Exécuter chunk_all() puis embed_and_index().",
            index_path,
        )
        raise SystemExit(1)

    try:
        service = RAGService(settings=settings)
        report = evaluate(service, top_k=args.top_k)
    except Exception as exc:
        logger.error("Évaluation impossible (index absent ou dépendances RAG manquantes) : %s", exc)
        raise SystemExit(1) from exc

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    for item in report["details"]:
        status = "OK" if item["hit"] else "MANQUE"
        print(f"{item['id']} [{status}] {item['question']}")
        for source in item["sources"]:
            print(f"    - {source}")
    print(
        f"\nRecall@{report['top_k']} : {report['recall_at_k']:.2f} "
        f"({report['hits']}/{report['total']})"
    )


if __name__ == "__main__":
    main()
