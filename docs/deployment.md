# Déploiement Azure Container Apps

L'application d'inférence AskEService est déployée sur **Azure Container Apps (ACA)** dans
la région **Spain Central**. Le pipeline de données (Airflow, MinIO, PostgreSQL) reste local.

```text
Internet
   |
   v
Frontend Next.js (ingress public HTTPS, port 3000)
   |  proxy serveur /api/v1/*
   v
Backend FastAPI (ingress interne, port 8000)
   |-- index ChromaDB en lecture seule
   |-- modèle d'embeddings Sentence Transformers
   v
API Gemini
```

## Deux modes pour l'index ChromaDB

L'index contient des extraits de notifications e-Services : il **ne doit pas être commité**.
Deux modes sont supportés :

1. **Index embarqué dans l'image** (déploiement local avec `deploy.ps1`) : le script
   construit l'image backend avec `data/index/chroma`.
2. **Index restauré au démarrage** (workflow CD) : l'image ne contient pas l'index ;
   le backend le télécharge depuis une archive privée (`INDEX_ARCHIVE_URL`) et la
   décompresse dans `CHROMA_PATH`.

Dans les deux cas, l'index est chargé en lecture seule par le backend.

## Prérequis

- Un abonnement Azure for Students actif et `az` installé (`az login`).
- Docker Desktop.
- Un jeton GitHub avec le droit `write:packages` pour publier sur `ghcr.io`.
- Une clé API Gemini.
- L'index local `data/index/chroma/chroma.sqlite3` pour le mode embarqué.

## Préparer l'archive privée de l'index (mode CD)

Depuis la racine du dépôt, après `chunk_all()` et `embed_and_index()` :

```powershell
Compress-Archive -Path data/index/chroma/* -DestinationPath chroma-index.zip -Force
(Get-FileHash chroma-index.zip -Algorithm SHA256).Hash
```

Déposer `chroma-index.zip` dans un stockage privé (Blob Azure, release privée, etc.) et
conserver une URL de téléchargement valide. Cette URL et son empreinte SHA-256 sont des
secrets : ne jamais les committer.

## Déploiement local (index embarqué)

```powershell
az login
$env:GHCR_TOKEN = "<jeton GitHub write:packages>"
$env:GEMINI_API_KEY = "<clé Gemini>"

./infrastructure/azure/deploy.ps1 `
  -ImageOwner "<compte-github>" `
  -Tag "v1" `
  -ResourceGroup "rg-askeservice" `
  -Location "spaincentral"
```

Le script :

1. construit les images backend et frontend ;
2. les publie sur `ghcr.io/<compte>/askeservice-{backend,frontend}` ;
3. crée le groupe de ressources et l'environnement ACA si nécessaire ;
4. crée ou met à jour les Container Apps ;
5. configure le secret `GEMINI_API_KEY`, l'ingress interne du backend et l'ingress
   public du frontend ;
6. affiche l'URL publique du frontend.

Options utiles :

```powershell
# Ne pas reconstruire les images, seulement redéployer un tag existant
./infrastructure/azure/deploy.ps1 -ImageOwner "<compte>" -Tag "v1" -SkipBuild

# Déployer et lancer le smoke test à la fin
./infrastructure/azure/deploy.ps1 -ImageOwner "<compte>" -Tag "v1" -RunSmokeTest
```

## Déploiement par GitHub Actions (index téléchargé)

Le workflow `.github/workflows/cd.yml` est **manuel** (`workflow_dispatch`) pour éviter
tout coût involontaire. Il construit les images sans index, les publie sur `ghcr.io`,
puis exécute `deploy.ps1` avec une archive d'index privée.

Secrets GitHub à configurer :

| Secret | Rôle |
| --- | --- |
| `AZURE_CREDENTIALS` | Identifiants du service principal Azure |
| `GEMINI_API_KEY` | Clé API Gemini injectée dans le backend |
| `INDEX_ARCHIVE_URL` | URL privée de l'archive `chroma-index.zip` |
| `INDEX_ARCHIVE_SHA256` | Empreinte SHA-256 de l'archive (optionnel mais recommandé) |

Lancer ensuite **Actions → CD → Run workflow**.

## Vérification après déploiement

```powershell
./infrastructure/azure/smoke-test.ps1 -BaseUrl "https://<frontend>.spaincentral.azurecontainerapps.io"
```

Le smoke test vérifie :

- `/api/v1/health` répond `status=ok` ;
- `chroma_index_exists=true` (index présent dans le backend) ;
- `/api/v1/ask` renvoie une réponse `found=true` avec au moins une source.

Vérification manuelle :

```powershell
Invoke-RestMethod "https://<frontend>.spaincentral.azurecontainerapps.io/api/v1/health"
```

Un `chroma_index_exists=false` signifie que l'archive n'a pas été restaurée : vérifier
`INDEX_ARCHIVE_URL`, les droits de lecture de l'archive et les logs du backend.

## Mise à jour de l'index

- Mode embarqué : reconstruire l'index en local, puis relancer `deploy.ps1` avec un
  nouveau `-Tag`.
- Mode CD : remplacer l'archive privée, mettre à jour `INDEX_ARCHIVE_URL` et
  `INDEX_ARCHIVE_SHA256`, puis redémarrer une révision :

```powershell
az containerapp revision restart `
  --name askeservice-backend `
  --resource-group rg-askeservice `
  --revision (az containerapp revision list -n askeservice-backend -g rg-askeservice --query "[0].name" -o tsv)
```

## Logs et diagnostic

```powershell
az containerapp logs show -n askeservice-backend -g rg-askeservice --follow
az containerapp logs show -n askeservice-frontend -g rg-askeservice --follow
```

L'environnement ACA est créé avec `--logs-destination none` pour contourner l'erreur
`ExpressAzureMonitorLogDestNotSupported` du portail. Les logs restent consultables via
`az containerapp logs show`.

## Coûts et cycle de vie

- ACA est couvert par le quota gratuit mensuel (180 000 vCPU-secondes et
  360 000 GiB-secondes).
- `--min-replicas 0` : les conteneurs s'arrêtent en inactivité, ce qui ramène la
  consommation à 0,00 $ hors stockage réseau éventuel.
- Le premier appel après une période d'inactivité subit un cold start (restauration de
  l'index et chargement du modèle d'embeddings). Le modèle est pré-téléchargé dans
  l'image pour limiter ce délai.
- Supprimer les ressources si la démonstration est terminée :

```powershell
az group delete --name rg-askeservice --yes --no-wait
```

## Rollback

```powershell
az containerapp revision list -n askeservice-frontend -g rg-askeservice -o table
az containerapp revision activate -n askeservice-frontend -g rg-askeservice --revision <revision>
```

Répéter la même opération pour `askeservice-backend`.

## Dépannage

| Symptôme | Cause probable | Action |
| --- | --- | --- |
| `chroma_index_exists=false` | Archive absente ou URL invalide | Vérifier `INDEX_ARCHIVE_URL` et les logs backend |
| `503` sur `/api/v1/ask` | `GEMINI_API_KEY` absente | Renseigner le secret ACA |
| Frontend `503` | Backend interne injoignable | Vérifier `BACKEND_URL` et l'ingress interne |
| Cold start long | Modèle non pré-téléchargé | Construire l'image avec `PRELOAD_EMBEDDING_MODEL=1` |
| Image privée non tirée | Identifiants ghcr absents | Vérifier `az containerapp registry show` |
