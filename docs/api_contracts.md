# Phase 1 — REST API Contracts Specification

> **Base URL:** `/api/v1` (FastAPI backend in `src/routes/`, Pydantic v2 schemas in `src/schemas/`)
>
> **Content-Type:** `application/json`
>
> **Status:** Finalized (Phase 1 deliverable — feeds directly into `src/schemas/`, `src/services/`, `src/routes/`, and `rasa/actions/backend_client.py`).

---

## 1. Common Conventions

- **Identifier formats:**
  - Order code: `ORD-XXXX` (case-insensitive on input; normalized to uppercase by backend).
  - Return code: `RET-XXXX` (case-insensitive on input; normalized to uppercase by backend).
- **Monetary values:** Returned as JSON numbers or fixed 2-decimal strings — standardized here as **number** (`float`/`Decimal` serialized to 2 decimals, e.g., `120.0`) with currency implicit (`USD`) in prototype responses.
- **Timestamps:** ISO-8601 UTC strings (e.g., `"2026-12-20T19:15:00Z"`).
- **Error envelope:** All non-2xx application errors handled by `src/core/exceptions.py` return:

```json
{
  "error": {
    "code": "ORDER_NOT_FOUND",
    "message": "Order ORD-9999 was not found.",
    "details": null
  }
}
```

### Standard Error Code Mapping

| Domain Exception | HTTP Status | `error.code` |
| --- | --- | --- |
| Request validation error (Pydantic) | `422 Unprocessable Entity` | `VALIDATION_ERROR` |
| `ShoeNotFoundError` | `404 Not Found` | `SHOE_NOT_FOUND` |
| `OrderNotFoundError` | `404 Not Found` | `ORDER_NOT_FOUND` |
| `ReturnNotFoundError` | `404 Not Found` | `RETURN_NOT_FOUND` |
| `OutOfStockError` | `409 Conflict` | `OUT_OF_STOCK` |
| `OrderNotEligibleForReturnError` | `409 Conflict` | `ORDER_NOT_ELIGIBLE` |
| `DuplicateReturnRequestError` | `409 Conflict` | `DUPLICATE_RETURN` |
| `ChatServiceUnavailableError` | `503 Service Unavailable` | `RASA_UNAVAILABLE` |
| Unexpected internal error | `500 Internal Server Error` | `INTERNAL_ERROR` |

---

## 2. Health Endpoint (`src/routes/health.py`)

### `GET /api/v1/health`

Checks API liveness and database connectivity (Rasa reachability reported as informational or degraded status).

**Response — `200 OK`**
```json
{
  "status": "ok",
  "database": "connected",
  "rasa": "connected",
  "version": "0.1.0"
}
```

**Response — `503 Service Unavailable`** *(when PostgreSQL is unreachable)*
```json
{
  "status": "degraded",
  "database": "disconnected",
  "rasa": "unknown",
  "version": "0.1.0"
}
```

---

## 3. Orders Endpoints (`src/routes/orders.py`)

### 3.1 `GET /api/v1/orders/shoes`

Lists available shoe catalog SKUs with optional filtering. Used by `validate_order_form` to verify model names, sizes, prices, and stock.

**Query Parameters (all optional):**
| Param | Type | Description |
| --- | --- | --- |
| `name` | `string` | Case-insensitive partial or exact match on shoe model name |
| `size` | `number` | Exact shoe size filter (e.g., `42` or `42.5`) |
| `in_stock` | `boolean` | When `true`, returns only SKUs with `stock_quantity > 0` |

**Response — `200 OK`**
```json
{
  "items": [
    {
      "id": 1,
      "name": "Air Runner Pro",
      "size": 42.0,
      "price": 120.0,
      "stock_quantity": 5
    },
    {
      "id": 2,
      "name": "Air Runner Pro",
      "size": 43.0,
      "price": 120.0,
      "stock_quantity": 0
    }
  ],
  "total": 2
}
```

---

### 3.2 `POST /api/v1/orders`

Places a new shoe order, atomically decrements `shoes.stock_quantity`, and returns the generated `order_code` (`ORD-XXXX`).

**Request Body** (`OrderCreateRequest`)
```json
{
  "shoe_model": "Air Runner Pro",
  "size": 42.0,
  "customer_name": "Alice Smith"
}
```

| Field | Type | Validation |
| --- | --- | --- |
| `shoe_model` | `string` | Required, trimmed, length 1–120 (case-insensitive match) |
| `size` | `number` | Required, `> 0` and `<= 50` |
| `customer_name` | `string` | Required, trimmed, length 2–80 |

**Response — `201 Created`** (`OrderResponse`)
```json
{
  "order_code": "ORD-1004",
  "customer_name": "Alice Smith",
  "shoe_id": 1,
  "shoe_model": "Air Runner Pro",
  "size": 42.0,
  "status": "confirmed",
  "total_price": 120.0,
  "eligible_for_return": true,
  "ineligibility_reason": null,
  "created_at": "2026-12-20T19:15:00Z"
}
```

**Error Responses:**
- `404 Not Found` (`SHOE_NOT_FOUND`): No SKU matches `(shoe_model, size)`.
- `409 Conflict` (`OUT_OF_STOCK`): SKU exists but `stock_quantity == 0`.
- `422 Unprocessable Entity` (`VALIDATION_ERROR`): Invalid request fields.

---

### 3.3 `GET /api/v1/orders/{order_code}`

Fetches an order by public code (`ORD-XXXX`), including computed return eligibility so `validate_return_form` has a single authoritative check.

