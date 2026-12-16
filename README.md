# AskEService

Assistant conversationnel **Cloud-Native & RAG Hybride** pour le portail **ENSAH e-Service** : collecte incrémentale automatisée, Data Lake Médaillon, lecture intelligente de PDF natifs et scannés (PyMuPDF + Gemini VLM), recherche hybride multilingue et réponses sourcées sans hallucination.

Projet Cloud / DataOps / LLMOps — Sujet n°1 *« Leveraging LLMs in Cloud »* (ENSA Al-Hoceima — ID3, 2026/2027).

## État du projet (Livré & Validé)

L’ensemble des 5 jalons du projet est **terminé, testé et intégré sur `main`** :

- **Pipeline DataOps incrémental (Apache Airflow `@weekly`) :**
  - Scraping authentifié avec `checkpoint.json` et arrêt anticipé (*early-stop*) après le bootstrap initial de 20 pages.
  - **Data Lake MinIO S3 (Architecture Médaillon) :** `askeservice-raw` (Bronze) → `askeservice-clean` (Silver) → `askeservice-chunks` (Gold).
  - **PostgreSQL 16 :** `210` avis structurés dans `structured_notices` (avec structuration LLM par lots et fallback heuristique) + table `user_feedbacks`.
  - **Routage intelligent PDF (`pipeline/transform/vlm_extractor.py`) :** extraction locale rapide via **PyMuPDF** pour le texte natif, et bascule automatique vers **Gemini Vision (VLM)** pour les pages scannées (`< 40 car./page`).
  - **Découpage & Indexation incrémentale :** `chunk_markdown_table` avec préservation des en-têtes et indexation ChromaDB par empreinte `content_hash` SHA-256 (**269 chunks dédupliqués**, embeddings `paraphrase-multilingual-MiniLM-L12-v2`).
- **Moteur RAG Hybride & Garde-fous (`backend/services/rag.py`, `prompt.py`, `llm.py`) :**
  - **Recherche hybride :** Dense (ChromaDB cosinus) + Lexical (`BM25Okapi`) + filtrage par filière avec complément global automatique (ex. `GC3` / `GC3 HYD`).
  - **Optimisations d’inférence :** cache mémoire singleton pour `RAGService` et l’encodeur (`~12 ms` sur le routage social), `thinking_budget=0` et `max_output_tokens=2048` sur `gemini-3.5-flash`.
  - **Fiabilité :** routage d’intention multilingue (FR / AR / Darija / ES), condensation multi-tour (`condense_query`), **Strict Grounding** (refus honnête hors corpus + liens officiels `ensah.ma`) et **Temporal Awareness** (avertissement sur les dates passées).
- **Interface Web & API :** Frontend **Next.js 16** (FR/AR/EN + RTL, proxy BFF `/api/v1/*`, feedback 👍/👎 commenté) et Backend **FastAPI** documenté (`/docs`).
- **CI/CD, Cloud Azure & LLMOps :**
  - **65 tests automatisés** (`27` backend + `38` pipeline), `ruff`, `pnpm typecheck/build` et `docker buildx` verts sur GitHub Actions.
  - **Évaluation RAG :** **Recall@5 = 100 %** (`13/13` sur `LEGACY_QUESTIONS` et `14/14` sur `ENSAH_NOTICES_BENCHMARK`).
  - **Déploiement Cloud validé sur Microsoft Azure Container Apps** (*Spain Central*, stratégie FinOps : **0,00 \$** consommé sur les crédits étudiants).
  - **Observabilité temps réel :** métriques **Prometheus** (`/metrics`), tableau de bord **Grafana** (latences p95, RPS, taux de sources, journal des feedbacks) et logs JSON avec `X-Request-ID`.

## Architecture

```text
E-service cible
      |
      v
Scraping (requests + BeautifulSoup)            <- Airflow orchestre le pipeline local
      |
      v
MinIO Data Lake : raw -> clean -> chunks       (+ miroir local data/)
      |                         \
      |                          v
      |                   PostgreSQL structured_notices
      v
Embeddings multilingues -> ChromaDB (index en lecture seule)
      |
      v
Backend FastAPI (RAG) -> API Gemini
      |
      v
Interface Next.js (réponse + sources)
```

Détails dans `docs/architecture.md`.

## Source de données : ENSAH e-Services

