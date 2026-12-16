# AskEService — Cloud-Native Hybrid RAG Assistant for ENSAH e-Service

[![CI](https://img.shields.io/badge/CI-GitHub%20Actions%20Passing-2ea44f?logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](requirements.txt)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)](backend/main.py)
[![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)](frontend/package.json)
[![Azure](https://img.shields.io/badge/Azure-Container%20Apps-0078D4?logo=microsoftazure&logoColor=white)](infrastructure/azure/deploy.ps1)

**AskEService** is an end-to-end **DataOps, Hybrid RAG, and Cloud-Native** conversational assistant built for the **ENSAH e-Service Portal** (*École Nationale des Sciences Appliquées d'Al-Hoceima*). It automates the collection, OCR/VLM parsing, indexing, and retrieval of university announcements, schedules, and administrative PDFs—delivering fast, multilingual, and hallucination-free answers with official source links.

---

## System Architecture

![AskEService System Architecture](docs/images/architecture.jpg)

The platform separates **incremental Data Engineering** (Apache Airflow, MinIO Medallion Lakehouse, PostgreSQL) from **low-latency Cloud Inference** (Next.js 16 + FastAPI + ChromaDB + Gemini 3.5 Flash) and **real-time LLMOps observability** (Prometheus + Grafana).

---

## Key Features & Production Showcase

### 1. Cloud-Deployed Web Interface (Azure Container Apps)
* **Multilingual UI & Understanding:** French / English / Arabic (RTL) interface, supporting queries in **French, Arabic, Darija, and Spanish**.
* **Proxy BFF (`/api/v1/*`):** Next.js proxies all API calls to FastAPI with strict CORS isolation.

![AskEService Welcome Screen on Azure](docs/images/ui-welcome.jpg)

### 2. Hybrid RAG, Temporal Awareness & Strict Grounding
* **Hybrid Retrieval (`backend/services/rag.py`):** Combines dense semantic search (`paraphrase-multilingual-MiniLM-L12-v2` across **269 deduplicated chunks**) with **BM25** lexical matching and a global fallback so short program codes (`GC3`, `TDIA2`, `CP1`) and sub-tracks (`GC3 HYD`) are never missed.
* **Temporal Awareness (`backend/services/prompt.py`):** Injects the current date dynamically to warn students when an announcement or retake session refers to a past date.
* **In-Memory Caching & LLM Tuning:** Singleton caching for `RAGService` and embeddings (`~0.1–12 ms` for social intent routing) plus `thinking_budget=0` and `max_output_tokens=2048` on `gemini-3.5-flash` to prevent response truncation.

| Temporal Awareness & Official Sources | Administrative Guidance (Azure Live) |
|---|---|
| ![Temporal Awareness GC3](docs/images/rag-temporal-awareness.jpg) | ![Administrative Guidance](docs/images/rag-admin-azure.jpg) |

| Instant Multilingual Social Routing (`0.1 ms`) | Zero-Hallucination Guardrail & Feedback Loop |
|---|---|
| ![Multilingual Social Routing](docs/images/multilingual-social.jpg) | ![Guardrail and Feedback](docs/images/guardrail-feedback.jpg) |

### 3. Incremental DataOps Pipeline (Apache Airflow & MinIO)
* **Checkpointed Scraping (`pipeline/scraping/scraper.py`):** Authenticated scraping with `checkpoint.json` and early-stop logic to ingest only new notices after the initial 20-page bootstrap.
* **Medallion Data Lake (`MinIO S3`):**
  * **Bronze (`askeservice-raw`):** Raw HTML pages, official PDFs, `metadata_corpus_20pages.json`, `checkpoint.json`.
  * **Silver (`askeservice-clean`):** LLM-structured JSON records (`structured_notices.json`) with deterministic heuristic fallback.
  * **Gold (`askeservice-chunks`):** Table-preserving Markdown chunks (~500 words, 80-word overlap) with SHA-256 `content_hash`.
* **Smart PDF Routing (`pipeline/transform/vlm_extractor.py`):** Fast local extraction via **PyMuPDF** for native text, and automatic fallback to **Gemini Vision (VLM)** for scanned PDFs (`< 40 chars/page`).
* **Relational Persistence (`PostgreSQL 16`):** `210` structured notices in `structured_notices` + `user_feedbacks` table.

### 4. LLMOps Monitoring & Observability (Prometheus + Grafana)
* **Prometheus (`/metrics`):** Request volume by intent (`qa` vs. `social`), split **p95 latency** (hybrid search vs. Gemini LLM), retrieved chunks distribution, source-found rate, and `👍/👎` feedback counters.
* **Traceability:** End-to-end `X-Request-ID` correlation across Next.js, FastAPI structured JSON logs (`JSONLogFormatter`), and PostgreSQL feedback logs.

![Grafana LLMOps Dashboard](docs/images/grafana-dashboard.jpg)

---

## Evaluation & Quality Assurance

| Metric / Check | Scope | Result |
|---|---|---|
| **Retrieval `Recall@5`** | `LEGACY_QUESTIONS` (`Q01–Q13`) | **100% (`13/13`)** |
| **Retrieval `Recall@5`** | `ENSAH_NOTICES_BENCHMARK` (`QN01–QN14`) | **100% (`14/14`)** |
| **Backend Automated Tests** | `pytest backend/tests/` | **27 / 27 passed** |
| **Pipeline Automated Tests** | `pytest pipeline/tests/` | **38 / 38 passed** |
| **CI Pipeline** | Ruff lint/format, `pnpm typecheck/build`, `docker buildx`, `pytest` | **All green** |
| **Cloud FinOps** | Azure Container Apps (*Spain Central*) | **$0.00 spent** (`$100/$100` student credits preserved) |

---

## Tech Stack

* **AI & RAG:** Google Gemini (`gemini-3.5-flash`), Sentence Transformers (`paraphrase-multilingual-MiniLM-L12-v2`), ChromaDB, `rank-bm25`, PyMuPDF (`fitz`).
* **DataOps & Storage:** Apache Airflow 2.10.4, MinIO (S3), PostgreSQL 16, BeautifulSoup4.
* **Backend & Frontend:** Python 3.11, FastAPI, Pydantic v2, Next.js 16 (App Router, React 19, Tailwind CSS 4, `pnpm`).
* **Cloud, CI/CD & Monitoring:** Docker, Docker Compose, GitHub Actions, Microsoft Azure Container Apps & ACR, Prometheus, Grafana.

---

## Quick Start (Local Stack with Docker Compose)

1. **Configure environment variables:**
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env` and set your `GEMINI_API_KEY` (and optional `ESERVICES_USERNAME` / `ESERVICES_PASSWORD` or `ESERVICES_SESSION_COOKIE` for scraping).

2. **Launch the full stack (including Airflow):**
   ```powershell
   docker compose -f infrastructure/docker-compose.yml --profile pipeline up -d
   ```
   *(Omit `--profile pipeline` to run without Airflow.)*

3. **Access local services:**
   * **Chatbot UI (Next.js):** http://localhost:3000
   * **API Docs (Swagger):** http://localhost:8000/docs
   * **Airflow UI:** http://localhost:8080 (`admin` / `admin`)
   * **MinIO Console:** http://localhost:9001 (`minioadmin` / `minioadmin`)
   * **Grafana Dashboard:** http://localhost:3001 (`admin` / `admin`)
   * **Prometheus:** http://localhost:9090

4. **Stop the stack (preserving data volumes):**
   ```powershell
   docker compose -f infrastructure/docker-compose.yml --profile pipeline down
   ```

---

## Development, Testing & Evaluation

```powershell
# Lint & format check
ruff check .
ruff format --check .

# Run all 65 automated tests (offline, deterministic)
pytest backend/tests/ pipeline/tests/ -q

# Evaluate Retrieval Recall@5 against ChromaDB
python -m pipeline.evaluation.retrieval_eval --top-k 5
```

---

## Repository Structure

```text
askeservice/
├── backend/             # FastAPI API, hybrid RAG engine, prompt rules, telemetry & tests
├── pipeline/            # Airflow DAG, checkpointed scraper, VLM/LLM transform, indexer & eval
├── frontend/            # Next.js 16 multilingual chat UI & BFF API proxy
├── infrastructure/      # Dockerfiles, docker-compose.yml, Azure scripts & Grafana provisioning
├── docs/                # Architecture, ADRs, CI/CD, deployment, evaluation, monitoring & images
├── .github/workflows/   # Automated CI (ci.yml) and Azure CD (cd.yml)
└── README.md
```

---

## Team

* **Khallou Yousra** & **Selmane Wissal** — *Data Engineering 3 (ID3)*, ENSA Al-Hoceima (2026/2027)
* **Supervisor:** **Pr. Hayat Routaib** — *Virtualization & Cloud Computing*

See [CONTRIBUTING.md](CONTRIBUTING.md) for Git workflow and commit conventions.
