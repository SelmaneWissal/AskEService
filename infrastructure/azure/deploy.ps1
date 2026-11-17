[CmdletBinding()]
param(
    [string]$ResourceGroup = "rg-askeservice",
    [string]$Location = "spaincentral",
    [string]$EnvironmentName = "askeservice-env",
    [string]$BackendApp = "askeservice-backend",
    [string]$FrontendApp = "askeservice-frontend",
    [string]$Registry = "ghcr.io",
    [string]$ImageOwner = $env:GHCR_USERNAME,
    [string]$Tag = (Get-Date -Format "yyyyMMddHHmmss"),
    [string]$GeminiApiKey = $env:GEMINI_API_KEY,
    [string]$IndexArchiveUrl = $env:INDEX_ARCHIVE_URL,
    [string]$IndexArchiveSha256 = $env:INDEX_ARCHIVE_SHA256,
    [string]$RegistryUsername = $env:GHCR_USERNAME,
    [string]$RegistryPassword = $env:GHCR_TOKEN,
    [string]$IndexDir = "data/index/chroma",
    [switch]$SkipBuild,
    [switch]$SkipPush,
    [switch]$RunSmokeTest
)

$ErrorActionPreference = "Stop"

function Assert-Command {
    param([string]$Name)
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Commande requise introuvable : $Name"
    }
}

function Invoke-Native {
    param(
        [string]$Command,
        [string[]]$Arguments
    )
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "La commande '$Command' a échoué avec le code $LASTEXITCODE."
    }
}

Assert-Command "az"
Assert-Command "docker"

if ([string]::IsNullOrWhiteSpace($ImageOwner)) {
    throw "ImageOwner est requis (ex: -ImageOwner mon-compte-github ou GHCR_USERNAME)."
}

$indexBaked = Test-Path (Join-Path $IndexDir "chroma.sqlite3")
if (-not $indexBaked -and [string]::IsNullOrWhiteSpace($IndexArchiveUrl)) {
    throw "Aucun index trouvé dans '$IndexDir' et INDEX_ARCHIVE_URL est vide."
}
if ([string]::IsNullOrWhiteSpace($GeminiApiKey)) {
    Write-Warning "GEMINI_API_KEY est vide : /api/v1/ask répondra 503."
}

$backendImage = "$Registry/$ImageOwner/askeservice-backend:$Tag"
$frontendImage = "$Registry/$ImageOwner/askeservice-frontend:$Tag"

if (-not $SkipBuild) {
    Write-Host "Construction de l'image backend : $backendImage"
    Invoke-Native "docker" @(
        "build", "--pull",
        "-f", "infrastructure/docker/backend.Dockerfile",
        "-t", $backendImage,
        "--build-arg", "INDEX_DIR=$IndexDir",
        "."
    )

    Write-Host "Construction de l'image frontend : $frontendImage"
    Invoke-Native "docker" @(
        "build", "--pull",
        "-f", "infrastructure/docker/frontend.Dockerfile",
        "-t", $frontendImage,
        "."
    )
}

if (-not $SkipPush) {
    if (-not [string]::IsNullOrWhiteSpace($RegistryPassword)) {
        $RegistryPassword | docker login $Registry --username $RegistryUsername --password-stdin
        if ($LASTEXITCODE -ne 0) {
            throw "Connexion à $Registry impossible."
        }
    }
    Invoke-Native "docker" @("push", $backendImage)
    Invoke-Native "docker" @("push", $frontendImage)
}

Write-Host "Préparation du groupe de ressources et de l'environnement Azure Container Apps."
Invoke-Native "az" @("group", "create", "--name", $ResourceGroup, "--location", $Location, "--output", "none")

$environmentExists = az containerapp env show --name $EnvironmentName --resource-group $ResourceGroup --query name --output tsv 2>$null
if ([string]::IsNullOrWhiteSpace($environmentExists)) {
    Invoke-Native "az" @(
        "containerapp", "env", "create",
        "--name", $EnvironmentName,
        "--resource-group", $ResourceGroup,
        "--location", $Location,
        "--logs-destination", "none",
        "--output", "none"
    )
}

$secretArgs = @()
if (-not [string]::IsNullOrWhiteSpace($GeminiApiKey)) {
    $secretArgs += "gemini-api-key=$GeminiApiKey"
}
if (-not [string]::IsNullOrWhiteSpace($IndexArchiveUrl)) {
    $secretArgs += "index-archive-url=$IndexArchiveUrl"
}
if (-not [string]::IsNullOrWhiteSpace($IndexArchiveSha256)) {
    $secretArgs += "index-archive-sha256=$IndexArchiveSha256"
}

$backendEnv = @(
    "ENVIRONMENT=production",
    "LOG_LEVEL=INFO",
    "DATA_DIR=/app/data",
    "CHROMA_PATH=/app/data/index/chroma",
    "CHROMA_COLLECTION=askeservice_chunks"
)
if (-not [string]::IsNullOrWhiteSpace($GeminiApiKey)) {
    $backendEnv += "GEMINI_API_KEY=secretref:gemini-api-key"
}
if (-not [string]::IsNullOrWhiteSpace($IndexArchiveUrl)) {
    $backendEnv += "INDEX_ARCHIVE_URL=secretref:index-archive-url"
}
if (-not [string]::IsNullOrWhiteSpace($IndexArchiveSha256)) {
    $backendEnv += "INDEX_ARCHIVE_SHA256=secretref:index-archive-sha256"
}

