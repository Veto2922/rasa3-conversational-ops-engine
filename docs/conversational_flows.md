# Phase 1 — Conversational Flows Specification

> **Scope:** English (`language: en`) E-Commerce Shoes Assistant using Rasa Open Source 3.x (`version: "3.1"` YAML spec), focused strictly on **two core workflows** (**Place a Shoe Order** and **Request a Return**) plus **basic conversation hygiene**.
>
> **Status:** Finalized (Phase 1 deliverable — feeds directly into `rasa/domain.yml`, `rasa/data/*.yml`, `rasa/actions/*.py`, and backend contracts).

---

## 1. Design Principles

1. **Two-flow focus:** Only support placing shoe orders and submitting return requests. Unrelated queries gracefully hit fallback.
2. **Backend as source of truth:** Catalog lookup, stock checks, order eligibility, and code generation (`ORD-XXXX`, `RET-XXXX`) live in the FastAPI backend—never hardcoded in Rasa actions.
3. **Explicit confirmation before writes:** Both forms confirm extracted details (`affirm` / `deny`) before executing `POST` mutations.
4. **Deterministic state management:** Forms use Rasa `RulePolicy` for activation/submission and reset workflow-specific slots after completion or cancellation so subsequent requests start clean.
5. **Concise, actionable prompts:** Every validation error tells the user what failed and how to fix it.

---

## 2. Intent & Entity Inventory

### 2.1 Intents

| Intent | Category | Purpose | Example Utterances |
| --- | --- | --- | --- |
| `order_shoe` | Core Flow 1 | Start placing a shoe order (with optional inline entities) | *"I want to buy shoes"*, *"Order Air Max 90 in size 42 for John"*, *"Place an order"* |
| `request_return` | Core Flow 2 | Start submitting a return request (with optional inline entities) | *"I want to return my order"*, *"Return ORD-1001 because it's too small"*, *"Request a refund"* |
| `inform` | Shared | Provide a slot value during an active form | *"Size 42"*, *"Classic Runner"*, *"ORD-1001"*, *"Wrong size"*, *"Alice Smith"* |
| `greet` | Hygiene | Open a conversation | *"Hi"*, *"Hello"*, *"Hey there"*, *"Good morning"* |
| `goodbye` | Hygiene | End a conversation | *"Bye"*, *"Goodbye"*, *"Thanks, see you"*, *"That's all"* |
| `affirm` | Hygiene | Confirm order/return summary or retry | *"Yes"*, *"Confirm"*, *"Sure"*, *"Go ahead"*, *"Correct"* |
| `deny` | Hygiene | Reject summary or cancel active form | *"No"*, *"Cancel"*, *"Never mind"*, *"Stop"*, *"Don't place it"* |
| `nlu_fallback` | Hygiene | Triggered by `FallbackClassifier` when intent confidence is low | Unrecognized or out-of-scope input |

### 2.2 Entities & Regex Patterns

| Entity | Format / Pattern | Used In | Notes |
| --- | --- | --- | --- |
| `shoe_model` | Free text / lookup table of catalog names | `order_form` | Case-insensitive match against `GET /api/v1/orders/shoes` |
| `shoe_size` | Numeric US/EU integer (e.g., `36`–`48` or `6`–`14`, normalized by backend/validator) | `order_form` | Regex: `\b(3[5-9]|4[0-9]|50|[6-9]|1[0-4])(\.5)?\b` |
| `customer_name` | Full or first name (2–80 chars, letters/spaces/hyphens) | `order_form` | Extracted via entity or `from_text` when requested |
| `order_code` | `ORD-XXXX` (4 uppercase digits) | `return_form` | Regex: `\bORD-\d{4}\b` (validator uppercases input) |
| `return_reason` | Short text describing reason (min 3 chars) | `return_form` | Captured via `from_text` or entity (e.g., *"too small"*, *"damaged"*, *"wrong color"*) |

