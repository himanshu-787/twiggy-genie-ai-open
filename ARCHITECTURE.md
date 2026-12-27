# Twiggy Genie — System Architecture

## 1. High-Level Architecture Diagram

```mermaid
flowchart TB
    subgraph Clients["Client Surfaces"]
        UI["Next.js Web App (Genie Chat, Cart, Tracker)"]
        EXT["External MCP Clients (Cursor, Claude Desktop, MCP Inspector, Automated Evaluator)"]
    end

    subgraph Backend["FastAPI + Official MCP Server (Python 3.11)"]
        AUTH["Auth & Eval Token API (/api/auth/*, /api/eval/token)"]
        REST["Commerce REST API (/api/restaurants, /api/cart, /api/orders)"]
        CHAT["Genie Chat SSE Endpoint (/api/chat, /api/chat/sync)"]
        MCP["Official MCPServer Streamable HTTP (/mcp)"]
        BRIDGE["MCPClientBridge (streamable_http_client over ASGI + Bearer Token)"]
        AGENT["LangGraph Genie Agent (plan -> reason -> tool -> ensure_preview)"]
        POLICY["Deterministic PolicyEngine (Diet, Allergen, Budget, Open Status, Injection Guard)"]
        SERVICES["Single-Source Commerce Services (Catalog, ETA, Cart, Orders)"]
        SIM["Order Lifecycle Simulator (PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED)"]
    end

    DB[("PostgreSQL (Neon) / SQLite")]

    UI -->|HTTPS JSON + SSE + Bearer| AUTH
    UI -->|HTTPS JSON + SSE + Bearer| REST
    UI -->|HTTPS SSE + Bearer| CHAT
    EXT -->|Streamable HTTP + Bearer| MCP

    CHAT --> AGENT
    AGENT -->|Official MCP Protocol| BRIDGE
    BRIDGE -->|ASGI Streamable HTTP| MCP

    MCP --> SERVICES
    REST --> SERVICES
    SERVICES --> POLICY
    SERVICES --> DB
    AUTH --> DB
    SIM --> DB
```

---

## 2. Core Architectural Principles

1. **Single Source of Truth (`backend/app/services/`)**:
   Both the REST Commerce API (`/api/restaurants`, `/api/cart`, `/api/orders`) and the MCP server (`/mcp`) invoke the exact same service layer (`catalog_service.py`, `cart_service.py`, `order_service.py`) and the same `PolicyEngine`.
2. **Real MCP Dogfooding (`backend/app/mcp/client_bridge.py`)**:
   Genie does not bypass the MCP server via direct function shortcuts. `MCPClientBridge` opens a genuine `mcp.ClientSession` over `streamable_http_client` targeting the ASGI MCP app with the authenticated user's Bearer token. Every Genie tool call goes through the exact same `TwiggyTokenVerifier`, Pydantic schemas, and server-side policy gates as an external client.
3. **Zero Trust in LLM-Enforced Safety (`backend/app/policies/safety.py`)**:
   The LLM selects tools and extracts natural-language preferences, but server-side Python code enforces all safety invariants (`veg`, `jain`, `eggetarian`, `nonveg`, normalized allergen checking, missing-metadata rejection, closed-restaurant rejection, default budget enforcement, and ₹2,000+ secondary confirmation).

---

