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
- le modèle est configurable via `GEMINI_MODEL` (valeur par défaut `gemini-2.5-flash`) ;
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

- Statut : en attente (fin de semaine 3)

Options du cahier des charges : Hugging Face Spaces (recommandée), VM cloud gratuite
(Oracle Free Tier, Azure for Students) ou services Azure managés. La décision sera prise
avec des mesures réelles : taille de l'index, mémoire, latence et quotas du LLM.

## ADR-004 — Organisation Git

- Statut : acceptée

Branche de jalon : `milestone-1`. Une branche par fonctionnalité, une pull request par
changement, CI verte et relecture par le second membre avant fusion.
