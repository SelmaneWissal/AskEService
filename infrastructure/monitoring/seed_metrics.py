"""
Script de simulation de trafic pour alimenter les métriques et tableaux de bord d'observabilité.
Peut s'exécuter en local directement contre l'API FastAPI (sur http://localhost:8000).
"""

import sys
import time

import requests

BASE_URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"

SAMPLE_QUESTIONS = [
    ("Bonjour l'assistant", "social"),
    ("Comment s'inscrire en ligne ?", "qa"),
    ("Quels sont les documents requis pour le retrait temporaire ?", "qa"),
    ("Avis concernant les examens de rattrapage GI1", "qa"),
    ("Existe-t-il une navette spatiale vers Mars ?", "not_found"),
    ("Merci beaucoup pour votre aide", "social"),
]


def run_seed():
    print(f"[*] Simulation de requêtes d'observabilité vers : {BASE_URL}")

    # 1. Vérification santé
    try:
        health = requests.get(f"{BASE_URL}/api/v1/health", timeout=5).json()
        print(
            f"[+] Santé backend : {health.get('status')} (Chroma: {health.get('chroma_index_exists')})"
        )
    except Exception as exc:
        print(f"[-] Erreur de connexion à l'API : {exc}")
        print("    Vérifiez que le backend est démarré sur http://localhost:8000")
        return

    # 2. Envoi des questions
    for idx, (question, _expected_type) in enumerate(SAMPLE_QUESTIONS, start=1):
        try:
            t0 = time.perf_counter()
            res = requests.post(
                f"{BASE_URL}/api/v1/ask",
                json={"question": question, "top_k": 3},
                headers={"X-Request-ID": f"seed-req-{idx:03d}"},
                timeout=15,
            )
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)

            if res.status_code == 200:
                data = res.json()
                req_id = data.get("request_id", f"seed-req-{idx:03d}")
                print(
                    f"  [{idx}] '{question[:35]}...' -> 200 OK ({elapsed_ms}ms, found={data.get('found')})"
                )

                # 3. Simulation de retour utilisateur
                rating = "thumbs_up" if data.get("found") else "thumbs_down"
                requests.post(
                    f"{BASE_URL}/api/v1/feedback",
                    json={
                        "request_id": req_id,
                        "rating": rating,
                        "question": question,
                        "answer": data.get("answer", "")[:300],
                    },
                    timeout=5,
                )
            else:
                print(f"  [{idx}] '{question[:35]}' -> HTTP {res.status_code}")
        except Exception as exc:
            print(f"  [{idx}] Échec requête '{question[:25]}' : {exc}")

    # 4. Vérification des métriques
    try:
        metrics = requests.get(f"{BASE_URL}/metrics", timeout=5).text
        lines = [line for line in metrics.splitlines() if line.startswith("askeservice_")]
        print("\n[+] Extrait des métriques collectées par Prometheus :")
        for line in lines[:10]:
            print(f"    {line}")
        print(f"    ... ({len(lines)} lignes de métriques AskEService enregistrées)")
        print(
            "\n[✓] Les métriques sont prêtes à être visualisées dans Grafana (http://localhost:3001) !"
        )
    except Exception as exc:
        print(f"[-] Impossible de lire /metrics : {exc}")


if __name__ == "__main__":
    run_seed()
