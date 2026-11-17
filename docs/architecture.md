# Architecture d'AskEService

## Vue d'ensemble

```mermaid
flowchart LR
    A[E-service cible<br/>ENSAH e-Services] --> B[Scraping<br/>requests + BeautifulSoup]
    B --> C[(MinIO raw<br/>HTML, PDF, catalogue)]
    C --> D[Nettoyage + structuration LLM<br/>Gemini, batchs]
    D --> E[(PostgreSQL<br/>structured_notices)]
    D --> F[(MinIO clean<br/>fiches notice_*.json)]
    F --> G[Chunking<br/>PyMuPDF + chevauchement]
    G --> H[(MinIO chunks<br/>+ data/chunks)]
    H --> I[Embeddings multilingues<br/>Sentence Transformers]
    I --> J[(ChromaDB<br/>index cosine)]
    J --> K[Backend FastAPI<br/>orchestration RAG]
    K --> L[Interface Next.js<br/>réponse + sources]
    K --> M[API Gemini]
    N[Apache Airflow] -. orchestration .-> B
    N -. orchestration .-> D
    N -. orchestration .-> G
    N -. orchestration .-> I
```

Le pipeline de données s'exécute en local (Airflow, MinIO, PostgreSQL). L'application
d'inférence (FastAPI, Next.js et index ChromaDB en lecture seule) est la partie
destinée à l'hébergement, choisie dans l'ADR-003.

## Composants

| Composant | Rôle | Technologie |
| --- | --- | --- |
| Source | Notifications e-Services, actualités et PDF joints | Une seule source en V1 |
| Scraping | Collecte incrémentale, respect de `robots.txt` | `requests`, `BeautifulSoup`, session e-Services |
| Data Lake | Couches `raw`, `clean`, `chunks` | MinIO (S3) + miroir local `data/` |
| Métadonnées | Avis structurés (catégorie, filière, dates…) | PostgreSQL, SQLAlchemy |
| Structuration | Extraction des métadonnées par lots | API Gemini + fallback heuristique |
| Orchestration | Planification et enchaînement des tâches | Apache Airflow |
| Transformation | Nettoyage, PDF, découpage | pandas, PyMuPDF, pypdf |
| Embeddings | Vectorisation des chunks et des questions | Sentence Transformers (multilingue) |
| Base vectorielle | Recherche des passages proches | ChromaDB (cosine) |
| Backend | Orchestration RAG, validation, erreurs | FastAPI |
| Génération | Rédaction de la réponse à partir du contexte | API Gemini |
| Interface | Chat et citation des sources | Next.js (App Router), React |
| Conteneurs | Environnement reproductible | Docker, Docker Compose |
| CI/CD | Lint, tests, automatisation | GitHub Actions, Ruff |

## Data Lake

| Couche | Contenu | Emplacement |
| --- | --- | --- |
| `raw/` | HTML bruts, PDF officiels, catalogue des annonces | MinIO `askeservice-raw` |
| `clean/` | Avis structurés JSON et fiches `notice_*.json` | MinIO `askeservice-clean` |
| `chunks/` | Segments avec métadonnées et empreinte | MinIO `askeservice-chunks` |
| Index | Collection ChromaDB persistante | `data/index/chroma` |

Les données et l'index sont hors Git. Le chunking et l'indexation fonctionnent aussi en
repli sur les fichiers locaux (`data/clean/`, `data/chunks/`) lorsque MinIO est
indisponible.

## Pipeline Airflow

```text
scrape_pages → init_database → clean_pages → chunk_text → embed_and_index
```

1. `scrape_pages` : 20 pages de notifications, actualités, PDF ; synchronisation MinIO.
2. `init_database` : création/migration de `structured_notices`.
3. `clean_pages` : structuration LLM par lots, PostgreSQL + MinIO clean.
4. `chunk_text` : enrichissement texte/PDF, chunks d'environ 500 mots avec un
   chevauchement de 80 mots (paramétrable par `CHUNK_MAX_WORDS` et
   `CHUNK_OVERLAP_WORDS`).
5. `embed_and_index` : embeddings normalisés, `upsert` ChromaDB incrémental.

## Parcours d'une question

1. L'utilisateur pose une question dans l'interface Next.js. Le navigateur appelle le
   proxy same-origin `/api/v1/ask`, qui relaie la requête au backend FastAPI via
   `BACKEND_URL` (ingress interne en production).
2. Le backend calcule l'embedding de la question avec le même modèle que l'index.
3. ChromaDB renvoie les `top-k` segments les plus proches (3 à 5).
4. Les chunks sous le seuil `RAG_MIN_SCORE` sont écartés.
5. Le backend construit un prompt strict contenant uniquement les extraits et la question.
6. Gemini rédige la réponse à partir du contexte.
7. Le backend renvoie la réponse et les sources (titre et URL).
8. Si aucun extrait pertinent n'est trouvé, la réponse est
   « Information non trouvée dans les sources disponibles. ».

## Environnements

- Développement local : pipeline, backend, interface et index.
- Hébergement : application d'inférence et index en lecture seule (ADR-003). L'index
  est soit embarqué dans l'image backend, soit restauré au démarrage depuis une archive
  privée (`INDEX_ARCHIVE_URL`), sans jamais être commité.
- Le backend expose `chroma_index_exists` dans `/api/v1/health` pour vérifier que
  l'index est bien chargé après un déploiement ou un redémarrage.
