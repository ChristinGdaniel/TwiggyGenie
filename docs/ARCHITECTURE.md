# Twiggy Genie â€” Backend & Database Architecture

## 1. Overview

Twiggy Genie uses a layered, modular FastAPI + SQLAlchemy 2.0 architecture designed for:
- **Local simplicity** using SQLite (`sqlite:///./twiggy_genie.db`) with foreign keys enforced (`PRAGMA foreign_keys=ON`).
- **Production portability** to PostgreSQL by swapping `DATABASE_URL` (e.g., `postgresql+psycopg://...`) without modifying ORM models or queries.
- **Strict user-level data isolation** across profiles, carts, orders, and confirmation tokens.
- **Safety-by-design** for dietary/allergen guardrails, untrusted restaurant descriptions, and confirmation-gated order placement.

---

## 2. Database Schema (9 Tables)

```mermaid
erDiagram
    users ||--o| user_profiles : has
    users ||--o| carts : owns
    users ||--o{ orders : places
    users ||--o{ order_confirmations : receives
    restaurants ||--o{ dishes : serves
    restaurants ||--o{ orders : fulfills
    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : referenced_by
    orders ||--o{ order_items : contains
    dishes ||--o{ order_items : referenced_by
```

### Table Summary

1. **`users`** â€” Authentication identity (`id`, unique `email`, `hashed_password`, `created_at`).
2. **`user_profiles`** â€” 1:1 with `users` (`user_id` PK/FK `CASCADE`). Stores `full_name`, `address`, `city`, `latitude`, `longitude`, `diet` (`veg`, `nonveg`, `jain`, `eggetarian`), `allergens` (JSON/JSONB list), and `default_budget` (`>= 0`).
3. **`restaurants`** â€” Preserves all 11 dataset fields and original IDs (`R001`â€“`R120`), including `is_open`, `open_hours`, `lat`, `lng`, `rating` (`0â€“5`), and `price_band` (`1â€“4`).
4. **`dishes`** â€” Preserves all 10 dataset fields and original IDs (`D0001`â€“`D3000`), linked to `restaurants.id` (`CASCADE`). Enforces `veg_type` (`veg`, `egg`, `nonveg`), `spice_level` (`0â€“5`), `price >= 0`, `prep_minutes >= 0`, `rating` (`0â€“5`), and `allergens` (JSON/JSONB list).
5. **`carts`** â€” One active cart per user (`user_id` unique FK `CASCADE`), with `created_at` and `updated_at`.
6. **`cart_items`** â€” Line items (`cart_id` FK `CASCADE`, `dish_id` FK `CASCADE`), unique `(cart_id, dish_id)`, `quantity > 0`, `unit_price >= 0`.
7. **`orders`** â€” User-owned orders (`user_id` FK `CASCADE`, `restaurant_id` FK `RESTRICT`), `total_amount >= 0`, `delivery_address`, `status`, `created_at`.
8. **`order_items`** â€” Immutable order line items (`order_id` FK `CASCADE`, `dish_id` FK `RESTRICT`), `quantity > 0`, `unit_price >= 0`.
9. **`order_confirmations`** â€” Single-use server-issued confirmation tokens (`confirmation_id` unique, `user_id` FK `CASCADE`, `cart_snapshot` JSON/JSONB, `expires_at`, `used_at`, `created_at`) ensuring no order can be placed without explicit confirmation.

---

## 3. Cross-Database Portability (SQLite â†” PostgreSQL)

- **`UTCDateTime` TypeDecorator (`backend/app/database/base.py`):** Normalizes all datetimes to UTC on write and ensures timezone-aware UTC `datetime` objects are returned on readâ€”even on SQLite, which otherwise drops `tzinfo`.
- **`JSON().with_variant(JSONB(), "postgresql")`:** Stores allergen lists and `cart_snapshot` as standard JSON on SQLite and native `JSONB` on PostgreSQL.
- **SQLite Foreign Keys:** `PRAGMA foreign_keys=ON` is enabled on every SQLite connection via SQLAlchemy's `connect` event listener.
- **Constraint Naming Convention:** `MetaData(naming_convention=...)` ensures deterministic constraint names for Alembic migrations.

---

## 4. Seeding Strategy (`backend/scripts/seed_database.py`)

- Reads `dataset/restaurants.json` (120 records) and `dataset/dishes.json` (3,000 records) read-only.
- Checks existing primary keys before inserting so repeated runs are **idempotent** (0 duplicates).
- Flushes restaurants before inserting dishes and validates every `restaurant_id` reference.
- Preserves `is_open: false` (9 closed restaurants) and `spice_level: 0` (430 non-spicy dishes).

