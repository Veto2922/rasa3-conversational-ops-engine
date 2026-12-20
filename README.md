# Rasa 3 Conversational Ops Engine

A modular, containerized **English E-Commerce Shoes Order & Return Assistant** built with **Rasa Open Source 3.6**, **Rasa SDK**, **FastAPI**, **async SQLAlchemy**, **PostgreSQL (`pgvector`)**, **Alembic**, **Gradio**, and **Docker Compose**.

The assistant handles two end-to-end transactional workflows — **placing shoe orders** and **submitting return requests** — with FastAPI + PostgreSQL acting as the single source of truth for inventory, eligibility, and order/return codes (`ORD-XXXX`, `RET-XXXX`).

---

## Key Features

- **Two deterministic conversational workflows** with explicit confirmation gates (`affirm` / `deny`) before any write:
  - **Place a Shoe Order (`order_form`):** collects shoe model, size, and customer name; validates SKU existence & stock; atomically decrements inventory; returns `ORD-XXXX`.
  - **Request a Return (`return_form`):** collects order code and reason; verifies format, existence, status eligibility, and absence of duplicate active returns; returns `RET-XXXX`.
- **Clean Architecture:** strict separation across FastAPI routers (`src/routes/`), DI services (`src/services/`), async repositories (`src/database/repositories/`), ORM models (`src/database/models/`), Pydantic schemas (`src/schemas/`), and a decoupled Rasa SDK action server (`rasa/actions/`) communicating exclusively over HTTP.
- **Database Integrity:** PostgreSQL check constraints, `ON DELETE RESTRICT` foreign keys, functional case-insensitive index (`LOWER(name)`), partial unique index preventing duplicate active returns, and race-free sequence-backed code generation (`order_code_seq`, `return_code_seq`).
- **Observability & Safety:** structured rotating Loguru logs (`logs/`), standardized JSON error envelope, non-root `uv`-built Docker images, health-gated Compose startup, and GitHub Actions CI (`ruff`, `pytest`, `rasa data validate`).

---

## Architecture

```mermaid
flowchart LR
    U["User"] --> UI["Gradio UI (:7860)"]
    UI -- "POST /api/v1/chat" --> API["FastAPI Backend (:8000)"]
    API -- "REST Webhook" --> RASA["Rasa Server (:5005)"]
    RASA -- "Custom Actions" --> ACT["Rasa Action Server (:5055)"]
    ACT -- "GET/POST /api/v1/orders & /returns" --> API
    API -- "Async SQLAlchemy (asyncpg)" --> DB[("PostgreSQL 16 + pgvector")]
    RASA -- "SQLTrackerStore (psycopg2)" --> DB
```

---

## Tech Stack

| Layer | Technology |
| --- | --- |
| **Conversational AI** | Rasa Open Source `3.6.21`, Rasa SDK `3.6.2` (`DIETClassifier`, `RegexEntityExtractor`, `FallbackClassifier`, `RulePolicy`, `TEDPolicy`) |
| **Backend API** | FastAPI `0.125.0`, Uvicorn `0.39.0`, Pydantic `1.10.9`, HTTPX `0.28.1` |
| **Data & Migrations** | PostgreSQL `16` (`pgvector/pgvector:pg16`), SQLAlchemy `1.4.54` (async), `asyncpg`, `psycopg2-binary`, Alembic `1.16.5` |
| **UI** | Gradio `3.50.2` (`src/ui/gradio_app.py`) |
| **Tooling & Logging** | Python `3.9.21`, `uv`, Loguru `0.8.0`, `pytest`, `ruff` |
| **Infra & CI** | Docker, Docker Compose (5 services, health-gated), GitHub Actions |

---

## Repository Structure

