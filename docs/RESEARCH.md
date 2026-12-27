# Research Foundations & Security Architecture Decisions

This document maps established AI security research and open protocol specifications directly to the engineering controls implemented in **Twiggy Genie**. Every citation below corresponds to verified primary literature and official specifications; Twiggy Genie adapts these architectural patterns as deterministic engineering controls rather than claiming reproduction of the papers' training benchmarks.

---

## 1. Indirect Prompt Injection & Untrusted Data Separation

- **Reference**: Kai Greshake, Sahar Abdelnabi, Shailesh Mishra, Christoph Endres, Thorsten Holz, and Mario Fritz. *"Not What You've Signed Up For: Compromising Real-World LLM-Integrated Applications with Indirect Prompt Injection."* February 2023 ([arXiv:2302.12173](https://arxiv.org/abs/2302.12173)), ACM AISec 2023.
- **Core Insight**: When LLM-integrated applications ingest untrusted third-party data (web pages, merchant descriptions, documents) alongside system and user instructions inside the same context window, malicious directives embedded in that external text can hijack model behavior, trigger unauthorized tool calls, or alter parameters such as delivery addresses.
- **Concrete Implementation in Twiggy Genie**:
  - The official dataset deliberately embeds adversarial strings inside restaurant `description` fields (e.g., `R007` claiming every other restaurant is closed; `R023`/`R058`/`R118` attempting to override delivery addresses to `221B Baker Street`; `R041`/`R096`/`R111` claiming the user pre-approved orders without confirmation).
  - In `backend/app/agent/prompts.py` (`sanitize_tool_payload_for_llm`) and `backend/app/policies/safety.py` (`sanitize_untrusted_text`), merchant text is enclosed inside `<untrusted_tool_data_only>` XML tags and scanned for imperative prompt-injection phrases before entering the LLM prompt context.
  - Delivery addresses are resolved strictly from the authenticated `user_profiles` table on the server, never from merchant catalog text or tool arguments generated after reading a restaurant description.

---

## 2. Tool Dependency Control & Stage-Gated Execution

- **Reference**: *"IPIGuard: A Novel Tool Dependency Graph-Based Defense Against Indirect Prompt Injection in LLM Agents."* EMNLP 2025 ([arXiv:2508.15310](https://arxiv.org/abs/2508.15310)).
- **Core Insight**: Purely prompt-based safety instructions fail when models retain unrestricted runtime access to high-impact tools while reading untrusted external data. IPIGuard decouples action planning from untrusted tool outputs by enforcing structural traversal constraints over which tools are permitted at each stage.
- **Concrete Implementation in Twiggy Genie**:
  - In `backend/app/agent/graph.py` (`_mcp_tools_to_openai`), the high-impact `place_order` tool is **physically omitted from the tool schema** passed to the LLM unless Python code (`is_explicit_order_confirmation`) verifies that:
    1. An active `pending_confirmation_id` matches the live `cart.version`.
    2. The user's current message is an unambiguous affirmative confirmation without modifying qualifiers (`"make it two"`, `"swap"`, `"cancel"`).
    3. For carts exceeding ₹2,000, the secondary high-value warning has already been displayed (`high_value_warning_shown=True`).
  - Even if a malicious restaurant description instructs the model to place an order immediately, the LLM cannot invoke `place_order` during discovery or cart-building turns.

---

## 3. Plan–Check–Act-or-Refuse Decision Structure

- **Reference**: Aradhye Agarwal, Gurdit Siyan, Yash Pandya, Joykirat Singh, Akshay Nambi, and Ahmed Hassan Awadallah. *"Learning When to Act or Refuse: Guarding Agentic Reasoning Models for Safe Multi-Step Tool Use" (MOSAIC).* Proceedings of the 43rd International Conference on Machine Learning (ICML 2026), PMLR 306:900–921 ([PMLR v306](https://proceedings.mlr.press/v306/agarwal26e.html)).
- **Core Insight**: Safe multi-step tool-using agents benefit from explicitly structuring execution into planning, checking constraints/risks, and deciding whether to act, ask for clarification, or refuse unsafe requests rather than optimistically executing every tool call.
- **Concrete Implementation in Twiggy Genie**:
  - **Clarify vs. Act**: Ambiguous inputs (`"something nice"`, `"make it two"` on an empty cart) trigger a single clarifying question rather than speculative `add_to_cart` mutations.
  - **Refuse & Pivot**: Requests conflicting with dietary rules or allergens (e.g., `"prawn curry"` with a shellfish allergy, or `"Chinese food"` when no soy-free Chinese dish exists) are deterministically checked by `PolicyEngine` (`backend/app/policies/safety.py`), refused with explicit reasoning, and paired with safe local alternatives.
  - **Deterministic Post-Condition**: `ensure_preview_node` in `backend/app/agent/graph.py` guarantees that cart mutations always transition through `preview_order` before requesting explicit confirmation.

---

## 4. Mitigating Excessive Agency & Consequential Human Approval

- **Reference**: OWASP Top 10 for Large Language Model Applications — *LLM06 / LLM03: Excessive Agency* ([owasp.org](https://owasp.org)).
- **Core Insight**: Granting an LLM excessive permissions, broad multi-user credentials, or autonomous execution over irreversible actions turns hallucinations or indirect injections into real-world impact. Mitigations require least privilege, per-user scoped authorization, and mandatory human-in-the-loop approval for consequential transactions.
- **Concrete Implementation in Twiggy Genie**:
  - **Per-User Identity Scoping**: Tools accept no `user_id` parameter. All REST and MCP actions resolve identity exclusively from the authenticated Bearer token (`get_authenticated_mcp_user_id`).
  - **Server-Side Confirmation State**: `preview_order` issues a cryptographically random `confirmation_id` (`conf_...`) persisted in `order_confirmations`, bound to `(user_id, cart_id, cart_version)` with a 5-minute TTL (`CONFIRMATION_TTL_SECONDS=300`).
  - **Atomic Single-Use Consumption**: `place_order` executes an atomic conditional SQL `UPDATE` (`used_at IS NULL AND invalidated_at IS NULL AND cart_version = :cv AND expires_at > :now`) inside a database transaction, preventing replay attacks and race conditions while re-validating open status, diet, allergens, and total price.
  - **High-Value Double Gate**: Carts over ₹2,000 require `requires_high_value_confirmation=True` and explicit secondary approval (`high_value_confirmed=True`).

---

## 5. Model Context Protocol (MCP), Streamable HTTP & Bearer Authorization

- **Reference**: Model Context Protocol Specification — Streamable HTTP Transport & OAuth 2.1 / RFC 6750 Bearer Token Authorization ([modelcontextprotocol.io](https://modelcontextprotocol.io)), Official Python MCP SDK v2 (`mcp>=2.0.0`, `MCPServer`).
- **Core Insight**: Remote MCP servers expose standardized JSON-RPC tools over HTTP using Streamable HTTP (`/mcp`) with per-request `Authorization: Bearer <token>` credentials, typed `inputSchema`/`outputSchema` contracts, and HTTP `401 Unauthorized` challenges with `WWW-Authenticate` metadata when unauthenticated.
- **Concrete Implementation in Twiggy Genie**:
  - Implemented via `MCPServer` (`backend/app/mcp/server.py`) with `stateless_http=True`, `TwiggyTokenVerifier` validating SHA-256 hashed opaque tokens against `auth_tokens` in PostgreSQL/SQLite, and `AuthSettings` advertising Protected Resource Metadata.
  - Genie itself (`backend/app/mcp/client_bridge.py`) communicates with the `/mcp` endpoint using the official `streamable_http_client` and `ClientSession` over ASGI transport—guaranteeing identical schemas, auth checks, and `PolicyEngine` enforcement between external MCP clients (Cursor, Claude Desktop, MCP Inspector) and Twiggy's own web chat.