**Path Parameter:**
| Param | Type | Validation |
| --- | --- | --- |
| `order_code` | `string` | Uppercased and trimmed; matches `^ORD-\d{4,}$` |

**Response — `200 OK`** (`OrderResponse`)
```json
{
  "order_code": "ORD-1001",
  "customer_name": "Bob Jones",
  "shoe_id": 1,
  "shoe_model": "Air Runner Pro",
  "size": 42.0,
  "status": "delivered",
  "total_price": 120.0,
  "eligible_for_return": true,
  "ineligibility_reason": null,
  "created_at": "2026-12-10T12:00:00Z"
}
```

When ineligible (e.g., already returned or has a pending return):
```json
{
  "order_code": "ORD-1003",
  "customer_name": "Cara Lee",
  "shoe_id": 2,
  "shoe_model": "Classic Street",
  "size": 40.0,
  "status": "returned",
  "total_price": 95.0,
  "eligible_for_return": false,
  "ineligibility_reason": "Order status is 'returned'.",
  "created_at": "2026-12-01T09:30:00Z"
}
```

**Error Responses:**
- `404 Not Found` (`ORDER_NOT_FOUND`): No order exists with `order_code`.
- `422 Unprocessable Entity` (`VALIDATION_ERROR`): `order_code` fails `^ORD-\d{4,}$` format check.

---

## 4. Returns Endpoints (`src/routes/returns.py`)

### 4.1 `POST /api/v1/returns`

Creates a return request for an eligible order and returns the generated `return_code` (`RET-XXXX`).

**Request Body** (`ReturnCreateRequest`)
```json
{
  "order_code": "ORD-1001",
  "reason": "The size is too small"
}
```

| Field | Type | Validation |
| --- | --- | --- |
| `order_code` | `string` | Required, trimmed & uppercased, matches `^ORD-\d{4,}$` |
| `reason` | `string` | Required, trimmed, length 3–300 |

**Response — `201 Created`** (`ReturnResponse`)
```json
{
  "return_code": "RET-2001",
  "order_code": "ORD-1001",
  "reason": "The size is too small",
  "status": "pending",
  "created_at": "2026-12-20T19:20:00Z"
}
```

**Error Responses:**
- `404 Not Found` (`ORDER_NOT_FOUND`): Target order does not exist.
- `409 Conflict` (`ORDER_NOT_ELIGIBLE`): Order status is `returned` or `cancelled`.
- `409 Conflict` (`DUPLICATE_RETURN`): Order already has an active/completed return request (`pending`, `approved`, or `completed`).
- `422 Unprocessable Entity` (`VALIDATION_ERROR`): Invalid `order_code` format or `reason` length.

---

### 4.2 `GET /api/v1/returns/{return_code}`

Fetches a return request by public code (`RET-XXXX`).

**Path Parameter:**
| Param | Type | Validation |
| --- | --- | --- |
| `return_code` | `string` | Uppercased and trimmed; matches `^RET-\d{4,}$` |

**Response — `200 OK`** (`ReturnResponse`)
```json
{
  "return_code": "RET-2001",
  "order_code": "ORD-1001",
  "reason": "The size is too small",
  "status": "pending",
  "created_at": "2026-12-20T19:20:00Z"
}
```

**Error Responses:**
- `404 Not Found` (`RETURN_NOT_FOUND`): No return request exists with `return_code`.
- `422 Unprocessable Entity` (`VALIDATION_ERROR`): `return_code` fails `^RET-\d{4,}$` format check.

---

## 5. Chat Endpoint (`src/routes/chat.py`)

### `POST /api/v1/chat`

Thin proxy used by the Gradio UI (`src/ui/gradio_app.py`). Forwards the user message to Rasa's REST webhook (`POST {RASA_URL}/webhooks/rest/webhook`) and returns normalized bot messages.

**Request Body** (`ChatRequest`)
```json
{
  "sender_id": "user-session-123",
  "message": "I want to order Air Runner Pro in size 42"
}
```

| Field | Type | Validation |
| --- | --- | --- |
| `sender_id` | `string` | Required, trimmed, length 1–100 (maps to Rasa conversation tracker ID) |
| `message` | `string` | Required, trimmed, length 1–1000 |

**Response — `200 OK`** (`ChatResponse`)
```json
{
  "sender_id": "user-session-123",
  "messages": [
    {
      "text": "May I have your full name for the order?",
      "buttons": []
    }
  ]
}
```

> **Note:** `buttons` defaults to an empty list `[]` so Gradio or future frontends can render quick-reply buttons seamlessly if added later.

**Error Responses:**
- `422 Unprocessable Entity` (`VALIDATION_ERROR`): Empty `sender_id` or `message`.
- `503 Service Unavailable` (`RASA_UNAVAILABLE`): Rasa server is unreachable or timed out.

---

## 6. Traceability Matrix (Flows → Backend Endpoints)

| Caller | Action / Component | Endpoint Called |
| --- | --- | --- |
| Rasa Action Server | `validate_order_form` | `GET /api/v1/orders/shoes?name=...` |
| Rasa Action Server | `action_create_order` | `POST /api/v1/orders` |
| Rasa Action Server | `validate_return_form` | `GET /api/v1/orders/{order_code}` |
| Rasa Action Server | `action_create_return` | `POST /api/v1/returns` |
| Gradio UI | `src/ui/gradio_app.py` | `POST /api/v1/chat` |
| Docker / CI / Ops | Health checks | `GET /api/v1/health` |
| Lookup / QA | Order & Return inspection | `GET /api/v1/orders/{order_code}`, `GET /api/v1/returns/{return_code}` |
