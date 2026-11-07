# Contribution

## Mise en place

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements/dev.txt -r requirements/pipeline.txt
pre-commit install
```

Créer ensuite un fichier `.env` à partir de `.env.example` et y placer sa propre clé
Gemini. Ne jamais committer ce fichier.

## Branches

- `main` : branche stable, protégée.
- `milestone-1` : branche du jalon en cours.
- `feature/<sujet>`, `fix/<sujet>`, `docs/<sujet>` : branches de travail.

Une branche par fonctionnalité, fusionnée par pull request.

## Commits

Format Conventional Commits :

```text
<type>(<portée optionnelle>): <description courte>
```

Types acceptés : `feat`, `fix`, `docs`, `test`, `refactor`, `ci`, `chore`.

Exemples :

```text
feat(backend): ajouter l'endpoint de santé
fix(pipeline): respecter le délai entre les requêtes
docs: décrire l'architecture du pipeline
```

## Avant chaque commit

Les hooks pre-commit exécutent automatiquement Ruff et quelques vérifications de base.
Pour lancer toutes les vérifications manuellement :

```powershell
pre-commit run --all-files
ruff check .
ruff format --check .
pytest
```

## Pull requests

- Décrire l'objectif et les changements.
- Vérifier que la CI est verte.
- Faire relire la pull request par le second membre.
- Ne jamais inclure de secret, de fichier `.env` ou le cahier des charges PDF.
