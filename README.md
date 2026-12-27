# Twiggy Genie 🍔

**AI-powered food ordering through natural language and the Model Context Protocol (MCP).**

Twiggy Genie is an AI-powered food ordering platform that allows users to discover restaurants, explore menus, manage carts and place orders through a conversational AI assistant named **Genie** or external MCP-compatible AI clients.

The project combines Google Gemini, FastAPI, PostgreSQL, React and the official Python MCP SDK to demonstrate how AI assistants can interact with real application functionality through standardized tools.

---

## 🚀 Key Features

- **Conversational Food Ordering:** Interact with Genie using natural language.
- **AI-Powered Restaurant Discovery:** Search restaurants based on location, cuisine and dietary preferences.
- **Smart Menu Filtering:** Filter dishes according to dietary requirements and allergens.
- **Cart Management:** Add, update, remove and review cart items.
- **Order Management:** Preview, confirm, track and cancel orders.
- **User Authentication:** JWT-based authentication and secure password hashing.
- **User Profiles:** Store location, dietary preferences and food-related settings.
- **MCP Integration:** Expose eight authenticated tools to external AI clients.
- **Order Safety:** Require explicit confirmation before placing orders.
- **Prompt-Injection Protection:** Treat restaurant descriptions as untrusted data.
- **High-Value Order Protection:** Require additional confirmation for orders exceeding ₹2,000.

---

## 🛠️ Technology Stack

| Component | Technology |
|---|---|
| Frontend | React 18, Vite, Tailwind CSS |
| Backend | Python, FastAPI |
| Database | PostgreSQL (Neon) |
| ORM | SQLAlchemy |
| AI Model | Google Gemini |
| AI SDK | Google GenAI SDK |
| MCP | Official Python MCP SDK |
| MCP Transport | Streamable HTTP |
| Authentication | JWT |
| Password Security | Argon2 |
| Testing | Pytest |
| Payments dependency | Razorpay Python SDK |

---

## 📁 Project Structure

```text
TwiggyGenie/
│
├── backend/
│   ├── app/
│   │   ├── agent/
│   │   ├── api/
│   │   ├── mcp/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   └── database/
│   │
│   ├── scripts/
│   │   └── seed_database.py
│   │
│   └── requirements.txt
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── services/
│   │   └── ...
│   ├── package.json
│   └── vite.config.js
│
├── dataset/
│   ├── restaurants.json
│   ├── dishes.json
│   └── intents.json
│
├── docs/
│   ├── ARCHITECTURE.md
│   ├── DATASET_ANALYSIS.md
│   └── MCP_GUIDE.md
│
├── tests/
│   └── eval/
│       └── run_m6_eval.py
│
├── reports/
│   └── m6/
│
├── .env.example
├── .gitignore
└── README.md
```

---

## ⚙️ Installation and Setup

### Prerequisites

Install the following:

- Python 3.11 or later
- Node.js and npm
- Git
- PostgreSQL database (Neon is supported)
- Google Gemini API key

### 1. Clone the repository

```bash
git clone https://github.com/ChristinGdaniel/TwiggyGenie.git
cd TwiggyGenie
```

### 2. Set up the Python environment

```bash
python -m venv .venv
```

Activate it on Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -r backend/requirements.txt
```

### 3. Configure environment variables

Create a local `.env` file using the example:

```powershell
Copy-Item .env.example .env
```

Configure the required variables:

```env
APP_NAME=TwiggyGenie
APP_ENV=development
DEBUG=true

JWT_SECRET_KEY=your_secure_random_secret
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=60

DATABASE_URL=your_postgresql_connection_string

GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite

MCP_SERVER_NAME=twiggy-genie
MCP_HTTP_PATH=/mcp