$backendExists = az containerapp show --name $BackendApp --resource-group $ResourceGroup --query name --output tsv 2>$null
if ([string]::IsNullOrWhiteSpace($backendExists)) {
    Write-Host "Création du backend interne : $BackendApp"
    $createArgs = @(
        "containerapp", "create",
        "--name", $BackendApp,
        "--resource-group", $ResourceGroup,
        "--environment", $EnvironmentName,
        "--image", $backendImage,
        "--ingress", "internal",
        "--target-port", "8000",
        "--transport", "http",
        "--min-replicas", "0",
        "--max-replicas", "1",
        "--cpu", "1.0",
        "--memory", "2.0Gi",
        "--env-vars"
    ) + $backendEnv
    if ($secretArgs.Count -gt 0) {
        $createArgs += @("--secrets") + $secretArgs
    }
    if (-not [string]::IsNullOrWhiteSpace($RegistryPassword)) {
        $createArgs += @(
            "--registry-server", $Registry,
            "--registry-username", $RegistryUsername,
            "--registry-password", $RegistryPassword
        )
    }
    Invoke-Native "az" $createArgs
} else {
    Write-Host "Mise à jour du backend interne : $BackendApp"
    if ($secretArgs.Count -gt 0) {
        Invoke-Native "az" (@(
            "containerapp", "secret", "set",
            "--name", $BackendApp,
            "--resource-group", $ResourceGroup,
            "--secrets"
        ) + $secretArgs)
    }
    if (-not [string]::IsNullOrWhiteSpace($RegistryPassword)) {
        Invoke-Native "az" @(
            "containerapp", "registry", "set",
            "--name", $BackendApp,
            "--resource-group", $ResourceGroup,
            "--server", $Registry,
            "--username", $RegistryUsername,
            "--password", $RegistryPassword
        )
    }
    Invoke-Native "az" (@(
        "containerapp", "update",
        "--name", $BackendApp,
        "--resource-group", $ResourceGroup,
        "--image", $backendImage,
        "--set-env-vars"
    ) + $backendEnv)
}

$backendFqdn = az containerapp show --name $BackendApp --resource-group $ResourceGroup --query "properties.configuration.ingress.fqdn" --output tsv
if ([string]::IsNullOrWhiteSpace($backendFqdn)) {
    throw "FQDN interne du backend introuvable."
}
$backendUrl = "https://$backendFqdn"

$frontendEnv = @(
    "BACKEND_URL=$backendUrl",
    "NODE_ENV=production"
)
$frontendExists = az containerapp show --name $FrontendApp --resource-group $ResourceGroup --query name --output tsv 2>$null
if ([string]::IsNullOrWhiteSpace($frontendExists)) {
    Write-Host "Création du frontend public : $FrontendApp"
    $createArgs = @(
        "containerapp", "create",
        "--name", $FrontendApp,
        "--resource-group", $ResourceGroup,
        "--environment", $EnvironmentName,
        "--image", $frontendImage,
        "--ingress", "external",
        "--target-port", "3000",
        "--transport", "http",
        "--min-replicas", "0",
        "--max-replicas", "1",
        "--cpu", "0.5",
        "--memory", "1.0Gi",
        "--env-vars"
    ) + $frontendEnv
    if (-not [string]::IsNullOrWhiteSpace($RegistryPassword)) {
        $createArgs += @(
            "--registry-server", $Registry,
            "--registry-username", $RegistryUsername,
            "--registry-password", $RegistryPassword
        )
    }
    Invoke-Native "az" $createArgs
} else {
    Write-Host "Mise à jour du frontend public : $FrontendApp"
    if (-not [string]::IsNullOrWhiteSpace($RegistryPassword)) {
        Invoke-Native "az" @(
            "containerapp", "registry", "set",
            "--name", $FrontendApp,
            "--resource-group", $ResourceGroup,
            "--server", $Registry,
            "--username", $RegistryUsername,
            "--password", $RegistryPassword
        )
    }
    Invoke-Native "az" (@(
        "containerapp", "update",
        "--name", $FrontendApp,
        "--resource-group", $ResourceGroup,
        "--image", $frontendImage,
        "--set-env-vars"
    ) + $frontendEnv)
}

$frontendFqdn = az containerapp show --name $FrontendApp --resource-group $ResourceGroup --query "properties.configuration.ingress.fqdn" --output tsv
if ([string]::IsNullOrWhiteSpace($frontendFqdn)) {
    throw "FQDN public du frontend introuvable."
}
$frontendUrl = "https://$frontendFqdn"

Invoke-Native "az" @(
    "containerapp", "update",
    "--name", $BackendApp,
    "--resource-group", $ResourceGroup,
    "--set-env-vars", "CORS_ORIGINS=$frontendUrl"
)

Write-Host ""
Write-Host "Déploiement terminé."
Write-Host "Frontend : $frontendUrl"
Write-Host "Backend  : $backendUrl (ingress interne)"
Write-Host "Santé    : $frontendUrl/api/v1/health"

if ($RunSmokeTest) {
    & (Join-Path $PSScriptRoot "smoke-test.ps1") -BaseUrl $frontendUrl
    if ($LASTEXITCODE -ne 0) {
        throw "Le smoke test a échoué."
    }
}