---

## 3. Slots & Mappings

| Slot | Type | `influence_conversation` | Form | Primary Mapping |
| --- | --- | --- | --- | --- |
| `shoe_model` | `text` | `false` | `order_form` | `from_entity` (`shoe_model`), fallback `from_text` when `requested_slot: shoe_model` |
| `shoe_size` | `text` | `false` | `order_form` | `from_entity` (`shoe_size`), fallback `from_text` when `requested_slot: shoe_size` |
| `customer_name` | `text` | `false` | `order_form` | `from_entity` (`customer_name`), fallback `from_text` when `requested_slot: customer_name` |
| `order_code` | `text` | `false` | `return_form` | `from_entity` (`order_code`), fallback `from_text` when `requested_slot: order_code` |
| `return_reason` | `text` | `false` | `return_form` | `from_entity` (`return_reason`), fallback `from_text` when `requested_slot: return_reason` |
| `matched_shoe_id` | `any` | `false` | internal (`order_form`) | `custom` — set by `validate_order_form` after catalog/stock check |
| `matched_shoe_price` | `float` | `false` | internal (`order_form`) | `custom` — set by `validate_order_form` for confirmation summary |
| `last_order_code` | `text` | `false` | output (`order_form`) | `custom` — set by `action_create_order` (`ORD-XXXX`) |
| `last_return_code` | `text` | `false` | output (`return_form`) | `custom` — set by `action_create_return` (`RET-XXXX`) |
| `pending_confirmation` | `categorical` (`order`, `return`, `none`) | `true` | shared | `custom` — set when a form completes and awaits `affirm` / `deny` |

> **Mapping rule:** Setting `influence_conversation: false` on form data slots prevents TEDPolicy from fragmenting dialogue state across arbitrary text values, keeping stories compact and reliable.

---

## 4. Flow 1 — Place a Shoe Order (`order_form`)

### 4.1 Overview

- **Trigger:** User intent `order_shoe`.
- **Required slots (in order):** `shoe_model` → `shoe_size` → `customer_name`.
- **Validator action:** `validate_order_form` (`ValidateOrderForm`).
- **Submission action:** `action_create_order` (`ActionCreateOrder`).
- **Backend endpoints:**
  - `GET /api/v1/orders/shoes` — catalog lookup, size availability, stock check, unit price.
  - `POST /api/v1/orders` — creates order, decrements stock, returns `ORD-XXXX`.
- **Confirmation gate:** After all 3 slots are valid, bot sets `pending_confirmation: order` and utters `utter_confirm_order` before calling `POST /api/v1/orders`.

### 4.2 Flow Diagram

```mermaid
flowchart TD
    A["Intent: order_shoe"] --> B["Activate order_form"]
    B --> C["Collect & validate shoe_model<br/>(exists in catalog?)"]
    C -- "Invalid / unknown" --> C1["utter_invalid_shoe_model + list sample models"]
    C1 --> C
    C -- "Valid" --> D["Collect & validate shoe_size<br/>(available & stock > 0?)"]
    D -- "Invalid format" --> D1["utter_invalid_shoe_size"]
    D1 --> D
    D -- "Out of stock" --> D2["utter_shoe_out_of_stock<br/>(suggest available sizes or reset shoe_model)"]
    D2 --> D
    D -- "Valid & in stock" --> E["Collect & validate customer_name<br/>(non-empty, >= 2 chars)"]
    E -- "Invalid" --> E1["utter_invalid_customer_name"]
    E1 --> E
    E -- "Valid" --> F["Set pending_confirmation = order<br/>utter_confirm_order (model, size, name, price)"]
    F --> G{"User response"}
    G -- "affirm" --> H["action_create_order<br/>POST /api/v1/orders"]
    H -- "201 Created" --> I["utter_order_created (ORD-XXXX)<br/>Reset order_form slots"]
    H -- "409 Out of stock / 5xx" --> J["utter_order_failed<br/>Reset pending_confirmation"]
    G -- "deny" --> K["utter_order_cancelled<br/>Reset order_form slots"]
```

