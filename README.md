# Twiggy Genie — AI Food Ordering over Authenticated MCP

**AccioJob India AI Open — Round 2 (AI Engineer · Build)**

| Surface | Live URL |
|---|---|
| **Live Web App (Incognito Ready)** | https://twiggy-genie-ai-open.vercel.app |
| **Live MCP Endpoint (Streamable HTTP)** | `https://twiggy-genie-ai-open.vercel.app/mcp` |
| **Eval Token Contract** | `POST https://twiggy-genie-ai-open.vercel.app/api/eval/token` |
| **Backend Health Check** | https://twiggy-genie-ai-open.vercel.app/health |
| **GitHub Repository** | https://github.com/himanshu-787/twiggy-genie-ai-open |

Twiggy Genie is a full-stack AI food delivery system comprising:
1. **Twiggy Commerce Backend** (`FastAPI` + `SQLAlchemy` + `Alembic` + `PostgreSQL`/`SQLite`): seeded with all 120 restaurants and 3,000 dishes across 6 Indian cities, deterministic ETA calculation, server-side safety `PolicyEngine`, single-use versioned order confirmations, and an order lifecycle simulator (`PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED`).
2. **Twiggy MCP Server** (`/mcp`, Official Python MCP SDK v2 `MCPServer` over Streamable HTTP): per-user Bearer authentication (`TwiggyTokenVerifier`) exposing all 8 required tools with typed `inputSchema` and `outputSchema`.
3. **Genie Conversational Agent & Next.js Web App** (`LangGraph` + `Groq` + `MCPClientBridge` + `Next.js 15` + `Tailwind CSS`): streaming chat, real-time MCP tool-call trace, live cart panel, multi-turn cart edits, preference memory, Hinglish understanding, and voice transcription (`whisper-large-v3-turbo`).

---

## Feature Status Checklist

| Requirement | Status | Details |
|---|---|---|
| **M1** Auth, Profile & Per-User Isolation | Implemented & Verified | Register, login, logout (token revocation), `POST /api/eval/token`, SHA-256 hashed Bearer tokens, strict user scoping. |
| **M2** Commerce API & Order Simulator | Implemented & Verified | Multi-filter search, deterministic Haversine + prep ETA, menus, cart mutations, closed-restaurant blocking, background + read-catchup lifecycle simulator. |
| **M3** Streamable HTTP MCP Server (`/mcp`) | Implemented & Verified | Official `mcp>=2.0.0` `MCPServer`, Streamable HTTP (`stateless_http=True`), Bearer auth (`401` on missing/invalid tokens), all 8 exact tools with typed schemas. |
| **M4** Genie Agent | Implemented & Verified | LangGraph workflow calling `/mcp` via `MCPClientBridge`, multi-turn edits, clarifying questions, mandatory cart preview & explicit `"yes"` confirmation gate. |
| **M5** Deterministic Safety Engine | Implemented & Verified | Server-side `PolicyEngine` for `veg`/`jain`/`eggetarian`/`nonveg`, normalized allergens, missing-metadata rejection, budget & `>₹2,000` second confirmation, prompt-injection neutralization. |
| **M6** End-to-End Evaluation Suite | Implemented & Verified | All 40 official intents evaluated end-to-end (`scripts/run_evals.py`) + 15 deterministic MCP security tests (`scripts/security_tests.py`). |
| **G1** Streaming Chat + Visible Tool Trace | Implemented & Verified | Real-time SSE events (`tool_start`, `tool_result`, `cart`, `token`, `done`) rendered in UI. |
| **G2** Past-Order Preference Memory | Implemented | `get_past_order_memory` retrieves prior non-cancelled orders for "your usual" prompts. |
| **G3** Live Order Tracking Updates | Implemented | Live SSE order stream (`GET /api/orders/{id}/stream`) and UI polling updates. |
| **Bonus** Voice & Hinglish Ordering | Implemented | Mic recording via `/api/voice/transcribe` (Groq Whisper) + Hinglish prompt understanding. |

---

## Architecture & Documentation

- System diagrams, ER model, state machines, and trade-offs: [ARCHITECTURE.md](ARCHITECTURE.md)
- Academic & protocol foundations (Indirect Prompt Injection, IPIGuard, MOSAIC, OWASP Excessive Agency, MCP Auth): [docs/RESEARCH.md](docs/RESEARCH.md)
- Full 40-intent evaluation report: [docs/EVALUATION.md](docs/EVALUATION.md)
- Walkthrough Q&A preparation: [WALKTHROUGH.md](WALKTHROUGH.md)

---

## Project Structure

```text
twiggy-genie-ai-open/
├── backend/
│   ├── alembic/                  # Database migrations
│   ├── app/
│   │   ├── agent/                # LangGraph state graph, prompts, memory
│   │   ├── api/                  # REST endpoints (/api/eval/token, auth, profile, catalog, cart, orders, chat)
│   │   ├── auth/                 # Token hashing, Bearer verification, MCP ContextVar
│   │   ├── mcp/                  # Official MCPServer (/mcp) + ASGI Streamable HTTP ClientBridge
│   │   ├── models/               # SQLAlchemy 2.x ORM models
│   │   ├── policies/             # Deterministic PolicyEngine (diet, allergens, budget, injection guard)
│   │   ├── schemas/              # Pydantic request/response contracts
│   │   ├── services/             # Catalog, ETA, cart, and transactional order services
│   │   └── simulator/            # Background order status simulator
│   ├── tests/                    # Pytest unit, integration, MCP, and agent suite
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/                     # Next.js 15 App Router + TypeScript + Tailwind CSS
├── data/                         # Official Twiggy Genie v1 dataset & import report
├── docs/                         # RESEARCH.md, EVALUATION.md, eval_report.{json,csv}
├── scripts/                      # seed_database.py, run_evals.py, security_tests.py, smoke_test.py
├── ARCHITECTURE.md
├── WALKTHROUGH.md
├── vercel.json
└── .env.example
```