---

## 5. Authentication & User Profile Architecture (M1)

### Authentication Flow
1. **Registration (`POST /api/auth/register`):**
   - Validates email format, password strength (`>= 8` chars, uppercase, lowercase, digit), `diet` (`veg`, `nonveg`, `jain`, `eggetarian`), positive `default_budget`, and geographic coordinates.
   - Normalizes email to lowercase and allergens to lowercase deduplicated strings.
   - Rejects duplicate emails with `409 Conflict`.
   - Hashes password with **Argon2id** (`argon2-cffi`) and atomically creates `users`, `user_profiles`, and an empty `carts` row.
   - Returns `UserResponse` (`hashed_password` is never serialized).
2. **Login (`POST /api/auth/login`):**
   - Verifies email + Argon2 password hash via `verify_password()`.
   - Returns a uniform `401 Unauthorized` on unknown email or wrong password to prevent account enumeration.
   - Issues a signed JWT (`Bearer` token) with `sub` (user ID), `iat`, and `exp`.

### JWT Architecture & Security
- **Library:** `PyJWT` (`HS256` by default, configurable via `JWT_ALGORITHM`).
- **Secret Management:** `JWT_SECRET_KEY` and `ACCESS_TOKEN_EXPIRE_MINUTES` are loaded from environment variables / `.env` via `pydantic-settings` (`backend/app/core/config.py`), never hardcoded in route or service logic.
- **Validation:** `decode_access_token()` enforces signature verification, `sub` presence, and `exp` expiration checks.
- **Reusable Dependency:** `get_current_user` (`backend/app/api/deps.py`) extracts the `Authorization: Bearer <token>` header, decodes the JWT, and resolves the `User` record from SQLAlchemy.

### Password Hashing
- Uses `argon2.PasswordHasher` (**Argon2id**) in `backend/app/core/security.py`, providing memory-hard salted hashing without length truncation issues.

### User Isolation
- `GET /api/profile` and `PUT /api/profile` accept **no `user_id` parameter** in the URL or request body.
- All profile queries and updates are strictly scoped to `current_user.id` derived from the verified JWT `sub` claim, making cross-user access or modification impossible.

---

## 6. Twiggy Commerce API Architecture (M2)

### Endpoints Implemented
- **Restaurants & Menus (`backend/app/api/restaurants.py`):**
  - `GET /api/restaurants` â€” Filter by `city`, `cuisine`, `min_rating`, `price_band`, `veg_only`, and `max_eta`.
  - `GET /api/restaurants/{restaurant_id}` â€” Restaurant details with Haversine distance and ETA.
  - `GET /api/restaurants/{restaurant_id}/menu` â€” Filter by `veg_type`, `jain_friendly`, `spice_level` (`0â€“5`), `max_spice_level` (`0â€“5`), `max_price`, and `exclude_allergens`.
- **Shopping Cart (`backend/app/api/cart.py`):**
  - `POST /api/cart/items`, `GET /api/cart`, `PUT /api/cart/items/{item_id}`, `DELETE /api/cart/items/{item_id}`, `DELETE /api/cart`.
- **Orders & Confirmation (`backend/app/api/orders.py`):**
  - `POST /api/orders/preview`, `POST /api/orders/confirm`, `GET /api/orders`, `GET /api/orders/{order_id}`, `POST /api/orders/{order_id}/cancel`.

### Delivery ETA Calculation (`backend/app/services/eta_service.py`)
1. **Distance:** Great-circle distance (`haversine_km`) in kilometers between user `(latitude, longitude)` and restaurant `(lat, lng)` (`R = 6371.0 km`).
2. **Travel Time:** `round((distance_km / 25.0) * 60) + 5` minutes (`25.0 km/h` average delivery speed + `5 min` pickup/dispatch overhead; falls back to `15 min` if user coordinates are absent).
3. **Total ETA:** `prep_minutes + travel_minutes`.

### Cart & Safety Security (`backend/app/services/safety_service.py`, `cart_service.py`)
- All endpoints require JWT authentication (`get_current_user`) and scope queries to `current_user.id`.
- Cart items are validated against the database (`Dish` existence, `Restaurant.is_open == True`, single-restaurant cart constraint, `quantity > 0`).
- Dietary (`veg`, `nonveg`, `jain`, `eggetarian`) and allergen restrictions are enforced server-side on every cart mutation and order check.
- Client-supplied prices are never accepted; `unit_price` and `total_amount` are always computed from `dishes.price`.