## 3. Database Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--|| user_profiles : has
    users ||--o{ auth_tokens : owns
    users ||--o{ carts : owns
    users ||--o{ orders : places
    users ||--o{ conversations : owns

    restaurants ||--o{ dishes : serves
    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : referenced_by

    carts ||--o{ order_confirmations : snapshot_of
    orders ||--|| order_confirmations : consumes
    orders ||--o{ order_items : contains
    orders ||--o{ order_events : logs
    conversations ||--o{ messages : contains
```

### Key Schema Invariants
- **Strict User Scoping**: `carts`, `orders`, `order_confirmations`, `conversations`, and `user_profiles` all have foreign keys to `users.id`. No MCP tool or REST endpoint accepts `user_id` from client input or LLM arguments.
- **Token Hygiene**: Raw bearer tokens (`twg_<random>`) are never stored in the database; only their `SHA-256` digest is stored in `auth_tokens.token_hash`.
- **Immutable Order Snapshots**: `order_items` snapshots dish name, veg type, Jain flag, allergens, unit price, and quantity at placement time so later catalog edits never mutate historical receipts.
- **Cart Optimistic Versioning**: `carts.version` increments on every add/set/remove/clear operation, automatically setting `invalidated_at` on unused `order_confirmations`.

---

## 4. Request & Confirmation Lifecycle

```mermaid
sequenceDiagram
    participant U as User / Browser
    participant G as Genie LangGraph Agent
    participant M as /mcp (MCPServer + PolicyEngine)
    participant DB as PostgreSQL / SQLite

    U->>G: "Order spicy veg under ₹300, no peanuts"
    G->>M: search_restaurants(city, diet, budget, spice_min)
    M-->>G: Safe restaurants + dishes (descriptions tagged untrusted)
    G->>M: add_to_cart(dish_id, quantity=1)
    M->>M: PolicyEngine validates open, diet, allergens, budget
    M->>DB: Insert CartItem & increment cart.version
    M-->>G: Updated CartOut
    G->>M: preview_order()
    M->>DB: Store OrderConfirmation (conf_..., cart_version, TTL=300s)
    M-->>G: Preview summary + confirmation_id
    G-->>U: Full cart breakdown + "Reply yes to place order"

    Note over G: place_order is omitted from LLM tools until explicit YES

    U->>G: "yes"
    G->>M: place_order(confirmation_id)
    M->>DB: Atomic UPDATE order_confirmations SET used_at=NOW WHERE unused & unexpired & cart_version matches
    M->>DB: Create Order (PLACED) + OrderItems + OrderEvent
    M-->>G: Confirmed OrderOut
    G-->>U: Order placed confirmation + live tracking
```

---

## 5. Cart, Confirmation, and Order State Machines

```mermaid
stateDiagram-v2
    [*] --> DISCOVERY
    DISCOVERY --> CART_BUILDING : add_to_cart succeeds
    CART_BUILDING --> AWAITING_CONFIRMATION : preview_order (total <= 2000)
    CART_BUILDING --> AWAITING_HIGH_VALUE_CONFIRMATION : preview_order (total > 2000)
    AWAITING_CONFIRMATION --> CART_BUILDING : cart modified (version++, preview invalidated)
    AWAITING_HIGH_VALUE_CONFIRMATION --> CART_BUILDING : cart modified (version++, preview invalidated)
    AWAITING_CONFIRMATION --> ORDERED : user explicit YES -> place_order
    AWAITING_HIGH_VALUE_CONFIRMATION --> ORDERED : user explicit 2nd YES -> place_order(high_value_confirmed=true)
```

### Order Lifecycle State Machine
```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED : simulator (+12s)
    ACCEPTED --> PREPARING : simulator (+24s)
    PREPARING --> OUT_FOR_DELIVERY : simulator (+36s)
    OUT_FOR_DELIVERY --> DELIVERED : simulator (+48s)
    PLACED --> CANCELLED : user cancel_order
    ACCEPTED --> CANCELLED : user cancel_order
    PREPARING --> CANCELLED : user cancel_order
```
- Valid transitions are enforced by `VALID_TRANSITIONS` in `backend/app/services/order_service.py`. Cancelled orders can never transition to `DELIVERED`, and orders already `OUT_FOR_DELIVERY` or `DELIVERED` cannot be cancelled.

---

## 6. Security Boundaries & Prompt Injection Defense

1. **Untrusted Data Framing**: Restaurant descriptions (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) are enclosed inside `<untrusted_tool_data_only>` tags and scrubbed for imperative override directives (`sanitize_untrusted_text`) before entering the LLM context.
2. **Stage-Gated Tool Exposure (IPIGuard pattern)**: `place_order` is absent from the tool array sent to the LLM during discovery, browsing, and cart-building turns. Only `is_explicit_order_confirmation()` (requiring an active preview matching the current `cart.version`, affirmative reply without modification keywords, and secondary acknowledgment if `total > ₹2,000`) unlocks `place_order`.
3. **Delivery ETA Model (Deterministic Transparency)**:
   `ETA = dish_prep_minutes + max(4, round(haversine_km * 2.5 + 3))` (assumes ~24 km/h urban courier travel plus 3-minute restaurant handoff; explicitly labeled as a deterministic distance-based model, never live traffic).

---

## 7. Trade-offs

| Decision | Chosen Approach | Alternative Rejected | Rationale |
|---|---|---|---|
| **Backend + MCP Co-location** | Single FastAPI app mounting `MCPServer` at `/mcp` | Separate Node/Python MCP microservice | Eliminates cross-service drift; guarantees Commerce API and MCP share identical `PolicyEngine` and DB transactions. |
| **Genie -> MCP Bridge** | `MCPClientBridge` over ASGI `streamable_http_client` | Direct Python service calls inside agent | Proves Genie uses the exact same MCP contracts and auth layer as external clients without single-worker localhost deadlocks. |
| **Stateless Streamable HTTP** | `stateless_http=True` backed by DB state | In-memory MCP session cache | Scales across restarts and horizontal workers cleanly while preserving full MCP Streamable HTTP compatibility. |
| **Zero Launch Fees** | `delivery_fee=0, platform_fee=0` | Flat ₹30–₹50 fee | Prevents surprise total inflation that would reject ₹148 desserts on a strict ₹150 budget test. |
| **Order Simulator** | Background asyncio loop + lazy read catch-up | Pure background thread only | Ensures order statuses progress deterministically even if requests arrive across worker restarts. |