### 4.3 Validation Rules (`validate_order_form`)

| Slot | Validation Check | On Failure |
| --- | --- | --- |
| `shoe_model` | Match input (case-insensitive, trimmed) against catalog from `GET /api/v1/orders/shoes`. | Clear `shoe_model`; reply with available models (`utter_invalid_shoe_model`). |
| `shoe_size` | Parse numeric size; verify matching `(shoe_model, shoe_size)` exists and `stock_quantity > 0`. | If format invalid → clear `shoe_size`, reply `utter_invalid_shoe_size`. If out of stock → clear `shoe_size`, reply `utter_shoe_out_of_stock` listing in-stock sizes for that model (or prompt user to pick another model). |
| `customer_name` | Strip whitespace; length 2–80; contains alphabetic characters (no digits-only or empty text). | Clear `customer_name`; reply `utter_invalid_customer_name`. |

*Note on inline entities:* If the user supplies `shoe_model`, `shoe_size`, and `customer_name` in the initial `order_shoe` message, `validate_order_form` validates all provided slots in one turn and jumps straight to confirmation.

*Note on `deny` mid-form:* If the user sends `deny` / *"cancel"* while `order_form` is active, deactivate the form, clear `shoe_model`/`shoe_size`/`customer_name`/`matched_shoe_id`/`matched_shoe_price`, set `pending_confirmation: none`, and respond with `utter_order_cancelled`.

---

## 5. Flow 2 — Request a Return (`return_form`)

### 5.1 Overview

- **Trigger:** User intent `request_return`.
- **Required slots (in order):** `order_code` → `return_reason`.
- **Validator action:** `validate_return_form` (`ValidateReturnForm`).
- **Submission action:** `action_create_return` (`ActionCreateReturn`).
- **Backend endpoints:**
  - `GET /api/v1/orders/{order_code}` — verify order exists, is eligible for return, and does not already have an active return request.
  - `POST /api/v1/returns` — creates return request, returns `RET-XXXX`.
- **Confirmation gate:** After both slots are valid, bot sets `pending_confirmation: return` and utters `utter_confirm_return` before calling `POST /api/v1/returns`.

### 5.2 Eligibility Rules

An order is **eligible for return** when all of the following hold (enforced by backend, surfaced clearly by `validate_return_form`):
1. `order_code` matches `^ORD-\d{4}$` (after `.strip().upper()`).
2. Order exists in the `orders` table (`GET /api/v1/orders/{order_code}` returns `200`).
3. Order status allows return (not already `returned` or `cancelled`).
4. No existing active/pending return request is attached to the order.

### 5.3 Flow Diagram

```mermaid
flowchart TD
    A["Intent: request_return"] --> B["Activate return_form"]
    B --> C["Collect & validate order_code"]
    C -- "Bad format" --> C1["utter_invalid_order_code_format<br/>(expect ORD-XXXX)"]
    C1 --> C
    C -- "404 Not Found" --> C2["utter_order_not_found"]
    C2 --> C
    C -- "Ineligible / already returned" --> C3["utter_order_not_eligible<br/>(deactivate form & reset slots)"]
    C -- "Eligible" --> D["Collect & validate return_reason<br/>(length >= 3 chars)"]
    D -- "Too short / empty" --> D1["utter_invalid_return_reason"]
    D1 --> D
    D -- "Valid" --> E["Set pending_confirmation = return<br/>utter_confirm_return (order_code, reason)"]
    E --> F{"User response"}
    F -- "affirm" --> G["action_create_return<br/>POST /api/v1/returns"]
    G -- "201 Created" --> H["utter_return_created (RET-XXXX)<br/>Reset return_form slots"]
    G -- "409 Conflict / 5xx" --> I["utter_return_failed<br/>Reset pending_confirmation"]
    F -- "deny" --> J["utter_return_cancelled<br/>Reset return_form slots"]
```

