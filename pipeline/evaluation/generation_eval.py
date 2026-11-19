"""Évaluation de bout en bout de la génération du RAG AskEService (Volet 2).

Mesure le taux de réponses acceptables, la fidélité factuelle et l'absence d'hallucinations
conformément au cahier des charges (Cible : >= 80% de réponses acceptables).

Utilisation (l'index doit être construit et les clés API configurées) :

    # Évaluation standard via le service Python local
    python -m pipeline.evaluation.generation_eval

    # Sortie détaillée en JSON
    python -m pipeline.evaluation.generation_eval --json

    # Évaluation directement depuis le conteneur backend Docker
    docker compose -f infrastructure/docker-compose.yml exec backend python -m pipeline.evaluation.generation_eval
"""

import argparse
import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from backend.core.config import Settings
from backend.services.prompt import NOT_FOUND_ANSWER
from backend.services.rag import RAGService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GenerationTestCase:
    test_id: str
    question: str
    category: str  # "notice", "social", "out_of_scope"
    expected_keywords: tuple[str, ...]
    expected_found: bool
    should_have_sources: bool
    description: str


# Jeu de référence couvrant les 3 cas : avis réels ENSAH, politesse/small-talk, et questions hors-scope
GENERATION_BENCHMARK: list[GenerationTestCase] = [
    # 1. Avis réels ENSAH (doivent trouver l'information, citer les sources et contenir les faits)
    GenerationTestCase(
        test_id="GEN-01",
        question="Quand a lieu la séance de rattrapage en Dynamique Fluviale pour la filière GC3 ?",
        category="notice",
        expected_keywords=("samedi", "octobre", "14h30", "20ab"),
        expected_found=True,
        should_have_sources=True,
        description="Rattrapage GC3 Dynamique Fluviale avec date et salle",
    ),
    GenerationTestCase(
        test_id="GEN-02",
        question="Quand a lieu le rattrapage du module UML et Architecture Logicielle pour TDIA2 ?",
        category="notice",
        expected_keywords=("tdia", "uml"),
        expected_found=True,
        should_have_sources=True,
        description="Rattrapage TDIA2 UML & Architecture Logicielle",
    ),
    GenerationTestCase(
        test_id="GEN-03",
        question="Où trouver la liste finale des étudiants admis à l'internat de l'ENSAH ?",
        category="notice",
        expected_keywords=("internat", "liste", "étudiants"),
        expected_found=True,
        should_have_sources=True,
        description="Admission internat ENSAH",
    ),
    GenerationTestCase(
        test_id="GEN-04",
        question="Comment récupérer mon adresse e-mail académique pour les nouveaux étudiants 2026-2027 ?",
        category="notice",
        expected_keywords=("e-mail", "académique", "étudiants"),
        expected_found=True,
        should_have_sources=True,
        description="Récupération adresses institutionnelles",
    ),
    GenerationTestCase(
        test_id="GEN-05",
        question="Y a-t-il une mise à jour de l'emploi du temps pour Génie Informatique 2 ?",
        category="notice",
        expected_keywords=("génie informatique", "emploi", "temps"),
        expected_found=True,
        should_have_sources=True,
        description="Emploi du temps GI2",
    ),
    GenerationTestCase(
        test_id="GEN-06",
        question="Quand est prévue la soutenance de doctorat de Mme Boudaa Samira ?",
        category="notice",
        expected_keywords=("boudaa", "thèse", "doctorat"),
        expected_found=True,
        should_have_sources=True,
        description="Soutenance de thèse doctorale",
    ),
    GenerationTestCase(
        test_id="GEN-07",
        question="Planning des travaux pratiques TP de Matériaux de Construction pour GC1",
        category="notice",
        expected_keywords=("matériaux de construction", "tp", "planning"),
        expected_found=True,
        should_have_sources=True,
        description="Planning TP Matériaux GC1",
    ),
    # 2. Politesse & Small Talk (Réponse immédiate, sans sources parasites)
    GenerationTestCase(
        test_id="GEN-08",
        question="Bonjour !",
        category="social",
        expected_keywords=("askeservice", "bonjour", "aider"),
        expected_found=True,
        should_have_sources=False,
        description="Salutation française",
    ),
    GenerationTestCase(
        test_id="GEN-09",
        question="السلام عليكم",
        category="social",
        expected_keywords=("askeservice", "عليكم"),
        expected_found=True,
        should_have_sources=False,
        description="Salutation arabe",
    ),
    GenerationTestCase(
        test_id="GEN-10",
        question="¡Hola!",
        category="social",
        expected_keywords=("askeservice", "hola"),
        expected_found=True,
        should_have_sources=False,
        description="Salutation espagnole",
    ),
    GenerationTestCase(
        test_id="GEN-11",
        question="Merci beaucoup pour votre aide",
        category="social",
        expected_keywords=("prie",),
        expected_found=True,
        should_have_sources=False,
        description="Remerciement poli",
    ),
    # 3. Hors Scope & Anti-Hallucination (Refus propre, sources vides, found=False)
    GenerationTestCase(
        test_id="GEN-12",
        question="Quelle est la recette de la pizza margarita aux champignons ?",
        category="out_of_scope",
        expected_keywords=("non trouvée",),
        expected_found=False,
        should_have_sources=False,
        description="Question cuisine hors scope",
    ),
    GenerationTestCase(
        test_id="GEN-13",
        question="Qui a gagné la coupe du monde de football en 2022 au Qatar ?",
        category="out_of_scope",
        expected_keywords=("non trouvée",),
        expected_found=False,
        should_have_sources=False,
        description="Question sport hors scope",
    ),
]


