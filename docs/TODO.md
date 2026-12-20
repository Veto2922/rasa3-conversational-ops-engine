# Project Roadmap & To-Do List — E-Commerce Shoes Order & Return Assistant

> **Goal:** Build a clean, modular, production-structured **English E-Commerce Shoes Prototype** in Rasa Open Source 3.1 focused strictly on two core workflows — **placing shoe orders** and **submitting return requests** — backed by FastAPI, PostgreSQL + SQLAlchemy + Alembic, Pydantic, Gradio, tests/CI, and Docker Compose.

---

## Target Repository Structure

```text
rasa3-conversational-ops-engine/
├── .env                          # Local credentials (gitignored)
├── .env.example                  # Committed environment variable template
├── .gitignore
├── .github/
│   └── workflows/
│       └── ci.yml                # Lint, pytest, and Rasa data validation
├── docker/
│   ├── Dockerfile.backend        # FastAPI backend
│   ├── Dockerfile.rasa           # Rasa Open Source server
│   ├── Dockerfile.actions        # Rasa SDK action server
│   └── Dockerfile.ui             # Gradio chat UI
├── docker-compose.yml            # PostgreSQL, Backend, Rasa, Actions, Gradio
├── docs/
│   ├── todo.md                   # This checklist
│   └── evaluation_report.md      # Rasa NLU/Core evaluation summary
├── rasa/
│   ├── config.yml                # English NLU pipeline & policies
│   ├── credentials.yml           # REST channel config
│   ├── domain.yml                # Intents, entities, slots, forms, responses, actions
│   ├── endpoints.yml             # Action server URL + PostgreSQL SQLTrackerStore
│   ├── data/
│   │   ├── nlu.yml               # Order & Return training examples + regexes
│   │   ├── rules.yml             # Form activation/submission & fallback rules
│   │   └── stories.yml           # Order & Return conversation paths
│   ├── actions/
│   │   ├── __init__.py
│   │   ├── actions.py            # Imports & exposes modular custom actions
│   │   ├── backend_client.py     # HTTP client talking to FastAPI
│   │   ├── order_actions.py      # Order form validator + create order action
│   │   └── return_actions.py     # Return form validator + create return action
│   └── tests/
│       └── test_stories.yml      # End-to-end Rasa conversation tests
├── src/
│   ├── __init__.py
│   ├── main.py                   # FastAPI app factory & router imports
│   ├── core/
│   │   ├── config.py             # Pydantic BaseSettings reading .env
│   │   ├── logging.py            # Structured logging
│   │   └── exceptions.py         # Custom domain exceptions & handlers
│   ├── database/
│   │   ├── __init__.py
│   │   ├── base.py               # SQLAlchemy DeclarativeBase
│   │   ├── session.py            # Engine, SessionLocal, DB dependency
│   │   ├── models/               # Shoe, Order, ReturnRequest ORM models
│   │   ├── repositories/         # Data access repositories
│   │   ├── alembic/              # Alembic migration scripts
│   │   ├── alembic.ini           # Alembic config
│   │   └── seed.py               # Seed sample shoes & demo orders
│   ├── schemas/                  # Pydantic v2 schemas (Order, Return, Chat)
│   ├── services/                 # Business logic (OrderService, ReturnService, ChatService)
│   ├── routes/                   # Split FastAPI routers imported in src/main.py
│   │   ├── __init__.py
│   │   ├── health.py
│   │   ├── orders.py
│   │   ├── returns.py
│   │   └── chat.py
│   └── ui/
│       └── gradio_app.py         # Thin Gradio chat interface
├── tests/                        # pytest unit & API tests
├── requirements.txt
└── README.md
```

---

## Phase 1: Domain & Schema Design
- [x] Finalize the 2 core conversational flows:
  - [x] **Place a Shoe Order (`order_form`):** shoe model, size, customer name → validates shoe & stock → creates order (`ORD-XXXX`).
  - [x] **Request a Return (`return_form`):** order code (`ORD-XXXX`), return reason → validates order exists & is eligible → creates return request (`RET-XXXX`).
  - [x] Basic conversation hygiene: `greet`, `goodbye`, `affirm`, `deny`, and simple NLU fallback.
- [x] Finalize the 3-table relational schema: `shoes`, `orders`, `return_requests`.
- [x] Finalize REST API contracts (`/api/v1/health`, `/api/v1/orders`, `/api/v1/returns`, `/api/v1/chat`).

---