### Order Confirmation & Lifecycle (`backend/app/services/order_service.py`, `order_simulator.py`)
- **Two-Step Confirmation:** `POST /api/orders/preview` issues a cryptographically random `secrets.token_urlsafe(32)` `confirmation_id` bound to `user_id`, a `cart_snapshot`, and a 10-minute expiration (`expires_at`).
- **Confirmation Enforcement:** `POST /api/orders/confirm` rejects missing, unknown, cross-user, expired, or already-used (`used_at != None`) confirmations, and revalidates cart contents, DB prices, `is_open == True`, and safety rules before creating the order and clearing the cart.
- **Lifecycle Simulator:** Background thread advances orders `PLACED â†’ ACCEPTED â†’ PREPARING â†’ OUT_FOR_DELIVERY â†’ DELIVERED`, checking `order.status` before every transition so `CANCELLED` orders stop immediately.

---

## 7. Twiggy MCP Server Architecture (M3)

- **Transport:** Official Python MCP SDK (`mcp.server.mcpserver.MCPServer`) exposed via **Streamable HTTP** (`stateless_http=True`) and mounted at `/mcp` in `backend/app/main.py`.
- **Authentication (`backend/app/mcp/auth.py`):** `MCPBearerAuthMiddleware` wraps `/mcp`, validates `Authorization: Bearer <jwt>` using `decode_access_token()`, verifies the user exists in SQLAlchemy, returns HTTP `401` on missing/invalid/expired tokens, and binds `mcp_current_user_id` via `ContextVar`.
- **Zero Duplication (`backend/app/mcp/server.py`):** All 8 MCP tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) delegate directly to `catalog_service`, `cart_service`, and `order_service` using the JWT-authenticated userâ€”never trusting any `user_id` argument.
- **Evaluation Token Endpoint (`backend/app/api/eval.py`):** `POST /api/eval/token` provisions a fresh isolated user + `UserProfile` + `Cart` and returns `{"token": "<jwt>"}` for automated competition evaluation.

---

## 8. Genie Conversational AI Agent (M4)

- **Gemini SDK (`backend/app/agent/genie.py`):** Uses the official `google-genai` Python SDK (`genai.Client(api_key=...)`) with `GEMINI_API_KEY` and `GEMINI_MODEL` read from environment variables. Missing keys return a clear `503 Service Unavailable` error.
- **MCP Tool Bridge (`backend/app/agent/mcp_client.py`):** Opens an authenticated Streamable HTTP `ClientSession` to `/mcp` using the user's Bearer JWT, discovers the 8 MCP tools dynamically via `list_tools()`, converts their JSON schemas into Gemini `FunctionDeclaration`s, and executes tool calls in a multi-turn loop.
- **Code-Enforced Safeguards (`backend/app/agent/guardrails/safety.py`):**
  - Sanitizes untrusted merchant `description` fields before returning tool outputs to Gemini.
  - Blocks `place_order` unless `confirmation_id` was issued by `preview_order` in the user's session **and** the user explicitly confirmed in the current message.
  - Flags orders exceeding â‚¹2,000 for explicit re-confirmation.
  - Isolates conversation history and confirmation tracking per `user_id`.
- **Chat Endpoint (`backend/app/api/chat.py`):** `POST /api/chat` and `DELETE /api/chat/history` (both protected by `get_current_user`).

---

## 9. End-to-End Evaluation (M6)

- **Evaluation Runner:** `tests/eval/run_m6_eval.py` executes official competition intents against the running FastAPI backend and Gemini-powered Genie agent.
- **Dataset:** 30 unique intents evaluated from the 40 official intents in `dataset/intents.json`, exceeding the minimum requirement of 25.
- **Verified Results:**
  - PASS: 26
  - REVIEW: 4
  - FAIL: 0
  - ERROR: 0
  - PASS rate: 86.7%
- **Review Cases:** Intents 5, 6, 15, and 29 require review because the requested restaurant or dish was unavailable in the supplied dataset.
- **Order Safety:** Order placement was disabled during automated evaluation to prevent unintended orders.
- **Automated Tests:** The full pytest suite completed successfully with 29 passed tests.
- **Additional Live Verification:** Actual Gemini and MCP interactions were tested for multi-turn ordering, confirmation enforcement, and prompt-injection protection.
