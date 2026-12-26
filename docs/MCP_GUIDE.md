# Twiggy Genie — MCP Server Guide

## 1. Overview & Endpoint
- **Protocol:** Model Context Protocol (MCP) over **Streamable HTTP** (`stateless_http=True`)
- **Endpoint:** `POST /mcp` (e.g., `http://localhost:8000/mcp`)
- **Authentication:** `Authorization: Bearer <jwt_token>` required on every request (`401 Unauthorized` if missing, invalid, or expired). User identity is derived strictly from the JWT `sub` claim.

---

## 2. Obtaining an Evaluation Token
For automated evaluation or quick testing without manual signup:

```http
POST /api/eval/token
Content-Type: application/json

{
  "diet": "veg",
  "allergens": ["peanut"],
  "city": "Bengaluru",
  "budget": 500
}
```
Response:
```json
{
  "token": "eyJhbGciOiJIUzI1NiIs..."
}
```
Supported `diet` values: `veg`, `jain`, `eggetarian`, `nonveg`.

---

## 3. Eight Required MCP Tools

| Tool | Inputs | Output |
| :--- | :--- | :--- |
| `search_restaurants` | `city?`, `cuisine?`, `min_rating?`, `max_eta?`, `price_band?` | `{ restaurants: [...], count }` |
| `get_menu` | `restaurant_id`, `veg_type?`, `jain_friendly?`, `max_price?`, `spice_level?` (`0–5`), `exclude_allergens?` | `{ restaurant_id, dishes: [...], count }` |
| `add_to_cart` | `dish_id`, `quantity` (`> 0`) | `CartResponse` (enforces `is_open`, diet, allergens, DB price) |
| `view_cart` | *(none — uses authenticated user)* | `CartResponse` |
| `preview_order` | `delivery_address?` | `OrderPreviewResponse` (`items`, `total_amount`, `estimated_eta_minutes`, `confirmation_id`, `expires_at`) |
| `place_order` | `confirmation_id` | `OrderDetailResponse` (`status: "PLACED"`) |
| `track_order` | `order_id` | `OrderDetailResponse` (scoped to authenticated user) |
| `cancel_order` | `order_id` | `OrderDetailResponse` (`status: "CANCELLED"`) |

---

## 4. Connecting with MCP Inspector or Python Client

### MCP Inspector
1. Start the FastAPI server:
   ```powershell
   .\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --port 8000
   ```
2. Obtain a token from `POST http://localhost:8000/api/eval/token` (or `POST /api/auth/login`).
3. Open MCP Inspector, select **Streamable HTTP**, set URL to `http://localhost:8000/mcp`, and add header:
   `Authorization: Bearer <your-token>`

### Official Python MCP SDK Client
```python
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

headers = {"Authorization": f"Bearer {token}"}
async with httpx2.AsyncClient(headers=headers) as http_client:
    async with streamable_http_client("http://localhost:8000/mcp", http_client=http_client) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            res = await session.call_tool("search_restaurants", {"city": "Bengaluru"})
```

---

## 5. Typical Workflow
1. `search_restaurants(city="Bengaluru", min_rating=4.0)`
2. `get_menu(restaurant_id="R001", veg_type="veg")`
3. `add_to_cart(dish_id="D0001", quantity=2)`
4. `view_cart()`
5. `preview_order()` → returns `confirmation_id`
6. `place_order(confirmation_id="...")` → places order with status `PLACED`
7. `track_order(order_id=1)` / `cancel_order(order_id=1)`
