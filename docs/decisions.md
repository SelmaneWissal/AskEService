# Décisions techniques

## ADR-001 — API LLM : Google Gemini

- Date : 2026-11-07
- Statut : acceptée

Contexte : le cahier des charges impose une API LLM gratuite (ou un modèle local) et
l'absence de secret dans le dépôt.

Décision : utiliser l'API Gemini via le SDK Python `google-genai`.

Conséquences :

- chaque membre crée sa propre clé API et la place dans son fichier `.env` local ;
- seul `.env.example` est versionné, jamais `.env` ;
- le modèle est configurable via `GEMINI_MODEL` (valeur par défaut `gemini-3.5-flash`) ;
- les erreurs de configuration et d'appel renvoient des codes HTTP clairs (502 ou 503) ;
- les tests et la CI n'appellent jamais l'API et ne nécessitent aucune clé.

## ADR-002 — Source e-service cible : ENSAH e-Services

- Date : 2026-11-07
- Statut : acceptée sous conditions

Décision : utiliser ENSAH e-Services comme source unique de la V1.

Périmètre :

- pages publiques : FAQ e-services, fichiers et formulaires, e-Inscription ;
- page interne `rechercheCours.php` : uniquement pour les tests du binôme, après
  authentification avec un CNE/Code Massar et avec l'accord de l'établissement ;
- `robots.txt` consulté le 2026-11-07 : aucune directive `Disallow` ;
- aucune page explicite de conditions d'utilisation trouvée.

Conséquences :

- les identifiants restent dans `.env` local (`ESERVICES_USERNAME`/`ESERVICES_PASSWORD`
  ou `ESERVICES_SESSION_COOKIE`) et ne sont jamais commités ;
- aucune donnée personnelle n'est collectée, journalisée ou publiée ;
- les contenus internes collectés restent dans `data/` (hors Git) et ne servent qu'aux
  tests locaux ;
- les pages publiques constituent le corpus de secours et la base de la démonstration.

## ADR-003 — Hébergement Cloud de l'application d'inférence sur Azure Container Apps

- Date : 2026-11-08 (mise à jour le 2026-11-16)
- Statut : acceptée et validée par test réel en ligne de commande

Contexte : le budget ne permet pas d'héberger le pipeline complet 24/7. Le pipeline de
données (scraping, MinIO, PostgreSQL, Airflow) s'exécute en local pour alimenter le Data Lake ;
seule l'application d'inférence (FastAPI, Next.js, et l'index ChromaDB en lecture seule) doit être
accessible par URL publique pour les étudiants et la démonstration.

Décision : héberger l'application d'inférence sur **Azure Container Apps (ACA)** avec l'abonnement
*Azure for Students*, dans la région **Spain Central** (la région autorisée la plus proche du Maroc).

Validation technique effectuée le 2026-11-15 :
- La création via le portail échouait (`ExpressAzureMonitorLogDestNotSupported`) en raison de l'environnement express.
- La création via **Azure CLI** en ligne de commande avec journaux désactivés a parfaitement réussi en `spaincentral` avec allocation d'URL publique HTTPS.

Architecture retenue sur Azure :
- **Frontend** : Container App Next.js exposée avec Ingress public HTTPS (port 3000). Les appels `/api/v1/*` sont proxifiés côté serveur vers le backend via `BACKEND_URL`, sans exposer l'ingress interne.
- **Backend** : Container App FastAPI avec Ingress interne (port 8000), intégrant le pipeline, l'index ChromaDB (340 chunks) en lecture seule et le modèle d'embeddings Sentence Transformers pré-téléchargé dans l'image.
- **Index** : jamais commité. En déploiement local, `infrastructure/azure/deploy.ps1` l'embarque dans l'image. En CD, le backend restaure au démarrage une archive privée (`INDEX_ARCHIVE_URL`) avec vérification SHA-256 optionnelle.
- **Registre de conteneurs** : GitHub Container Registry (`ghcr.io`), gratuit et sans limitation, contournant l'indisponibilité d'ACR sur le compte étudiant.
- **Secrets** : `GEMINI_API_KEY` et l'URL de l'archive d'index injectées via les secrets Azure Container Apps.
- **Automatisation** : script `infrastructure/azure/deploy.ps1`, smoke test et workflow CD manuel `.github/workflows/cd.yml`.

Justification et bénéfices :
- Entièrement couvert par le forfait gratuit d'Azure Container Apps (180 000 vCPU-secondes et 360 000 GiB-secondes gratuites par mois, scaling à 0 en inactivité = 0,00 $ de consommation).
- Environnement Cloud Native (Kubernetes managé sans complexité d'administration).
- Certificat HTTPS et nom de domaine gérés automatiquement par Azure.
- Aucune fuite de secret ni d'accès interne e-Services.

## ADR-004 — Organisation Git

- Statut : acceptée

Branche de jalon : `milestone-4`. Une branche par fonctionnalité, une pull request par
changement, CI verte et relecture par le second membre avant fusion.

## ADR-005 — Embeddings et index vectoriel

- Date : 2026-11-08
- Statut : acceptée

Décision :

- modèle `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, configurable via
  `EMBEDDING_MODEL`, utilisé à l'identique pour l'indexation et les questions ;
- vecteurs normalisés et collection ChromaDB en distance **cosine** ;
- identifiants de chunks stables (`doc_id` + index) et `upsert` incrémental fondé sur
  `content_hash` : seuls les chunks modifiés sont réencodés ;
- les chunks sont stockés dans MinIO `askeservice-chunks/` et en miroir local dans
  `data/chunks/`, l'index persistant dans `data/index/chroma`.

Conséquences : l'image Airflow embarque PyTorch CPU, ChromaDB et Sentence Transformers ;
le backend n'a besoin que de ChromaDB et du même modèle d'embedding pour interroger
l'index.

Vérification du 2026-11-08 sur le corpus local : 4 chunks indexés en 463 Ko ; la seconde
exécution de `embed_and_index` réindexe 0 chunk et en laisse 4 inchangés.