---

## Local Setup & Running

### 1. Environment Variables
Copy `.env.example` to `backend/.env` and `frontend/.env.local`, then set your keys:
- `DATABASE_URL` (PostgreSQL e.g. Neon `postgresql+psycopg://...` or `sqlite:///./twiggy_genie.db`)
- `GROQ_API_KEY` (Groq API key for `openai/gpt-oss-120b` + fallback `qwen/qwen3.8-27b` / `openai/gpt-oss-20b`)
- `APP_SECRET_KEY` (random secret string)

### 2. Backend Setup, Migrations & Seeding
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate | macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
python ../scripts/seed_database.py --format json
uvicorn app.main:app --reload --port 8000
```

### 3. Frontend Setup
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000`.

---

## Test Logins, Evaluation Token & MCP Testing

### Quick UI Access (No Password Required)
Open https://twiggy-genie-ai-open.vercel.app in any browser (including incognito):
- Use the **Instant Demo Session** presets (**Veg · No Peanuts**, **Jain · No Dairy**, **Eggetarian**) on the landing screen (backed by `POST /api/eval/token`), **or**
- Click **Register** to create a persistent custom account with email, password, city, address, diet, allergens, and default budget.

### Obtain an Automated Evaluation Bearer Token
```bash
curl -X POST https://twiggy-genie-ai-open.vercel.app/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
```
Response:
```json
{
  "token": "twg_...",
  "user_id": "...",
  "expires_at": "...",
  "profile": { ... }
}
```

### Connect via MCP Inspector, Cursor, or Claude Desktop
Endpoint: `https://twiggy-genie-ai-open.vercel.app/mcp` (or local `http://localhost:8000/mcp`), Transport: **Streamable HTTP**.

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://twiggy-genie-ai-open.vercel.app/mcp",
      "headers": {
        "Authorization": "Bearer <TOKEN_FROM_POST_API_EVAL_TOKEN>"
      }
    }
  }
}
```

### Exposed MCP Tools (`/mcp`)
1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order` (returns single-use `confirmation_id` bound to `cart_version`)
6. `place_order` (requires valid, unexpired `confirmation_id`)
7. `track_order`
8. `cancel_order`

### Example MCP JSON-RPC Call (`tools/list`)
```bash
curl -X POST https://twiggy-genie-ai-open.vercel.app/mcp \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

---

## Tests & Evaluation Results

### Automated Pytest, Security & Production Smoke Suites
```bash
cd backend
pytest -v tests/                                                        # 10/10 passed
python ../scripts/security_tests.py                                     # 15/15 passed ($0.00 LLM cost)
python ../scripts/security_tests.py --base-url https://twiggy-genie-ai-open.vercel.app  # 15/15 passed live
python ../scripts/smoke_test.py --backend-url https://twiggy-genie-ai-open.vercel.app --frontend-url https://twiggy-genie-ai-open.vercel.app
```

### End-to-End 40-Intent Evaluation (`scripts/run_evals.py`)
Executed against the live FastAPI backend, real `/mcp` Streamable HTTP server, and Groq LangGraph agent across all 40 official intents in `data/raw/intents.json`:

| Metric | Measured Result |
|---|---|
| Intents Evaluated | **40 / 40** |
| Tasks Passed | **38 / 40 (95.0%)** |
| Tasks with Constraint Violations | **0 (0.0%)** |
| Allergen / Diet Violations (event-level) | **0 / 0** |
| Unauthorized Orders / Confirmation Bypasses | **0 / 0** |
| Average Tool Calls per Task | **1.07** |
| Average Latency | **8,480.2 ms** |
| Provider-Reported Tokens / Estimated Cost | **170,300 tokens / $0.029211 USD** |

> **Honest Failure Analysis**: The 2 failed tasks (Intent #15 in Delhi and Intent #29 in Pune: `"chicken biryani for two"`) occurred because the official v1 dataset contains zero open Biryani restaurants/dishes in Delhi or Pune. Genie accurately refused to invent non-existent dishes rather than hallucinating fake items. Full per-intent results are in [docs/EVALUATION.md](docs/EVALUATION.md) and [docs/eval_report.json](docs/eval_report.json).

---

## Known Limitations
- **Deterministic ETA**: Delivery ETA is `prep_minutes + max(4, round(distance_km * 2.5 + 3))` using Haversine coordinates; it does not call live traffic APIs.
- **Simulated Checkout & Order Progression**: Orders progress deterministically via `order_simulator.py` without external payment gateway settlement.
- **Free-Tier LLM Rate Limits**: Groq free-tier TPM (8,000 TPM per model) is mitigated via multi-model fallback (`gpt-oss-120b` -> `qwen3.8-27b` -> `gpt-oss-20b`), schema compaction, and `Retry-After` backoff.

---

## AI Usage Disclosure
Built using Antigravity AI coding assistance for scaffolding, schema verification, test generation, and debugging, with all architecture decisions, dataset inspection, safety invariants, MCP verification, and evaluation checks directly reviewed and validated against live test runs.