### 5.4 Validation Rules (`validate_return_form`)

| Slot | Validation Check | On Failure |
| --- | --- | --- |
| `order_code` | Normalize with `.strip().upper()`; match `^ORD-\d{4}$`; fetch `GET /api/v1/orders/{order_code}`; verify eligibility. | Bad format → clear `order_code`, `utter_invalid_order_code_format`. Not found → clear `order_code`, `utter_order_not_found`. Ineligible → deactivate form, clear slots, `utter_order_not_eligible` (with reason). |
| `return_reason` | Strip whitespace; minimum length 3 chars, maximum 300 chars. | Clear `return_reason`; `utter_invalid_return_reason`. |

*Note on backend outage:* If `backend_client` encounters a network error or timeout during validation, do not crash or mark the slot valid—clear the slot or deactivate the form and utter `utter_backend_unavailable`.

---

## 6. Basic Conversation Hygiene

### 6.1 Hygiene Rules

| Trigger | Active Loop | Action / Response | Notes |
| --- | --- | --- | --- |
| `greet` | None | `utter_greet` | Introduces the assistant and lists the 2 supported actions (place order / request return) |
| `goodbye` | Any | Deactivate active form (if any), reset `pending_confirmation: none`, `utter_goodbye` | Clean exit at any point |
| `affirm` | None, `pending_confirmation: order` | `action_create_order` | Executes confirmed order |
| `affirm` | None, `pending_confirmation: return` | `action_create_return` | Executes confirmed return |
| `affirm` | None, `pending_confirmation: none` | `utter_how_can_i_help` | Prevents dead-end response on stray "yes" |
| `deny` | `order_form` or `pending_confirmation: order` | `action_reset_order_slots` + `utter_order_cancelled` | Clean cancellation |
| `deny` | `return_form` or `pending_confirmation: return` | `action_reset_return_slots` + `utter_return_cancelled` | Clean cancellation |
| `deny` | None, `pending_confirmation: none` | `utter_goodbye` or `utter_how_can_i_help` | Politely offers further help |
| `nlu_fallback` | Any | `utter_default` | Explains the 2 supported workflows and asks user to rephrase |

### 6.2 NLU Fallback Policy

- Use `FallbackClassifier` in `rasa/config.yml`:
  - `threshold: 0.45` (tuned later in Phase 6 using `rasa test nlu`).
  - `ambiguity_threshold: 0.1`.
- **Single-stage simple fallback:** On `nlu_fallback`, utter `utter_default` without breaking an active form—the bot gently re-states what it can help with and preserves current form slots.
- **No endless loops:** If `utter_default` triggers while a form is active, `RulePolicy` simply waits for the user's next message (or the user can say *"cancel"* / *"goodbye"* to exit).

---

## 7. Responses & Custom Actions Inventory

### 7.1 Domain Responses (`utter_*`)

