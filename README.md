# AskEService

Assistant conversationnel pour les e-services : collecte automatisée de pages, nettoyage,
découpage, indexation vectorielle et réponses en langage naturel avec citation des sources.

Projet Cloud / DevOps / MLOps — sujet n°1 « Leveraging LLMs in cloud ».

## Statut du milestone 1 (semaine 1)

- [x] Branche `milestone-1` et structure du dépôt
- [x] Squelettes FastAPI, Next.js et DAG Airflow
- [x] API LLM choisie : Gemini (clé personnelle par membre)
- [x] Ruff, pre-commit et CI GitHub Actions
- [x] Choix de l'e-service cible : ENSAH e-Services
- [x] Vérification du `robots.txt` : aucune directive `Disallow`
- [x] Corpus de test initial : `docs/evaluation.md`
- [x] Accès authentifié e-Services préparé (identifiants locaux uniquement)

## Statut du milestone 2 (semaine 2)

- [x] Scraping des notifications e-Services (20+ pages, 185 avis collectés, 59 PDF joints, incrémental MinIO)
- [x] Data Lake MinIO : `askeservice-raw`, `askeservice-clean`, `askeservice-chunks`
- [x] Nettoyage et structuration LLM par lots (catégorie, filière, professeur, dates, module, échéance)
- [x] Persistance PostgreSQL `structured_notices` avec synchronisation MinIO et garantie d'idempotence
- [x] DAG Airflow `scrape_pages → init_database → clean_pages → chunk_text → embed_and_index`

## Statut du milestone 3 (semaine 3)

- [x] Routage Intelligent VLM pour les PDF (`pipeline/transform/vlm_extractor.py`) :
  - Voie rapide PyMuPDF pour les pages avec texte natif (0 appel API, instantané)
  - Voie VLM Gemini (`gemini-3.5-flash`) avec transmission du document PDF complet (`application/pdf`) en un seul appel pour les scans et tableaux complexes
- [x] Découpage de tableaux Markdown avec préservation systématique des en-têtes et séparateurs (`chunk_markdown_table`)
- [x] Découpage complet du corpus : 293 fiches traitées, 340 chunks enrichis générés dans MinIO `askeservice-chunks`
- [x] Embeddings multilingues Sentence Transformers (`paraphrase-multilingual-MiniLM-L12-v2`)
- [x] Indexation ChromaDB : index vectoriel complet de 340 chunks (`data/index/chroma`)
- [x] Moteur de Recherche Hybride (`backend/services/rag.py`) : Dense (ChromaDB cosine) + Lexical (BM25 exact match) + Filtrage par métadonnées (`target_field`, filières, dates)
- [x] Validation de bout en bout de l'assistant RAG (FastAPI + Next.js) avec citation exacte des URLs sources officielles ENSAH

## Statut du milestone 4 — Déploiement Cloud (Semaine 4)

- [x] Choix technologique validé (ADR-003) : **Azure Container Apps (ACA)** avec abonnement *Azure for Students*
- [x] Région de déploiement testée et validée : **Spain Central** (plus faible latence vers le Maroc)
- [x] Méthode de déploiement retenue : Azure CLI en ligne de commande (contournant l'erreur `ExpressAzureMonitorLogDestNotSupported` du portail)
- [x] Registre d'images externe : GitHub Container Registry (`ghcr.io`)
- [x] Architecture Cloud Inférence : Frontend Next.js public HTTPS + Backend FastAPI interne avec index ChromaDB en lecture seule (scaling à 0 = 0,00 $ de consommation)
- [x] Image backend de production : `pipeline/`, modèle d'embeddings pré-téléchargé et index embarqué ou restauré depuis une archive privée
- [x] Script de déploiement reproductible `infrastructure/azure/deploy.ps1` et smoke test `infrastructure/azure/smoke-test.ps1`
- [x] Workflow CD manuel `.github/workflows/cd.yml` (publication `ghcr.io` + déploiement ACA)
- [x] Documentation de déploiement, coûts, logs et rollback dans `docs/deployment.md`
- [ ] **À faire (responsabilité binôme / manuel Azure)** : déploiement Azure effectif avec les identifiants du binôme dans **Spain Central**, puis vérification de l’URL publique HTTPS du frontend (`infrastructure/azure/smoke-test.ps1 -BaseUrl "https://<frontend>.spaincentral.azurecontainerapps.io"` : `/api/v1/health`, `chroma_index_exists`, `ask` avec sources) et preuve/URL à conserver.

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

## Docker

```powershell
Copy-Item .env.example .env
docker compose -f infrastructure/docker-compose.yml up --build
```

Avec Airflow (profil `pipeline`) :

```powershell
docker compose -f infrastructure/docker-compose.yml --profile pipeline up --build
```

Le frontend Next.js est alors accessible sur http://localhost:3000 ; Airflow sur
http://localhost:8080 et le mot de passe admin est généré dans les logs du conteneur.

## Monitoring et Observabilité

AskEService intègre une observabilité complète (DevOps, MLOps / RAG et retours utilisateurs) :

- **Métriques Prometheus (`/metrics`)** : Débit des requêtes, latence p95 décomposée (Recherche hybride ChromaDB/BM25 vs Inférence LLM Gemini), répartition des intentions et taux de sources trouvées.
- **Traçabilité `X-Request-ID`** : Corrélation de bout en bout entre l'interface utilisateur, l'API et les logs structurés JSON.
- **Feedback Loop utilisateur** : Boutons 👍 / 👎 sur les réponses dans l'interface Next.js, persistés avec endpoint dédié `/api/v1/feedback`.
- **Tableau de bord Grafana local** : Accessible sur [http://localhost:3001](http://localhost:3001) (`admin` / `admin`) avec tableau de bord préconfiguré via Docker Compose.
- **Production Cloud** : Ingestion automatique des logs JSON par Azure Log Analytics Workspace sans surcoût d'infrastructure fixe.

Détails complets et requêtes KQL dans [docs/monitoring.md](docs/monitoring.md).

## Déploiement Cloud (Azure Container Apps)

L'application d'inférence (FastAPI, Next.js, ChromaDB) est préparée pour **Azure Container Apps (ACA)** avec l'abonnement *Azure for Students* (région **Spain Central**) :

- **Frontend** : Container App Next.js avec Ingress public HTTPS (port 3000).
- **Backend** : Container App FastAPI avec Ingress interne sécurisé, pipeline embarqué, modèle multilingue Sentence Transformers pré-téléchargé et index ChromaDB en lecture seule. Le frontend Next.js proxifie les appels `/api/v1/*` côté serveur via `BACKEND_URL`, ce qui évite d'exposer le backend publiquement.
- **Registre de conteneurs** : GitHub Container Registry (`ghcr.io`), gratuit et accessible publiquement sans nécessiter d'Azure Container Registry (ACR).
- **Secrets** : `GEMINI_API_KEY` et l'URL privée de l'archive d'index via les secrets Azure Container Apps.
- **Coût** : Couvert par le quota gratuit mensuel d'ACA (180 000 vCPU-secondes gratuites, scaling à 0 en inactivité = 0,00 $ de facturation).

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

- Membre A — Data Engineering et infrastructure : scraping, Data Lake, Airflow,
  Docker, déploiement, logs, CI/CD.
- Membre B — NLP/RAG, API et interface : découpage, embeddings, ChromaDB, prompt,
  évaluation, FastAPI, Next.js, affichage des sources.

Voir `CONTRIBUTING.md` pour les règles Git et les conventions de commits.
