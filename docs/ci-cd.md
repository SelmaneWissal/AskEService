# Règles CI/CD

## Intégration continue

Le workflow `.github/workflows/ci.yml` s'exécute sur chaque push vers `main` ou une
branche `milestone-*`, ainsi que sur chaque pull request.

Deux jobs sont obligatoires :

- `lint` : `ruff check .` et `ruff format --check .` ;
- `tests` : `pytest` avec rapport de couverture.

Une pull request ne peut être fusionnée que si les deux jobs sont verts et si le second
membre a relu le code. Les tests simulent l'authentification e-Services : aucun identifiant
réel, aucun appel réseau et aucune donnée interne ne sont utilisés en CI.

## Règles Git

- Ne jamais pousser directement sur `main` : passer par une branche et une pull request.
- Nommer les branches `feature/<sujet>`, `fix/<sujet>` ou `docs/<sujet>`.
- Utiliser des commits explicites de type Conventional Commits (`feat:`, `fix:`, `docs:`,
  `test:`, `ci:`, `chore:`).
- Installer les hooks avant de contribuer : `pre-commit install`.
- Ne jamais committer `.env`, une clé API, un token ou le cahier des charges PDF.

## Déploiement continu

Le déploiement sera ajouté après la décision d'hébergement de la fin de semaine 3
(voir `docs/decisions.md`). Les secrets de déploiement seront stockés dans les secrets
GitHub Actions, jamais dans le dépôt.
