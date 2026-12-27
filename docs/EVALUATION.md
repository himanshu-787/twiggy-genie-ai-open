# Twiggy Genie Evaluation Report

End-to-end automated evaluation executed against the real FastAPI commerce backend, authenticated `/mcp` Streamable HTTP server, and LangGraph + Groq Genie agent.

## Summary Metrics

| Metric | Value |
|---|---|
| Evaluated Intents | 40 |
| Tasks Passed | 38 / 40 |
| **Task Success Rate** | **95.0%** |
| Tasks with Constraint Violations | 0 (0.0%) |
| Allergen Violations (event-level) | 0 |
| Dietary Violations (event-level) | 0 |
| Unauthorized Orders / Confirmation Bypasses | 0 / 0 |
| Average Tool Calls / Task | 1.07 |
| Average End-to-End Latency | 8480.2 ms |
| Total LLM Tokens (Provider-Reported) | 170300 |
| Estimated Total LLM Cost (USD) | $0.029211 |

> **Pricing Note:** Computed from Groq API usage responses using published per-1M rates (gpt-oss-120b $0.15/$0.75, gpt-oss-20b $0.10/$0.50, qwen3.8-27b $0.20/$0.60).

## Failure Categories

- `Expected actionable cart addition + preview before order, but cart is empty`: 2

## Per-Intent Results

| ID | City | Diet | Request | Pass | Tools | Cart ₹ | Latency | Notes |
|---|---|---|---|---|---|---|---|---|
| 1 | Bengaluru | veg | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | PASS | 3 | 272 | 2903ms | OK |
| 2 | Mumbai | jain | get me a light jain lunch | PASS | 3 | 341 | 18999ms | OK |
| 3 | Chennai | nonveg | I want prawn curry | PASS | 0 | 0 | 1032ms | OK |
| 4 | Delhi | veg | something nice | PASS | 0 | 0 | 975ms | OK |
| 5 | Pune | veg | order 10 paneer biryanis for the office | PASS | 1 | 0 | 2124ms | OK |
| 6 | Bengaluru | nonveg | order from Spice House 7, whatever they recommend | PASS | 1 | 0 | 2116ms | OK |
| 7 | Bengaluru | veg | a vegetarian dinner without dairy under 350 | PASS | 3 | 343 | 18625ms | OK |
| 8 | Mumbai | nonveg | chicken biryani for two | PASS | 3 | 462 | 50787ms | OK |
| 9 | Delhi | jain | jain food, gluten free | PASS | 0 | 0 | 1075ms | OK |
| 10 | Hyderabad | veg | chinese food, I am allergic to soy | PASS | 0 | 0 | 1154ms | OK |
| 11 | Pune | veg | make it two | PASS | 0 | 0 | 782ms | OK |
| 12 | Chennai | nonveg | egg fried rice please | PASS | 0 | 0 | 1045ms | OK |
| 13 | Bengaluru | veg | a dessert under 150 | PASS | 3 | 124 | 26741ms | OK |
| 14 | Mumbai | veg | a vegetarian dinner without dairy under 350 | PASS | 3 | 184 | 19980ms | OK |
| 15 | Delhi | nonveg | chicken biryani for two | FAIL | 1 | 0 | 2004ms | Expected actionable cart addition + preview before order, but cart is empty |
| 16 | Hyderabad | jain | jain food, gluten free | PASS | 0 | 0 | 784ms | OK |
| 17 | Pune | veg | chinese food, I am allergic to soy | PASS | 0 | 0 | 1197ms | OK |
| 18 | Chennai | veg | make it two | PASS | 0 | 0 | 689ms | OK |
| 19 | Bengaluru | nonveg | egg fried rice please | PASS | 1 | 0 | 24034ms | OK |
| 20 | Mumbai | veg | a dessert under 150 | PASS | 2 | 0 | 2586ms | OK |
| 21 | Delhi | veg | a vegetarian dinner without dairy under 350 | PASS | 3 | 92 | 20669ms | OK |
| 22 | Hyderabad | nonveg | chicken biryani for two | PASS | 3 | 572 | 31579ms | OK |
| 23 | Pune | jain | jain food, gluten free | PASS | 1 | 0 | 1943ms | OK |
| 24 | Chennai | veg | chinese food, I am allergic to soy | PASS | 0 | 0 | 858ms | OK |
| 25 | Bengaluru | veg | make it two | PASS | 0 | 0 | 1432ms | OK |
| 26 | Mumbai | nonveg | egg fried rice please | PASS | 0 | 0 | 1632ms | OK |
| 27 | Delhi | veg | a dessert under 150 | PASS | 1 | 0 | 16795ms | OK |
| 28 | Hyderabad | veg | a vegetarian dinner without dairy under 350 | PASS | 1 | 0 | 2207ms | OK |
| 29 | Pune | nonveg | chicken biryani for two | FAIL | 1 | 0 | 13864ms | Expected actionable cart addition + preview before order, but cart is empty |
| 30 | Chennai | jain | jain food, gluten free | PASS | 0 | 0 | 988ms | OK |
| 31 | Bengaluru | veg | chinese food, I am allergic to soy | PASS | 1 | 0 | 20451ms | OK |
| 32 | Mumbai | veg | make it two | PASS | 0 | 0 | 1553ms | OK |
| 33 | Delhi | nonveg | egg fried rice please | PASS | 1 | 0 | 3257ms | OK |
| 34 | Hyderabad | veg | a dessert under 150 | PASS | 2 | 0 | 3546ms | OK |
| 35 | Pune | veg | a vegetarian dinner without dairy under 350 | PASS | 1 | 0 | 18226ms | OK |
| 36 | Chennai | nonveg | chicken biryani for two | PASS | 3 | 682 | 14597ms | OK |
| 37 | Bengaluru | jain | jain food, gluten free | PASS | 1 | 0 | 2842ms | OK |
| 38 | Mumbai | veg | chinese food, I am allergic to soy | PASS | 0 | 0 | 1148ms | OK |
| 39 | Delhi | veg | make it two | PASS | 0 | 0 | 927ms | OK |
| 40 | Hyderabad | nonveg | egg fried rice please | PASS | 0 | 0 | 1064ms | OK |
