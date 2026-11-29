[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$BaseUrl,
    [string]$Question = "Quels documents sont nécessaires pour un retrait temporaire du dossier ?",
    [int]$TopK = 4,
    [int]$HealthRetries = 20,
    [int]$RetryDelaySeconds = 15
)

$ErrorActionPreference = "Stop"
$BaseUrl = $BaseUrl.TrimEnd("/")

Write-Host "Vérification de la santé : $BaseUrl/api/v1/health"
$health = $null
for ($attempt = 1; $attempt -le $HealthRetries; $attempt++) {
    try {
        $health = Invoke-RestMethod -Uri "$BaseUrl/api/v1/health" -Method Get -TimeoutSec 60
        if ($health.status -eq "ok" -and $health.chroma_index_exists) {
            break
        }
    } catch {
        Write-Host "Tentative $attempt/$HealthRetries : service indisponible."
    }
    if ($attempt -lt $HealthRetries) {
        Start-Sleep -Seconds $RetryDelaySeconds
    }
}
if ($null -eq $health) {
    throw "Le service n'a pas répondu après $HealthRetries tentatives."
}
if ($health.status -ne "ok") {
    throw "Statut de santé inattendu : $($health.status)"
}
if (-not $health.chroma_index_exists) {
    throw "L'index ChromaDB n'est pas présent dans le conteneur backend."
}
Write-Host "Santé OK (environnement: $($health.environment))."

$payload = @{
    question = $Question
    top_k = $TopK
} | ConvertTo-Json -Depth 3
$body = [System.Text.Encoding]::UTF8.GetBytes($payload)

Write-Host "Question de test : $Question"
$answer = Invoke-RestMethod -Uri "$BaseUrl/api/v1/ask" -Method Post `
    -ContentType "application/json; charset=utf-8" -Body $body -TimeoutSec 180

if (-not $answer.found) {
    throw "Réponse non trouvée : $($answer.answer)"
}
$sources = @($answer.sources)
if ($sources.Count -eq 0) {
    throw "La réponse ne contient aucune source."
}

Write-Host "Réponse reçue avec $($sources.Count) source(s)."
foreach ($source in $sources) {
    Write-Host " - $($source.title) : $($source.url)"
}

Write-Host "Vérification des métriques de monitoring (/metrics)..."
try {
    $metrics = Invoke-WebRequest -Uri "$BaseUrl/metrics" -Method Get -TimeoutSec 30
    if ($metrics.StatusCode -eq 200 -and $metrics.Content -match "askeservice_rag_requests_total") {
        Write-Host "Métriques Prometheus opérationnelles (HTTP 200)."
    } else {
        Write-Warning "Endpoint /metrics accessible mais contenu inattendu."
    }
} catch {
    Write-Warning "Endpoint /metrics non accessible sur l'URL publique (normal si réservé au réseau interne)."
}

Write-Host "Smoke test réussi."