- Corpus principal : notifications e-Services (tableau d'affichage), actualités
  associées et pièces jointes PDF.
- Pages publiques de secours : FAQ e-services, fichiers et formulaires, e-Inscription.
- Page interne `rechercheCours.php` : accessible uniquement avec un CNE/Code Massar.
  Elle est réservée aux tests du binôme, avec l'accord de l'établissement.
- `robots.txt` consulté : aucune directive `Disallow`.
- Les données collectées restent dans `data/` (hors Git). Aucune donnée personnelle
  n'est journalisée ni publiée.
- Identifiants locaux : `ESERVICES_USERNAME`, `ESERVICES_PASSWORD` ou
  `ESERVICES_SESSION_COOKIE` dans `.env`. Ils ne doivent jamais être commités.

### Tester le scraping avec vos identifiants

1. Éditer `.env` (ignoré par Git) et renseigner `ESERVICES_USERNAME` et
   `ESERVICES_PASSWORD` (CNE/Code Massar et mot de passe e-Services), ou coller le
   cookie de session dans `ESERVICES_SESSION_COOKIE` (`PHPSESSID=...`).
2. Laisser `SCRAPE_URLS=` vide pour activer le mode notifications, puis limiter le test :
   `SCRAPE_MAX_PAGES=1`.
3. Démarrer MinIO et PostgreSQL :

   ```powershell
   docker compose -f infrastructure/docker-compose.yml up -d minio postgres
   ```

4. Lancer un test sur une page :

   ```powershell
   python -c "from pipeline.config import PipelineSettings; from pipeline.scraping.scraper import scrape; print(scrape(PipelineSettings.from_env(), max_pages=1))"
   ```

Les données brutes sont visibles dans MinIO : http://localhost:9001
(`minioadmin` / `minioadmin`), bucket `askeservice-raw`.

## Pile technique

Python 3.11, Apache Airflow, MinIO, PostgreSQL, Sentence Transformers, ChromaDB,
FastAPI, Next.js 16, React 19, Node.js 22, Tailwind CSS 4, API Gemini, Docker,
GitHub Actions, Ruff.

## Structure du dépôt

```text
askeservice/
├── pipeline/            # Scraping, transformation, indexation, DAG Airflow
│   ├── dags/
│   ├── evaluation/      # Évaluation Recall@5
│   ├── indexing/        # Embeddings + ChromaDB
│   ├── scraping/
│   ├── storage/         # MinIO et PostgreSQL
│   └── transform/
├── backend/             # API FastAPI
│   ├── api/
│   ├── core/
│   ├── services/
│   └── tests/
├── frontend/            # Interface Next.js (App Router)
├── infrastructure/      # Docker, Docker Compose et scripts Azure
│   └── azure/           # deploy.ps1, smoke-test.ps1
├── data/                # raw / clean / chunks / index (hors Git)
├── docs/                # Architecture, décisions, CI/CD, déploiement
├── requirements/        # Dépendances par domaine
├── .github/workflows/   # CI GitHub Actions
├── .env.example
├── .pre-commit-config.yaml
├── .gitignore
└── README.md
```

## Prérequis

- Python 3.11 ou plus récent
- Node.js 22 ou plus récent et `pnpm` (via `corepack enable`)
- Git
- Docker Desktop (optionnel, pour Docker Compose et le déploiement)
- Azure CLI et un abonnement Azure for Students (pour le déploiement cloud)
- Une clé API Gemini personnelle

## Installation locale

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Ouvrir `.env` et renseigner `GEMINI_API_KEY` avec votre propre clé. Pour tester la page
interne e-Services, renseigner aussi `ESERVICES_USERNAME` et `ESERVICES_PASSWORD`, ou
`ESERVICES_SESSION_COOKIE`. Le fichier `.env` est ignoré par Git : ne jamais le committer
ni le partager.

Installation minimale pour le développement et les tests :

```powershell
pip install -r requirements/dev.txt -r requirements/pipeline.txt
```

Pour construire l'index vectoriel et exécuter l'évaluation, ajouter les dépendances RAG
(Chromadb et Sentence Transformers, donc PyTorch) :

```powershell
pip install -r requirements/rag.txt
```

L'image Docker Airflow installe déjà ces dépendances CPU.

Installation du frontend Next.js :

```powershell
corepack enable
cd frontend
pnpm install
```

## Lancer l'application

Terminal 1, backend :

```powershell
uvicorn backend.main:app --reload --port 8000
```

Terminal 2, interface :

```powershell
cd frontend
pnpm dev
```

- Interface : http://localhost:3000
- Documentation API : http://localhost:8000/docs
- Santé du service : http://localhost:8000/api/v1/health

Sans index ChromaDB, l'API répond « Information non trouvée dans les sources
disponibles. ». Construire l'index avec `chunk_all()` puis `embed_and_index()`.

## Docker (Stack complète en local)

```powershell
Copy-Item .env.example .env
# Renseigner GEMINI_API_KEY dans .env, puis lancer les 6 services applicatifs & monitoring :
docker compose -f infrastructure/docker-compose.yml up -d
```

Avec l'orchestrateur Airflow (profil `pipeline`, 7 services au total) :

```powershell
docker compose -f infrastructure/docker-compose.yml --profile pipeline up -d
```

*(Ajouter `--build` uniquement après une modification des dépendances ou des Dockerfiles.)*

Interfaces locales disponibles :
- **Chatbot (Next.js) :** http://localhost:3000
- **API Swagger (FastAPI) :** http://localhost:8000/docs
- **Airflow :** http://localhost:8080 (`admin` / `admin`)
- **MinIO Console :** http://localhost:9001 (`minioadmin` / `minioadmin`)
- **Grafana :** http://localhost:3001 (`admin` / `admin`)
- **Prometheus :** http://localhost:9090

Pour arrêter la stack sans supprimer les volumes de données :

```powershell
docker compose -f infrastructure/docker-compose.yml --profile pipeline down
```

## Monitoring et Observabilité

AskEService intègre une observabilité complète (DevOps, MLOps / RAG et retours utilisateurs) :

- **Métriques Prometheus (`/metrics`)** : Débit des requêtes, latence p95 décomposée (Recherche hybride ChromaDB/BM25 vs Inférence LLM Gemini), répartition des intentions et taux de sources trouvées.
- **Traçabilité `X-Request-ID`** : Corrélation de bout en bout entre l'interface utilisateur, l'API et les logs structurés JSON.
- **Feedback Loop utilisateur** : Boutons 👍 / 👎 sur les réponses dans l'interface Next.js, persistés avec endpoint dédié `/api/v1/feedback`.
- **Tableau de bord Grafana local** : Accessible sur [http://localhost:3001](http://localhost:3001) (`admin` / `admin`) avec tableau de bord préconfiguré via Docker Compose.
- **Production Cloud** : Ingestion automatique des logs JSON par Azure Log Analytics Workspace sans surcoût d'infrastructure fixe.

Détails complets et requêtes KQL dans [docs/monitoring.md](docs/monitoring.md).

## Déploiement Cloud (Azure Container Apps)

L'application d'inférence (FastAPI, Next.js, ChromaDB) a été déployée et validée en production sur **Azure Container Apps (ACA)** avec l'abonnement *Azure for Students* dans la région **Spain Central** (`rg-askeservice`) :

- **Frontend (`askeservice-frontend`) :** Container App Next.js 16 avec Ingress public HTTPS (port `3000`, 0.5 vCPU / 1.0 GiB) et proxy `/api/v1/*` vers le backend.
- **Backend (`askeservice-backend`) :** Container App FastAPI (port `8000`, 1.0 vCPU / 2.0 GiB) avec modèle multilingue pré-téléchargé, index ChromaDB embarqué en lecture seule, documentation OpenAPI (`/docs`) et restriction CORS vers le frontend.
- **Registres supportés :** Azure Container Registry (`acr`) ou GitHub Container Registry (`ghcr.io`).
- **Secrets :** `GEMINI_API_KEY` (et l'URL d'archive d'index le cas échéant) injectés via `secretref` Azure Container Apps.
- **Stratégie FinOps :** Suppression propre du groupe de ressources (`az group delete --name rg-askeservice`) hors périodes de démonstration → **0,00 \$ consommé** sur les 100 \$ de crédits étudiants.

L'index contient des données e-Services et n'est jamais commité : soit il est embarqué dans
l'image lors d'un déploiement local, soit il est restauré au démarrage depuis une archive
privée (`INDEX_ARCHIVE_URL`) pour le workflow CD.

Déploiement local avec index embarqué :

```powershell
az login
$env:GHCR_TOKEN = "<jeton GitHub write:packages>"
$env:GEMINI_API_KEY = "<clé Gemini>"
./infrastructure/azure/deploy.ps1 -ImageOwner "<compte-github>" -Tag "v1"
```

Vérification :

```powershell
./infrastructure/azure/smoke-test.ps1 -BaseUrl "https://<frontend>.spaincentral.azurecontainerapps.io"
```

La procédure complète (préparation de l'archive, secrets GitHub, coûts, logs, rollback)
est dans `docs/deployment.md`. Le choix d'architecture est détaillé dans
`docs/decisions.md` (ADR-003).

## Pipeline de données

Le DAG `askeservice_pipeline` enchaîne :

1. `scrape_pages` : collecte les notifications e-Services, les actualités et les PDF
   joints ; les données brutes sont synchronisées dans MinIO `askeservice-raw/` et un
   index local de compatibilité est conservé dans `data/raw/` ;
2. `init_database` : crée ou migre la table PostgreSQL `structured_notices` ;
3. `clean_pages` : nettoie les annonces, les structure par lots avec Gemini (catégorie,
   filière, professeur, dates, résumé), persiste dans PostgreSQL et MinIO
   `askeservice-clean/` ;
4. `chunk_text` : découpe les fiches propres en chunks avec chevauchement, enrichit le
   texte avec le corps de l'annonce et les PDF (PyMuPDF), puis écrit dans MinIO
   `askeservice-chunks/` ;
5. `embed_and_index` : calcule les embeddings multilingues et met à jour ChromaDB
   (`data/index/chroma`), sans réencoder les chunks inchangés.

Prérequis du pipeline complet : MinIO et PostgreSQL démarrés.

```powershell
docker compose -f infrastructure/docker-compose.yml up -d minio postgres
```

Exécution manuelle d'une étape :

```powershell
python -c "from pipeline.scraping.scraper import scrape; print(scrape())"
python -c "from pipeline.transform.cleaner import clean_all; print(clean_all())"
python -c "from pipeline.transform.chunker import chunk_all; print(chunk_all())"
python -c "from pipeline.indexing.indexer import embed_and_index; print(embed_and_index())"
```

Sans MinIO ni corpus milestone 2, le chunking bascule sur les fiches locales existantes
(`data/clean/`). Les identifiants e-Services sont optionnels ; sans eux, les pages
internes sont ignorées avec un message explicite.

### Exécuter une étape dans le conteneur Airflow

```powershell
docker compose -f infrastructure/docker-compose.yml --profile pipeline up -d --build
docker compose -f infrastructure/docker-compose.yml --profile pipeline exec airflow `
  airflow tasks test askeservice_pipeline init_database 2026-11-08
docker compose -f infrastructure/docker-compose.yml --profile pipeline exec airflow `
  airflow tasks test askeservice_pipeline chunk_text 2026-11-08
docker compose -f infrastructure/docker-compose.yml --profile pipeline exec airflow `
  airflow tasks test askeservice_pipeline embed_and_index 2026-11-08
```

Le premier `embed_and_index` télécharge le modèle Sentence Transformers (environ 470 Mo)
dans le cache du conteneur. L'index persistant est écrit dans `data/index/chroma` sur
l'hôte et partagé avec le backend.

Pour l'évaluation Recall@5 depuis l'image backend :

```powershell
docker compose -f infrastructure/docker-compose.yml exec backend `
  python -m pipeline.evaluation.retrieval_eval --top-k 5
```

## Tests, lint et formatage

```powershell
pre-commit install
pre-commit run --all-files
ruff check .
ruff format --check .
pytest
```

Pour corriger automatiquement le lint et le formatage :

```powershell
ruff check . --fix
ruff format .
```

## Évaluation

Après construction de l'index (`chunk_all` puis `embed_and_index`), mesurer le Recall@5 :

```powershell
python -m pipeline.evaluation.retrieval_eval --top-k 5
```

Le script interroge ChromaDB avec le jeu de questions de `docs/evaluation.md` et affiche
les sources retrouvées. L'objectif initial du cahier des charges est un Recall@5
supérieur à 0,80 ; les résultats réels et les limites sont consignés dans
`docs/evaluation.md`.

## CI/CD

GitHub Actions exécute le lint, le formatage et les tests sur `main` et les branches
`milestone-*`, ainsi que sur les pull requests. Les règles détaillées sont dans
`docs/ci-cd.md`.

## Sécurité

- Aucune clé API, aucun token et aucun fichier `.env` dans le dépôt ; seul
  `.env.example` est versionné.
- Le cahier des charges PDF est exclu du dépôt via `.gitignore`.
- Les logs ne contiennent pas de données personnelles ni le texte des questions.
- Le scraper respecte `robots.txt` et limite la fréquence des requêtes.
- Accès authentifié e-Services : identifiants uniquement en local, aucune donnée interne
  publiée, accord de l'établissement requis pour les tests.
- L'interface rappelle que l'assistant est informatif et n'a pas de valeur officielle.

## Équipe

- **Khallou Yousra** & **Selmane Wissal** — Filière **Ingénierie des Données 3 (ID3)**, ENSA Al-Hoceima (2026/2027)
- **Encadrante :** **Pr. Hayat Routaib** — Module *Virtualisation & Cloud Computing*

Voir `CONTRIBUTING.md` pour les règles Git et les conventions de commits.