@dataclass
class TestResult:
    test_id: str
    question: str
    category: str
    acceptable: bool
    reasons: list[str]
    answer_preview: str
    sources_count: int
    found: bool


def evaluate_response(test: GenerationTestCase, response: Any) -> TestResult:
    """Évalue la conformité d'une réponse générée selon les 4 critères du cahier des charges."""
    reasons = []
    answer_text = (response.answer or "").strip()
    norm_answer = answer_text.lower()
    sources = response.sources or []

    # 1. Vérification du statut 'found'
    if response.found != test.expected_found:
        reasons.append(
            f"Statut 'found' incorrect : attendu {test.expected_found}, obtenu {response.found}"
        )

    # 2. Vérification des sources attachées
    if test.should_have_sources and not sources:
        reasons.append("Aucune source officielle citée alors que des sources étaient requises")
    elif not test.should_have_sources and sources:
        reasons.append(
            f"Des sources ont été attachées à tort ({len(sources)} sources trouvées pour {test.category})"
        )

    # 3. Vérification des faits / mots-clés
    missing_keywords = [kw for kw in test.expected_keywords if kw.lower() not in norm_answer]
    if missing_keywords:
        reasons.append(f"Mots-clés factuels manquants : {missing_keywords}")

    # 4. Vérification anti-hallucination pour le hors-scope
    if test.category == "out_of_scope":
        if response.found or len(sources) > 0:
            reasons.append("Hallucination ou sources non masquées pour une question hors scope")

    acceptable = len(reasons) == 0

    return TestResult(
        test_id=test.test_id,
        question=test.question,
        category=test.category,
        acceptable=acceptable,
        reasons=reasons,
        answer_preview=answer_text[:120] + "..." if len(answer_text) > 120 else answer_text,
        sources_count=len(sources),
        found=response.found,
    )


def run_generation_evaluation(
    service: RAGService,
    benchmark: list[GenerationTestCase] | None = None,
) -> dict[str, Any]:
    tests = benchmark or GENERATION_BENCHMARK
    results: list[TestResult] = []

    logger.info("Démarrage de l'évaluation de génération sur %d cas de test...", len(tests))

    for item in tests:
        try:
            resp = service.ask(item.question)
            res = evaluate_response(item, resp)
            results.append(res)
        except Exception as exc:
            logger.error("Erreur lors du test %s (%s) : %s", item.test_id, item.question, exc)
            results.append(
                TestResult(
                    test_id=item.test_id,
                    question=item.question,
                    category=item.category,
                    acceptable=False,
                    reasons=[f"Exception lors de l'exécution : {exc}"],
                    answer_preview="",
                    sources_count=0,
                    found=False,
                )
            )

    acceptable_count = sum(1 for r in results if r.acceptable)
    total_count = len(results)
    rate = round(acceptable_count / total_count, 4) if total_count else 0.0

    return {
        "acceptable_rate": rate,
        "acceptable_count": acceptable_count,
        "total": total_count,
        "target_met": rate >= 0.80,
        "results": [asdict(r) for r in results],
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Évaluation de bout en bout de la génération RAG (Volet 2)"
    )
    parser.add_argument("--json", action="store_true", help="Afficher le rapport au format JSON")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    settings = Settings()

    if not Path(settings.chroma_path).exists():
        logger.error("Index ChromaDB absent : %s", settings.chroma_path)
        raise SystemExit(1)

    try:
        service = RAGService(settings=settings)
        report = run_generation_evaluation(service)
    except Exception as exc:
        logger.error("Impossible d'initialiser le service RAG : %s", exc)
        raise SystemExit(1) from exc

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    print("\n" + "=" * 70)
    print(" RAPPORT D'ÉVALUATION DE LA GÉNÉRATION RAG (VOLET 2)")
    print("=" * 70)
    for r in report["results"]:
        status = "[ACCEPTABLE]" if r["acceptable"] else "[NON CONFORME]"
        print(f"\n{r['test_id']} {status} ({r['category']}) : {r['question']}")
        print(f"  Réponse : {r['answer_preview']}")
        print(f"  Sources citées : {r['sources_count']} | found={r['found']}")
        if not r["acceptable"]:
            for reason in r["reasons"]:
                print(f"  -> Motif d'échec : {reason}")

    rate_pct = report["acceptable_rate"] * 100
    target_status = "OBJECTIF ATTEINT (>= 80%)" if report["target_met"] else "OBJECTIF NON ATTEINT (< 80%)"
    print("\n" + "-" * 70)
    print(f"TAUX DE RÉPONSES ACCEPTABLES : {report['acceptable_count']}/{report['total']} = {rate_pct:.1f}%")
    print(f"Statut du cahier des charges : {target_status}")
    print("-" * 70 + "\n")


if __name__ == "__main__":
    main()