```text
rasa3-conversational-ops-engine/
├── .github/workflows/ci.yml        # Ruff, pytest, and rasa data validate
├── docker/
│   ├── Dockerfile.backend          # FastAPI backend (uv, non-root)
│   ├── Dockerfile.actions          # Rasa SDK action server (uv, non-root)
│   ├── Dockerfile.rasa             # Rasa 3.6.21 + psycopg2-binary (uv)
│   └── Dockerfile.ui               # Gradio chat UI (uv, non-root)
├── docker-compose.yml              # postgres, backend, actions, rasa, ui
├── docs/
│   ├── conversational_flows.md     # Intents, slots, forms, confirmation gates
│   ├── database_schema.md          # 3-table schema, constraints & invariants
│   ├── api_contracts.md            # REST endpoints & error envelopes
│   ├── evaluation_report.md        # Rasa NLU & Core evaluation summary
│   └── results/                    # Generated JSON reports & confusion matrices
├── rasa/
│   ├── config.yml                  # English NLU pipeline & policies
│   ├── credentials.yml             # REST webhook channel
│   ├── domain.yml                  # Intents, entities, slots, forms, responses
│   ├── endpoints.yml               # Action endpoint + PostgreSQL SQLTrackerStore
│   ├── data/                       # nlu.yml, rules.yml, stories.yml
│   ├── actions/                    # backend_client.py, order_actions.py, return_actions.py
│   ├── models/                     # Trained Rasa model (.tar.gz)
│   └── tests/test_stories.yml      # End-to-end Rasa conversation tests
├── src/
│   ├── main.py                     # FastAPI app factory & lifespan
│   ├── core/                       # config.py, logging.py, exceptions.py
│   ├── database/                   # base.py, session.py, models/, repositories/, alembic/, seed.py
│   ├── schemas/                    # order.py, return_request.py, chat.py
│   ├── services/                   # order_service.py, return_service.py, chat_service.py
│   ├── routes/                     # health.py, orders.py, returns.py, chat.py
│   └── ui/gradio_app.py            # Gradio chat interface
└── tests/                          # pytest unit & endpoint tests
```

---

## Quick Start (Docker Compose)

1. **Create `.env` from the template** and set your credentials/ports:
   ```cmd
   copy .env.example .env
   ```
   *(On macOS/Linux: `cp .env.example .env`.)*

2. **Build and start all 5 services:**
   ```cmd
   docker compose up --build -d
   ```
   Startup order is health-gated: `postgres` → `backend` (auto-runs Alembic migrations + idempotent seeding) → `actions` → `rasa` (waits until the model is loaded) → `ui`.

3. **Check service health:**
   ```cmd
   docker compose ps
   curl http://localhost:8000/api/v1/health
   ```

### Service Endpoints

| Service | Default URL | Notes |
| --- | --- | --- |
| **Gradio Chat UI** | `http://localhost:7860` | Interactive chat with example prompts & session reset |
| **FastAPI Backend** | `http://localhost:8000/docs` | OpenAPI / Swagger UI (`/api/v1/...`) |
| **Rasa Server** | `http://localhost:5005` | REST webhook & `/status` |
| **Rasa Action Server** | `http://localhost:5055` | Custom actions webhook & `/health` |
| **PostgreSQL** | `localhost:${POSTGRES_PORT}` | Domain tables + Rasa `events` tracker table |

---

## Local Development Setup

```cmd
# 1. Install dependencies with uv
uv sync

# 2. Configure environment
copy .env.example .env

# 3. Apply Alembic migrations & seed sample data
uv run alembic -c src/database/alembic.ini upgrade head
uv run python -m src.database.seed

# 4. Run each service in separate terminals
uv run uvicorn src.main:app --reload
cd rasa && uv run rasa run actions --port 5055
cd rasa && uv run rasa run --enable-api --endpoints endpoints.yml --credentials credentials.yml --model models
uv run python -m src.ui.gradio_app
```

### Training, Validation & Testing

```cmd
# Unit & endpoint tests
uv run pytest -v

# Validate Rasa config, domain, NLU, rules, and stories
uv run rasa data validate --domain rasa\domain.yml --data rasa\data --config rasa\config.yml

# Train & evaluate Rasa model (run from inside rasa/)
cd rasa
uv run rasa train --out models
uv run rasa test nlu --nlu data\nlu.yml --cross-validation --folds 5 --out ..\docs\results\nlu_cv
uv run rasa test core --stories tests\test_stories.yml --out ..\docs\results\core
```

