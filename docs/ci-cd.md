# Règles CI/CD

## Intégration continue

Le workflow `.github/workflows/ci.yml` s'exécute sur chaque push vers `main` ou une
branche `milestone-*`, ainsi que sur chaque pull request.

Quatre jobs sont obligatoires :

- `lint` : `ruff check .` et `ruff format --check .` ;
- `frontend` : `pnpm install --frozen-lockfile`, `pnpm typecheck` et `pnpm build`
  (Node.js 22) ;
- `docker` : validation syntaxique des Dockerfiles backend et frontend avec
  `docker buildx build --check` ;
- `tests` : `pytest` avec rapport de couverture.

Une pull request ne peut être fusionnée que si les jobs sont verts et si le second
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

Le déploiement cible Azure Container Apps (ADR-003). Le frontend Next.js est construit
en mode `standalone` et exposé sur le port 3000 ; il proxifie les appels `/api/v1/*`
vers le backend interne via `BACKEND_URL`. Les images sont publiées sur GitHub Container
Registry (`ghcr.io`).

Le workflow `.github/workflows/cd.yml` est déclenché manuellement
(`workflow_dispatch`) pour garder la maîtrise des coûts. Il construit et publie les deux
images, puis exécute `infrastructure/azure/deploy.ps1` avec les secrets GitHub :

- `AZURE_CREDENTIALS` : identifiants du service principal Azure ;
- `GEMINI_API_KEY` : clé API Gemini ;
- `INDEX_ARCHIVE_URL` et `INDEX_ARCHIVE_SHA256` : archive privée de l'index ChromaDB.

L'index n'est jamais commité. En déploiement local, `deploy.ps1` peut l'embarquer dans
l'image ; en CI, le backend le restaure au démarrage depuis l'archive privée. La
procédure complète, le smoke test, les coûts et le rollback sont décrits dans
`docs/deployment.md`.