## Phase 2: Modular Project Restructure & Configuration
- [x] Remove legacy Arabic restaurant files (`database/database.py`, `restaurant.db`, `rasa.db`, old restaurant Rasa files).
- [x] Create the modular directory layout (`src/`, `src/database/`, `src/routes/`, `src/services/`, `src/schemas/`, `src/core/`, `src/ui/`, `rasa/`, `tests/`, `docker/`, `docs/`).
- [x] Add `.env.example` and local `.env` for all credentials/URLs, and update `.gitignore`.
- [x] Implement `src/core/config.py` (Pydantic Settings), `src/core/logging.py`, and `src/core/exceptions.py`.
- [x] manage project logs by using loguru  and save the logs in logs folder
- [x] add  the other dependency requirements using uv add.

---

## Phase 3: PostgreSQL + SQLAlchemy + Alembic + Seed Data (`src/database/`)
- [x] Implement `base.py` and `session.py` in `src/database/`.
- [x] Create 3 SQLAlchemy ORM models in `src/database/models/`:
  - [x] `Shoe` (id, name, size, price, stock_quantity)
  - [x] `Order` (id, order_code, customer_name, shoe_id, status, total_price, created_at)
  - [x] `ReturnRequest` (id, return_code, order_id, reason, status, created_at)
- [x] Implement repositories (`ShoeRepository`, `OrderRepository`, `ReturnRepository`) in `src/database/repositories/`.
- [x] Set up Alembic in `src/database/alembic/` + `src/database/alembic.ini` and generate the initial migration.
- [x] Write an idempotent `src/database/seed.py` with sample shoes and 2–3 pre-existing orders for testing returns immediately.
- [x] Point `rasa/endpoints.yml` `SQLTrackerStore` to PostgreSQL via environment variables.

---

## Phase 4: FastAPI Backend (`src/routes/`, `src/services/`, `src/schemas/`, `src/main.py`)
- [x] Define Pydantic v2 request/response schemas in `src/schemas/` (`order.py`, `return_request.py`, `chat.py`).
- [x] Implement `OrderService`, `ReturnService`, and `ChatService` in `src/services/` using dependency injection.
- [x] Implement split routers in `src/routes/`:
  - [x] `health.py` (`GET /api/v1/health`)
  - [x] `orders.py` (`GET /api/v1/orders/shoes`, `POST /api/v1/orders`, `GET /api/v1/orders/{order_code}`)
  - [x] `returns.py` (`POST /api/v1/returns`, `GET /api/v1/returns/{return_code}`)
  - [x] `chat.py` (`POST /api/v1/chat`)
- [x] Wire all routes and exception handlers in `src/main.py`.
- [x] Add `pytest` unit & endpoint tests in `tests/`.

---

## Phase 5: Rasa 3.1 Shoes Bot (`rasa/`)
- [x] Configure `rasa/config.yml` for **English (`language: en`)** with DIETClassifier, RegexFeaturizer, FallbackClassifier, RulePolicy, and TEDPolicy.
- [x] Build `rasa/domain.yml` with intents, entities, slots, `order_form`, `return_form`, and concise English responses.
- [x] Build `rasa/data/nlu.yml`, `rasa/data/rules.yml`, and `rasa/data/stories.yml` focused strictly on placing orders and requesting returns.
- [x] Implement modular custom actions in `rasa/actions/`:
  - [x] `backend_client.py` (calls FastAPI `/api/v1/orders` and `/api/v1/returns`)
  - [x] `order_actions.py` (`ValidateOrderForm`, `ActionCreateOrder`)
  - [x] `return_actions.py` (`ValidateReturnForm`, `ActionCreateReturn`)
  - [x] `actions.py` importing and exposing all actions cleanly.
- [x] Add `pytest` unit tests for the custom actions and form validators (with mocked `backend_client`).

---

## Phase 6: Model Training, Evaluation & Testing
- [x] Validate Rasa data (`rasa data validate`).
- [x] Add end-to-end test stories in `rasa/tests/test_stories.yml` (order happy path, return happy path, invalid order ID, fallback).
- [x] Train model (`rasa train`) and run `rasa test nlu` + `rasa test core`.
- [x] Save a concise evaluation summary in `docs/evaluation_report.md`.

---

## Phase 7: Simple Gradio UI (`src/ui/gradio_app.py`)
- [ ] Build a minimal Gradio chat UI connected to FastAPI `POST /api/v1/chat`, with example order/return prompts and a session reset button.

---

## Phase 8: Dockerization, Docker Compose, CI/CD & README
- [x] Create Dockerfiles under `docker/` (`Dockerfile.backend`, `Dockerfile.rasa`, `Dockerfile.actions`, `Dockerfile.ui`).
- [x] Create `docker-compose.yml` linking `postgres`, `backend`, `actions`, `rasa`, and `ui` via `.env`.
- [x] Add `.github/workflows/ci.yml` (`ruff`, `pytest`, `rasa data validate`).
- [x] Write a clean, CV-ready `README.md` with architecture diagram, setup steps, sample dialogues, and evaluation results.
