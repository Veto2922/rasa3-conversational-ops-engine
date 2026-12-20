# Phase 1 — Relational Database Schema Specification

> **Database:** PostgreSQL 15+ (managed via SQLAlchemy 2.x + Alembic migrations in `src/database/`)
>
> **Scope:** 3 normalized core tables — `shoes`, `orders`, and `return_requests` — supporting the two workflows defined in [conversational_flows.md](conversational_flows.md).
>
> **Status:** Finalized (Phase 1 deliverable — feeds directly into `src/database/models/`, `src/database/repositories/`, `src/database/alembic/`, and `src/database/seed.py`).

---

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    SHOES ||--o{ ORDERS : "ordered in"
    ORDERS ||--o{ RETURN_REQUESTS : "may have"

    SHOES {
        int id PK
        varchar(120) name "NOT NULL"
        numeric(4_1) size "NOT NULL"
        numeric(10_2) price "NOT NULL, > 0"
        int stock_quantity "NOT NULL, >= 0"
    }

    ORDERS {
        int id PK
        varchar(16) order_code UK "NOT NULL, ORD-XXXX"
        varchar(80) customer_name "NOT NULL"
        int shoe_id FK "NOT NULL -> shoes.id"
        varchar(20) status "NOT NULL, default 'confirmed'"
        numeric(10_2) total_price "NOT NULL, > 0"
        timestamptz created_at "NOT NULL, default now()"
    }

    RETURN_REQUESTS {
        int id PK
        varchar(16) return_code UK "NOT NULL, RET-XXXX"
        int order_id FK "NOT NULL -> orders.id"
        varchar(300) reason "NOT NULL"
        varchar(20) status "NOT NULL, default 'pending'"
        timestamptz created_at "NOT NULL, default now()"
    }
```

> **Note:** Rasa's `SQLTrackerStore` uses its own auto-managed `events` table in PostgreSQL (configured via `rasa/endpoints.yml`), kept separate from the 3 domain tables above.

---

## 2. Table Definitions

### 2.1 `shoes`

Stores one row per `(name, size)` SKU variant in the catalog.

| Column | PostgreSQL Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `INTEGER` | `PRIMARY KEY`, identity/autoincrement | Surrogate key |
| `name` | `VARCHAR(120)` | `NOT NULL` | Display model name (e.g., `Air Runner Pro`) |
| `size` | `NUMERIC(4, 1)` | `NOT NULL`, `CHECK (size > 0)` | Supports whole & half sizes (e.g., `42`, `42.5`) |
| `price` | `NUMERIC(10, 2)` | `NOT NULL`, `CHECK (price > 0)` | Unit price (never float to avoid rounding drift) |
| `stock_quantity` | `INTEGER` | `NOT NULL`, `DEFAULT 0`, `CHECK (stock_quantity >= 0)` | Current available inventory |

**Constraints & Indexes:**
- `uq_shoes_name_size`: `UNIQUE (name, size)` — prevents duplicate SKU rows.
- `ix_shoes_name_lower`: functional index on `LOWER(name)` — supports fast case-insensitive lookup from `validate_order_form`.

---

### 2.2 `orders`

Stores placed customer shoe orders. Each prototype order covers a single shoe SKU (quantity = 1).

| Column | PostgreSQL Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `INTEGER` | `PRIMARY KEY`, identity/autoincrement | Surrogate key |
| `order_code` | `VARCHAR(16)` | `NOT NULL`, `UNIQUE`, `CHECK (order_code ~ '^ORD-[0-9]{4,}$')` | Public identifier (e.g., `ORD-1001`) |
| `customer_name` | `VARCHAR(80)` | `NOT NULL`, `CHECK (char_length(trim(customer_name)) >= 2)` | Customer full or first name |
| `shoe_id` | `INTEGER` | `NOT NULL`, `REFERENCES shoes(id) ON DELETE RESTRICT` | Ordered SKU variant |
| `status` | `VARCHAR(20)` | `NOT NULL`, `DEFAULT 'confirmed'`, `CHECK (status IN ('confirmed', 'delivered', 'returned', 'cancelled'))` | Lifecycle status |
| `total_price` | `NUMERIC(10, 2)` | `NOT NULL`, `CHECK (total_price > 0)` | Snapshot of `shoes.price` at order time |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT NOW()` | UTC creation timestamp |

**Constraints & Indexes:**
- `uq_orders_order_code`: unique index on `order_code` (supports fast `GET /api/v1/orders/{order_code}`).
- `ix_orders_shoe_id`: index on `shoe_id`.

**Return eligibility rules (derived from `orders.status` + `return_requests`):**
- Eligible statuses: `confirmed`, `delivered`.
- Ineligible statuses: `returned`, `cancelled`.
- Also ineligible if any row exists in `return_requests` for this `order_id` with status in `('pending', 'approved', 'completed')`.

---

### 2.3 `return_requests`

Stores customer return requests linked to an existing order.

| Column | PostgreSQL Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `INTEGER` | `PRIMARY KEY`, identity/autoincrement | Surrogate key |
| `return_code` | `VARCHAR(16)` | `NOT NULL`, `UNIQUE`, `CHECK (return_code ~ '^RET-[0-9]{4,}$')` | Public identifier (e.g., `RET-2001`) |
| `order_id` | `INTEGER` | `NOT NULL`, `REFERENCES orders(id) ON DELETE RESTRICT` | Target order |
| `reason` | `VARCHAR(300)` | `NOT NULL`, `CHECK (char_length(trim(reason)) >= 3)` | User-provided return reason |
| `status` | `VARCHAR(20)` | `NOT NULL`, `DEFAULT 'pending'`, `CHECK (status IN ('pending', 'approved', 'rejected', 'completed'))` | Lifecycle status |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT NOW()` | UTC creation timestamp |

**Constraints & Indexes:**
- `uq_return_requests_return_code`: unique index on `return_code`.
- `ix_return_requests_order_id`: index on `order_id`.
- `uq_return_requests_active_order`: partial unique index on `(order_id) WHERE status IN ('pending', 'approved', 'completed')` — enforces at most one active/completed return per order at the database level while still allowing a re-submission if an earlier request was `rejected`.

---

## 3. Code Generation & Transaction Invariants

1. **Public code format:**
   - Orders: `ORD-XXXX` starting at `ORD-1001` (using PostgreSQL sequence `order_code_seq` or `id + 1000` inside the insert transaction; zero-padded to at least 4 digits).
   - Returns: `RET-XXXX` starting at `RET-2001` (using PostgreSQL sequence `return_code_seq` or `id + 2000`; zero-padded to at least 4 digits).
   - Regex checks allow `4+` digits (`{4,}`) so growth past `9999` never fails a constraint.
2. **Atomic order creation & stock decrement:**
   - Lock the target `shoes` row with `SELECT ... FOR UPDATE` (or perform a conditional `UPDATE shoes SET stock_quantity = stock_quantity - 1 WHERE id = :shoe_id AND stock_quantity > 0`).
   - Copy `shoes.price` into `orders.total_price` so future catalog price edits never mutate historical orders.
   - Commit both stock decrement and order insert in one transaction; rollback on failure.
3. **Atomic return request creation:**
   - Lock the target `orders` row with `SELECT ... FOR UPDATE`.
   - Re-verify status is in `('confirmed', 'delivered')` and no row matches `uq_return_requests_active_order`.
   - Insert `return_requests` row and translate unique violation into HTTP `409 Conflict` if a concurrent request raced ahead.
4. **No silent deletes:** `ON DELETE RESTRICT` on foreign keys preserves order and return audit history.

---

## 4. Seed Data Plan (`src/database/seed.py`)

Idempotent seed records for immediate end-to-end testing (Phase 3):
- **Shoes:** 3–4 models across sizes `40`, `41`, `42`, `43` (including at least one SKU with `stock_quantity = 0` to test out-of-stock handling).
- **Demo orders:**
  - `ORD-1001` — status `delivered` (eligible for return happy path).
  - `ORD-1002` — status `confirmed` (eligible for return).
  - `ORD-1003` — status `returned` (ineligible for return — tests rejection path).
- **Demo return:**
  - None attached to `ORD-1001`/`ORD-1002` initially so testers can immediately create `RET-2001` against `ORD-1001`.

---

## 5. Module Mapping (Phase 3)

| Table | ORM Model | Repository |
| --- | --- | --- |
| `shoes` | `src/database/models/shoe.py` (`Shoe`) | `src/database/repositories/shoe_repository.py` (`ShoeRepository`) |
| `orders` | `src/database/models/order.py` (`Order`) | `src/database/repositories/order_repository.py` (`OrderRepository`) |
| `return_requests` | `src/database/models/return_request.py` (`ReturnRequest`) | `src/database/repositories/return_repository.py` (`ReturnRepository`) |
