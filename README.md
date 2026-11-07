# AskEService

Assistant conversationnel pour les e-services : collecte automatisée de pages, nettoyage,
découpage, indexation vectorielle et réponses en langage naturel avec citation des sources.

Projet Cloud / DevOps / MLOps — sujet n°1 « Leveraging LLMs in cloud ».

## Statut du milestone 1 (semaine 1)

- [x] Branche `milestone-1` et structure du dépôt
- [x] Squelettes FastAPI, Streamlit et DAG Airflow
- [x] API LLM choisie : Gemini (clé personnelle par membre)
- [x] Ruff, pre-commit et CI GitHub Actions
- [x] Choix de l'e-service cible : ENSAH e-Services
- [x] Vérification du `robots.txt` : aucune directive `Disallow`
- [x] Corpus de test initial : `docs/evaluation.md`
- [x] Accès authentifié e-Services préparé (identifiants locaux uniquement)

## Architecture

```text
E-service cible
      |
      v
Scraping (requests + BeautifulSoup)        <- Airflow orchestre le pipeline local
      |
      v
Data Lake local : data/raw -> data/clean -> data/chunks
      |
      v
Embeddings multilingues -> ChromaDB (index en lecture seule)
      |
      v
Backend FastAPI (RAG) -> API Gemini
      |
      v
Interface Streamlit (réponse + sources)
```

Détails dans `docs/architecture.md`.

## Source de données : ENSAH e-Services

- Pages publiques retenues pour la V1 et la démonstration : FAQ e-services,
  fichiers et formulaires, e-Inscription.
- Page interne `rechercheCours.php` : accessible uniquement avec un CNE/Code Massar.
  Elle est réservée aux tests du binôme, avec l'accord de l'établissement.
- `robots.txt` consulté : aucune directive `Disallow`.
- Les données collectées restent dans `data/` (hors Git). Aucune donnée personnelle
  n'est journalisée ni publiée.
- Identifiants locaux : `ESERVICES_USERNAME`, `ESERVICES_PASSWORD` ou
  `ESERVICES_SESSION_COOKIE` dans `.env`. Ils ne doivent jamais être commités.

## Pile technique

Python 3.11, Apache Airflow, pandas, spaCy, Sentence Transformers, ChromaDB, FastAPI,
Streamlit, API Gemini, Docker, GitHub Actions, Ruff.

## Structure du dépôt

```text
askeservice/
├── pipeline/            # Scraping, transformation, DAG Airflow
│   ├── dags/
│   ├── scraping/
│   └── transform/
├── backend/             # API FastAPI
│   ├── api/
│   ├── core/
│   ├── services/
│   └── tests/
├── frontend/            # Interface Streamlit
├── infrastructure/      # Docker et Docker Compose
├── data/                # raw / clean / chunks (hors Git)
├── docs/                # Architecture, décisions, CI/CD
├── requirements/        # Dépendances par domaine
├── .github/workflows/   # CI GitHub Actions
├── .env.example
├── .pre-commit-config.yaml
├── .gitignore
└── README.md
```

## Prérequis

- Python 3.11 ou plus récent
- Git
- Docker Desktop (optionnel, pour Docker Compose)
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

## Lancer l'application

Terminal 1, backend :

```powershell
uvicorn backend.main:app --reload --port 8000
```

Terminal 2, interface :

```powershell
streamlit run frontend/app.py
```

- Interface : http://localhost:8501
- Documentation API : http://localhost:8000/docs
- Santé du service : http://localhost:8000/api/v1/health

Sans index ChromaDB, l'API répond « Information non trouvée dans les sources
disponibles. ». L'index est produit par le pipeline et l'étape RAG (semaine 3).

## Docker

```powershell
Copy-Item .env.example .env
docker compose -f infrastructure/docker-compose.yml up --build
```

Avec Airflow (profil `pipeline`) :

```powershell
docker compose -f infrastructure/docker-compose.yml --profile pipeline up --build
```

Airflow est alors accessible sur http://localhost:8080 ; le mot de passe admin est généré
dans les logs du conteneur.

## Pipeline de données

Le DAG `askeservice_pipeline` enchaîne :

1. `scrape_pages` : collecte les URLs de `SCRAPE_URLS` dans `data/raw/` en respectant
   `robots.txt` et un délai entre requêtes ; les pages internes utilisent une session
   e-Services si les identifiants locaux sont fournis ;
2. `clean_pages` : supprime menus et scripts, normalise le texte et détecte la langue
   dans `data/clean/` ;
3. `chunk_text` : découpe en segments avec chevauchement et métadonnées dans
   `data/chunks/`.

Les embeddings et l'indexation ChromaDB seront ajoutés à l'étape RAG (semaine 3).

Exécution manuelle d'une étape :

```powershell
python -c "from pipeline.scraping.scraper import scrape; print(scrape())"
python -c "from pipeline.transform.cleaner import clean_all; print(clean_all())"
python -c "from pipeline.transform.chunker import chunk_all; print(chunk_all())"
```

Les pages publiques servent de corpus de secours et de démonstration. Les identifiants
e-Services sont optionnels ; sans eux, les URLs internes sont ignorées avec un message
d'erreur explicite.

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
  évaluation, FastAPI, Streamlit, affichage des sources.

Voir `CONTRIBUTING.md` pour les règles Git et les conventions de commits.
