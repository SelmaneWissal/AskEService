# Monitoring, Observabilité et Suivi MLOps — AskEService

Ce document détaille l'architecture d'observabilité, la collecte des métriques, les journaux structurés et les tableaux de bord mis en place pour **AskEService**.

---

## 1. Architecture d'Observabilité

Le système combine trois niveaux de surveillance :

1. **DevOps & Infrastructure (API)** : Métriques standards de disponibilité, débit (RPS), codes HTTP et latence p95/p99 exposées via l'endpoint `/metrics`.
2. **MLOps & RAG (Modèle & Données)** : Décomposition précise du temps d'exécution (Recherche hybride Dense/BM25 vs Génération Gemini), comptabilisation des chunks et des tokens, taux de citations trouvées.
3. **Satisfaction Utilisateur (Feedback Loop)** : Retours explicites (👍 / 👎) enregistrés depuis le frontend Next.js et corrélés par `X-Request-ID`.

```text
Frontend Next.js (Chat UI + 👍/👎)
       │ (Headers: X-Request-ID)
       ▼
Backend FastAPI (:8000)
  ├── Middleware Traçabilité (Request-ID & Logs JSON)
  ├── Endpoint /metrics (Prometheus Instrumentator)
  ├── Endpoints /api/v1/feedback (PostgreSQL / SQLite)
  └── Moteur RAG Hybride (ChromaDB + BM25 + Gemini)
       │
       ├───> Scrape 10s : Prometheus (:9090) ───> Grafana Dashboard (:3001) [Local]
       └───> Stdout JSON : Azure Log Analytics & Azure Monitor [Cloud]
```

---

## 2. Métriques Prometheus Exposées (`/metrics`)

| Métrique | Type | Labels | Description |
| :--- | :--- | :--- | :--- |
| `askeservice_rag_requests_total` | Counter | `intent` (`qa`, `social`), `status` (`success`, `error`) | Nombre total de requêtes traitées |
| `askeservice_rag_search_duration_seconds` | Histogram | - | Durée de la recherche documentaire hybride (ChromaDB + BM25) |
| `askeservice_rag_llm_duration_seconds` | Histogram | - | Durée de l'inférence par le LLM Gemini |
| `askeservice_rag_chunks_retrieved` | Histogram | - | Nombre d'extraits pertinents injectés dans le contexte |
| `askeservice_rag_source_found_total` | Counter | `found` (`true`, `false`) | Taux de réponses avec source officielle trouvée |
| `askeservice_user_feedback_total` | Counter | `rating` (`thumbs_up`, `thumbs_down`) | Retours utilisateurs enregistrés |
| `http_requests_total` | Counter | `handler`, `status`, `method` | Débit et codes de retour HTTP globaux |
| `http_request_duration_seconds` | Histogram | `handler` | Latence HTTP globale de bout en bout |

---

## 3. Démarrage de la Stack Locale (Prometheus + Grafana)

Pour démarrer l'application complète avec son environnement de monitoring :

```powershell
# 1. Démarrer les conteneurs (Backend, Frontend, MinIO, PostgreSQL, Prometheus, Grafana)
docker compose -f infrastructure/docker-compose.yml up -d

# 2. Vérifier l'état des conteneurs
docker compose -f infrastructure/docker-compose.yml ps
```

### Accès aux interfaces locales :

* **Frontend Next.js** : [http://localhost:3000](http://localhost:3000)
* **Backend FastAPI & Swagger** : [http://localhost:8000/docs](http://localhost:8000/docs)
* **Endpoint Métriques brutes** : [http://localhost:8000/metrics](http://localhost:8000/metrics)
* **Serveur Prometheus** : [http://localhost:9090](http://localhost:9090)
* **Tableau de bord Grafana** : [http://localhost:3001](http://localhost:3001)
  * **Identifiant** : `admin`
  * **Mot de passe** : `admin`
  * Le tableau de bord **« AskEService — Vue d'Ensemble RAG & Monitoring »** est chargé automatiquement.

---

## 4. Générer du Trafic de Test (Simulation)

Pour alimenter immédiatement le tableau de bord avec des métriques et des graphiques représentatifs :

```powershell
.venv\Scripts\python infrastructure/monitoring/seed_metrics.py
```

Ce script envoie un échantillon de questions métier, d'interactions sociales, de cas limites ("non trouvé") et de feedbacks utilisateurs.

---

## 5. Suivi en Production Cloud (Azure Container Apps)

Sur Azure Container Apps, le monitoring s'appuie sur le workspace managé **Azure Log Analytics** sans surcoût d'infrastructure fixe.

### Activation des logs structurés JSON

Dans les variables d'environnement du conteneur backend sur Azure :
```env
LOG_FORMAT=json
```

Chaque log est émis sur stdout sous forme d'objet JSON avec `request_id`, permettant de tracer une requête de bout en bout.

### Requêtes Kusto (KQL) prêtes à l'emploi dans Azure Log Analytics

#### 1. Suivi des questions et latences :
```kql
ContainerAppConsoleLogs_CL
| where ContainerAppName_s startswith "askeservice-backend"
| where Log_s contains "Question reçue"
| parse Log_s with * "request_id=" RequestId ")" *
| project TimeGenerated, RequestId, Log_s
| order by TimeGenerated desc
```

#### 2. Détection des erreurs et exceptions :
```kql
ContainerAppConsoleLogs_CL
| where ContainerAppName_s startswith "askeservice-backend"
| where Log_s contains "ERROR" or Log_s contains "Exception"
| project TimeGenerated, Log_s
| order by TimeGenerated desc
```

#### 3. Fréquence des feedbacks utilisateurs :
```kql
ContainerAppConsoleLogs_CL
| where ContainerAppName_s startswith "askeservice-backend"
| where Log_s contains "Feedback reçu"
| project TimeGenerated, Log_s
| order by TimeGenerated desc
```

---

## 6. Support de Soutenance & Rapport

Pour la présentation du projet, il est conseillé de présenter :
1. Une capture d'écran du **tableau de bord Grafana** montrant la décomposition de la latence (Recherche vs LLM).
2. L'explication de l'utilité du **`X-Request-ID`** pour auditer les requêtes signalées par un pouce bas (👎).
3. L'adéquation économique : un monitoring riche en local pour la R&D, couplé à Azure Log Analytics sans surcoût sur Azure for Students.