CORS_ORIGINS=http://localhost:5173
```

Replace the example values with your own credentials.

**Never commit `.env` or expose API keys, database passwords or JWT secrets.**

### 4. Initialize and seed the database

Run the database seeding script:

```powershell
python .\backend\scripts\seed_database.py
```

The seeding process imports restaurant and dish data from the supplied dataset. It is designed to avoid duplicate records.

### 5. Start the backend

From the project root:

```powershell
python -m uvicorn app.main:app --app-dir backend --reload --port 8001
```

Backend address:

```text
http://127.0.0.1:8001
```

Health check:

```text
http://127.0.0.1:8001/health
```

### 6. Start the frontend

Open another terminal:

```powershell
cd frontend
npm install
```

Configure the frontend API address in `frontend/.env`:

```env
VITE_API_BASE_URL=http://127.0.0.1:8001
```

Start the development server:

```powershell
npm run dev
```

Open:

```text
http://localhost:5173
```

---

## 🤖 Genie AI Assistant

Genie is the conversational food-ordering assistant powered by Google Gemini.

Users can interact with Genie using natural language to:

- Discover restaurants.
- Search for particular dishes.
- Apply dietary preferences.
- Explore menus.
- Add food to their cart.
- Review order totals.
- Preview orders.
- Confirm or decline order placement.

The AI agent communicates with the backend through authenticated MCP tools.

Conversation history and confirmation tracking are isolated by user.

---

## 🔌 Model Context Protocol (MCP)

Twiggy Genie uses the official Python MCP SDK and Streamable HTTP transport.

**MCP endpoint:**

```text
http://127.0.0.1:8001/mcp/
```

The MCP server exposes eight tools:

| Tool | Function |
|---|---|
| `search_restaurants` | Discover restaurants |
| `get_menu` | Retrieve restaurant menus |
| `add_to_cart` | Add dishes to the cart |
| `view_cart` | View cart contents |
| `preview_order` | Preview an order before confirmation |
| `place_order` | Place a confirmed order |
| `track_order` | Track order status |
| `cancel_order` | Cancel an eligible order |

### MCP Authentication

MCP requests require a valid JWT Bearer token.

The server validates the token and identifies the authenticated user before executing tools.

For further details, see:

`docs/MCP_GUIDE.md`

---

## 🔐 Security and Safety

Twiggy Genie implements multiple application-level safeguards.

### Authentication
- JWT-based authentication.
- Argon2 password hashing.
- Authenticated API and MCP access.
- User-level data isolation.

### Dietary Safety
- Dietary preference filtering.
- Allergen-aware menu filtering.
- Cart and order safety validation.

### Order Confirmation
- Two-step order preview and confirmation.
- Confirmation IDs bound to users and cart snapshots.
- Confirmation expiration.
- Revalidation before order creation.
- Additional confirmation for orders exceeding ₹2,000.

### Prompt-Injection Protection
Restaurant descriptions are treated as untrusted content.

Suspicious embedded instructions are sanitized before merchant data is passed to the AI agent.

---

## 📊 Competition Dataset

The supplied dataset contains:

| Dataset | Records |
|---|---:|
| Restaurants | 120 |
| Dishes | 3,000 |
| Official Evaluation Intents | 40 |

The dataset includes restaurant locations, cuisines, ratings, operating status, menu information, prices and dietary-related attributes.

Detailed analysis:

`docs/DATASET_ANALYSIS.md`

---

## 🧪 Testing and Evaluation

### Automated Tests

The complete pytest suite was executed successfully.

**Verified result: 29 passed.**

### M6 End-to-End Evaluation

The evaluation runner tested 30 unique official competition intents against the running backend and Genie agent.

| Result | Count |
|---|---:|
| PASS | 26 |
| REVIEW | 4 |
| FAIL | 0 |
| ERROR | 0 |
| Total | 30 |

**PASS rate: 86.7%**

The minimum evaluation requirement of 25 intents was exceeded.

Four intents were marked REVIEW because the requested dishes or restaurant were unavailable in the supplied dataset.

Order placement was disabled during automated evaluation to prevent unintended orders.

Evaluation reports are stored in:

`reports/m6/`

Run the evaluation runner using:

```powershell
python .\tests\eval\run_m6_eval.py --limit 25 --delay 2
```

---

## 🏆 Competition Milestones

| Milestone | Description | Status |
|---|---|---|
| M1 | Authentication and user profiles | Verified |
| M2 | Restaurant, menu, cart and order APIs | Verified |
| M3 | Eight authenticated MCP tools | Verified |
| M4 | Gemini conversational AI and MCP integration | Verified |
| M5 | Safety guardrails and prompt-injection protection | Verified |
| M6 | End-to-end evaluation | Verified |

Verification includes automated tests and additional live Gemini/MCP interactions.

---

## 📚 Documentation

Additional technical documentation:

- `docs/ARCHITECTURE.md` — Backend and database architecture.
- `docs/DATASET_ANALYSIS.md` — Competition dataset analysis.
- `docs/MCP_GUIDE.md` — MCP server and client integration.

---

## 🔮 Future Improvements

Potential extensions include:

- Complete payment gateway integration.
- - Expand production monitoring and performance optimization.
- Enhanced live order tracking.
- Additional AI-powered recommendations.
- Further frontend improvements.

---

## 👨‍💻 Project

**Twiggy Genie**

An AI-powered food ordering platform demonstrating how conversational AI and the Model Context Protocol can connect AI assistants with application services.

**Built with Python, FastAPI, React, PostgreSQL, Google Gemini and MCP.**