| Response | Purpose |
| --- | --- |
| `utter_greet` | Welcome message stating supported actions (order shoes, return an order) |
| `utter_goodbye` | Polite sign-off |
| `utter_how_can_i_help` | Short prompt offering to place an order or request a return |
| `utter_default` | NLU fallback message reminding user of supported capabilities |
| `utter_ask_shoe_model` | Ask which shoe model the user wants to order |
| `utter_ask_shoe_size` | Ask for desired shoe size |
| `utter_ask_customer_name` | Ask for customer's name |
| `utter_invalid_shoe_model` | Model not found in catalog (suggest available models) |
| `utter_invalid_shoe_size` | Unrecognized shoe size format |
| `utter_shoe_out_of_stock` | Requested model/size has 0 stock |
| `utter_invalid_customer_name` | Invalid customer name input |
| `utter_confirm_order` | Summarize `{shoe_model}`, size `{shoe_size}`, `{customer_name}`, `{matched_shoe_price}` and ask yes/no |
| `utter_order_created` | Confirm success with `{last_order_code}` (`ORD-XXXX`) |
| `utter_order_cancelled` | Acknowledge cancelled order |
| `utter_order_failed` | Report backend failure creating the order |
| `utter_ask_order_code` | Ask for order code (`ORD-XXXX`) |
| `utter_ask_return_reason` | Ask reason for return |
| `utter_invalid_order_code_format` | Expected `ORD-XXXX` format |
| `utter_order_not_found` | No order exists with that code |
| `utter_order_not_eligible` | Order cannot be returned (already returned / cancelled / duplicate request) |
| `utter_invalid_return_reason` | Reason missing or too short |
| `utter_confirm_return` | Summarize `{order_code}` and `{return_reason}` and ask yes/no |
| `utter_return_created` | Confirm success with `{last_return_code}` (`RET-XXXX`) |
| `utter_return_cancelled` | Acknowledge cancelled return |
| `utter_return_failed` | Report backend failure creating the return |
| `utter_backend_unavailable` | Temporary backend/service connectivity error |

### 7.2 Custom Actions

| Action Name | Class / Module | Responsibility |
| --- | --- | --- |
| `validate_order_form` | `ValidateOrderForm` (`rasa/actions/order_actions.py`) | Validates `shoe_model`, `shoe_size` (+ stock), `customer_name` via `backend_client`; sets `matched_shoe_id` & `matched_shoe_price` |
| `action_create_order` | `ActionCreateOrder` (`rasa/actions/order_actions.py`) | Submits `POST /api/v1/orders`, sets `last_order_code`, utters result, resets order slots & `pending_confirmation` |
| `validate_return_form` | `ValidateReturnForm` (`rasa/actions/return_actions.py`) | Validates `order_code` format/existence/eligibility and `return_reason` via `backend_client` |
| `action_create_return` | `ActionCreateReturn` (`rasa/actions/return_actions.py`) | Submits `POST /api/v1/returns`, sets `last_return_code`, utters result, resets return slots & `pending_confirmation` |
| `action_reset_order_slots` | `ActionResetOrderSlots` (`rasa/actions/order_actions.py`) | Clears order form slots and `pending_confirmation` on cancel |
| `action_reset_return_slots` | `ActionResetReturnSlots` (`rasa/actions/return_actions.py`) | Clears return form slots and `pending_confirmation` on cancel |

---

## 8. Sample Dialogues

### 8.1 Order Happy Path
> **User:** Hi
> **Bot:** Hello! I can help you **place a shoe order** or **request a return**. What would you like to do?
> **User:** I want to order shoes
> **Bot:** Which shoe model would you like to order?
> **User:** Air Runner Pro
> **Bot:** What shoe size would you like?
> **User:** 42
> **Bot:** May I have your full name for the order?
> **User:** Alice Smith
> **Bot:** Please confirm your order: **Air Runner Pro**, size **42**, for **Alice Smith** — Total: **$120.00**. Shall I place this order?
> **User:** Yes
> **Bot:** Your order has been placed! Order code: **ORD-1004**.

### 8.2 Return Happy Path
> **User:** I need to return order ORD-1001
> **Bot:** Sure! What is the reason for returning **ORD-1001**?
> **User:** The size is too small
> **Bot:** Please confirm your return request for **ORD-1001** (reason: *The size is too small*). Shall I submit it?
> **User:** Yes, go ahead
> **Bot:** Your return request has been submitted! Return code: **RET-2001**.

### 8.3 Invalid Order Code & Fallback
> **User:** Return 12345
> **Bot:** That doesn't look like a valid order code. Please provide it in the format **ORD-XXXX** (e.g., `ORD-1001`).
> **User:** What's the weather in Cairo?
> **Bot:** Sorry, I didn't understand that. I can help you **place a shoe order** or **request a return**.