---

## REST API Summary

Full request/response contracts and error envelopes are documented in [docs/api_contracts.md](docs/api_contracts.md).

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/health` | DB connectivity (`200` / `503`) and Rasa reachability |
| `GET` | `/api/v1/orders/shoes` | List/filter catalog SKUs (`name`, `size`, `in_stock`) |
| `POST` | `/api/v1/orders` | Create an order and atomically decrement stock |
| `GET` | `/api/v1/orders/{order_code}` | Fetch order details & computed return eligibility |
| `POST` | `/api/v1/returns` | Create a return request for an eligible order |
| `GET` | `/api/v1/returns/{return_code}` | Fetch return request details |
| `POST` | `/api/v1/chat` | Proxy user message to Rasa REST webhook |

---

## Seeded Demo Data

`src/database/seed.py` is idempotent and seeds **16 shoe SKUs** across 4 models (`Air Runner Pro`, `Classic Street`, `Trail Blazer X`, `Urban Glide`; sizes `40.0`–`43.0`, including out-of-stock SKUs) plus **3 demo orders**:

| Order Code | Customer | Shoe | Status | Return Eligible? |
| --- | --- | --- | --- | --- |
| `ORD-1001` | Bob Jones | Air Runner Pro (`42.0`) | `delivered` | Yes |
| `ORD-1002` | David Park | Trail Blazer X (`41.0`) | `confirmed` | Yes |
| `ORD-1003` | Cara Lee | Classic Street (`40.0`) | `returned` | No |

---

## Sample Dialogues

### Place a Shoe Order
> **User:** I want to order shoes  
> **Bot:** Which shoe model would you like to order?  
> **User:** Air Runner Pro  
> **Bot:** What shoe size would you like?  
> **User:** 42  
> **Bot:** May I have your full name for the order?  
> **User:** Alice Smith  
> **Bot:** Please confirm your order: Air Runner Pro, size 42, for Alice Smith - Total: $120.0. Shall I place this order?  
> **User:** Yes  
> **Bot:** Your order has been placed! Order code: ORD-1004.

### Request a Return
> **User:** I need to return order ORD-1001  
> **Bot:** What is the reason for returning order ORD-1001?  
> **User:** The size is too small  
> **Bot:** Please confirm your return request for ORD-1001 (reason: The size is too small). Shall I submit it?  
> **User:** Yes, go ahead  
> **Bot:** Your return request has been submitted! Return code: RET-2001.

---

## Evaluation Results

Full metrics, confusion matrices, and root-cause analysis are available in [docs/evaluation_report.md](docs/evaluation_report.md).

| Evaluation Suite | Metric | Result | Notes |
| --- | --- | --- | --- |
| **NLU Intents** (111 examples, 7 intents) | Accuracy / Weighted F1 | **100.0% / 1.00** | Evaluated in-sample; run 5-fold CV for generalization |
| **DIETClassifier Entities** (121 spans, 5 entities) | Accuracy / Micro F1 | **100.0% / 1.00** | Evaluated in-sample |
| **RegexEntityExtractor** (65 pattern/lookup spans) | F1 (`shoe_model`, `shoe_size`, `order_code`) | **1.00** | `customer_name` / `return_reason` handled by DIET |
| **Core Actions** (42 predicted actions) | Action Accuracy / Weighted F1 | **95.24% / 0.96** | 40 / 42 predicted correctly |
| **Core Conversations** (`test_stories.yml`) | Pass Rate | **60.0% (3 / 5)** | Both failures are the trailing `pending_confirmation: none` → `action_listen` rule transition |

---

## Documentation

- [Conversational Flows Specification](docs/conversational_flows.md)
- [Database Schema Specification](docs/database_schema.md)
- [REST API Contracts](docs/api_contracts.md)
- [Rasa Evaluation Report](docs/evaluation_report.md)
- [Project Roadmap & TODO](docs/TODO.md)
