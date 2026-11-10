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

## ADR-003 — Hébergement de l'application d'inférence

- Date : 2026-11-08
- Statut : acceptée sous réserve des mesures de déploiement

Contexte : le budget ne permet pas d'héberger le pipeline complet. Le pipeline de
données (scraping, MinIO, PostgreSQL, Airflow) reste local ; seule l'application
d'inférence (FastAPI, Streamlit, index ChromaDB en lecture seule) doit être accessible
par URL.

Décision : héberger l'application d'inférence sur **Hugging Face Spaces** (option A du
cahier des charges), avec un conteneur Docker pour le backend et l'interface, et l'index
ChromaDB publié en lecture seule avec l'image.

Justification :

- offre gratuite avec URL publique, conforme à l'option recommandée par le sujet ;
- le Data Lake et Airflow restent locaux, ce qui évite les quotas de calcul lourds ;
- l'index ne change qu'après une exécution du pipeline : une publication périodique
  suffit.

Conséquences et points à mesurer avant la mise en ligne :

- taille de l'index (`data/index/chroma`) et du modèle d'embedding dans l'image : 463 Ko
  mesurés pour le corpus local de 4 chunks, à remesurer sur le corpus notifications ;
- mémoire du backend et latence du endpoint `/ask` ;
- quotas de l'API Gemini et comportement en cas de dépassement ;
- disque éphémère : l'index est rechargé au démarrage et doit être versionné avec
  l'image ou téléchargé depuis un stockage persistant ;
- repli si les limites du forfait sont dépassées : VM gratuite (Oracle Free Tier ou
  Azure for Students) avec Docker Compose.

## ADR-004 — Organisation Git

- Statut : acceptée

Branche de jalon : `milestone-3`. Une branche par fonctionnalité, une pull request par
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
