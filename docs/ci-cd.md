# Règles CI/CD

## Intégration continue

Le workflow `.github/workflows/ci.yml` s'exécute sur chaque push vers `main` ou une
branche `milestone-*`, ainsi que sur chaque pull request.

Deux jobs sont obligatoires :

- `lint` : `ruff check .` et `ruff format --check .` ;
- `tests` : `pytest` avec rapport de couverture.

Une pull request ne peut être fusionnée que si les deux jobs sont verts et si le second
membre a relu le code. Les tests simulent l'authentification e-Services : aucun identifiant
réel, aucun appel réseau et aucune donnée interne ne sont utilisés en CI. ChromaDB est
installé via `requirements/dev.txt`, mais aucun modèle d'embedding n'est téléchargé :
les tests d'indexation injectent un encodeur factice.

## Règles Git

- Ne jamais pousser directement sur `main` : passer par une branche et une pull request.
- Nommer les branches `feature/<sujet>`, `fix/<sujet>` ou `docs/<sujet>`.
- Utiliser des commits explicites de type Conventional Commits (`feat:`, `fix:`, `docs:`,
  `test:`, `ci:`, `chore:`).
- Installer les hooks avant de contribuer : `pre-commit install`.
- Ne jamais committer `.env`, une clé API, un token ou le cahier des charges PDF.

## Déploiement continu

Le déploiement sera ajouté après la mise en œuvre de l'hébergement retenu dans
l'ADR-003 (Hugging Face Spaces, avec repli VM gratuite si les quotas sont insuffisants).
Les secrets de déploiement seront stockés dans les secrets GitHub Actions, jamais dans
le dépôt.
