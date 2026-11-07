# Architecture d'AskEService

## Vue d'ensemble

```mermaid
flowchart LR
    A[E-service cible] --> B[Scraping<br/>requests + BeautifulSoup]
    B --> C[(Data Lake local<br/>raw / clean / chunks)]
    C --> D[Embeddings multilingues<br/>Sentence Transformers]
    D --> E[(ChromaDB)]
    E --> F[Backend FastAPI<br/>orchestration RAG]
    F --> G[Interface Streamlit]
    F --> H[API Gemini]
    I[Apache Airflow] -. orchestration .-> B
    I -. orchestration .-> C
    I -. orchestration .-> D
```

Le pipeline de données s'exécute en local. L'application d'inférence (FastAPI, Streamlit
et index ChromaDB en lecture seule) est la partie destinée à l'hébergement, décidée en
fin de semaine 3.

## Composants

| Composant | Rôle | Technologie |
| --- | --- | --- |
| Source | ENSAH e-Services : pages publiques et page interne de test | Une seule source en V1 |
| Scraping | Collecte des pages en respectant `robots.txt` | `requests`, `BeautifulSoup`, session e-Services |
| Data Lake | Couches `raw`, `clean`, `chunks` | Dossiers locaux, MinIO en option |
| Orchestration | Planification et enchaînement des tâches | Apache Airflow |
| Transformation | Nettoyage, normalisation, découpage | pandas, spaCy |
| Embeddings | Vectorisation des segments et des questions | Sentence Transformers (multilingue) |
| Base vectorielle | Recherche des passages proches | ChromaDB |
| Backend | Orchestration RAG, validation, erreurs | FastAPI |
| Génération | Rédaction de la réponse à partir du contexte | API Gemini |
| Interface | Chat et citation des sources | Streamlit |
| Conteneurs | Environnement reproductible | Docker, Docker Compose |
| CI/CD | Lint, tests, automatisation | GitHub Actions, Ruff |

## Data Lake

| Couche | Contenu | Format |
| --- | --- | --- |
| `data/raw/` | Pages HTML collectées avec date et URL | HTML + métadonnées JSON |
| `data/clean/` | Texte nettoyé (titre, URL, langue, date) | JSON |
| `data/chunks/` | Segments avec métadonnées et empreinte | JSON |
| `data/index/` | Index ChromaDB persistant | ChromaDB |

Les données et l'index sont hors Git.

## Parcours d'une question

1. L'utilisateur pose une question dans Streamlit.
2. Le backend calcule l'embedding de la question avec le même modèle que l'index.
3. ChromaDB renvoie les `top-k` segments les plus proches (3 à 5).
4. Le backend construit un prompt strict contenant uniquement les extraits et la question.
5. Gemini rédige la réponse à partir du contexte.
6. Le backend renvoie la réponse et les sources (titre et URL).
7. Si aucun extrait pertinent n'est trouvé, la réponse est
   « Information non trouvée dans les sources disponibles. ».

## Environnements

- Développement local : pipeline, backend, interface et index.
- Hébergement : application d'inférence et index en lecture seule, après la décision de
  la semaine 3.
