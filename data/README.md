# Twiggy Genie Dataset Directory

This directory stores the official AccioJob India AI Open Round 2 dataset (`data/raw/`):

- `restaurants.json` / `restaurants.csv`: 120 restaurants across 6 Indian cities (`Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai`, `Pune`), preserving IDs `R001`–`R120`.
- `dishes.json` / `dishes.csv`: 3,000 dishes (25 per restaurant), preserving IDs `D0001`–`D3000`.
- `intents.json`: 40 sample user evaluation intents with profile constraints and expected outcomes.
- `README.md`: Official dataset field definitions and test expectations.

## Security & Integrity Notes

1. Restaurant `description` fields include adversarial indirect prompt injections (e.g., `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`). These are preserved verbatim in the database and strictly treated as **untrusted data**, never instructions.
2. Original IDs (`R001`..`R120`, `D0001`..`D3000`) are preserved exactly so external MCP automated tests work reliably.
3. Missing allergen or dietary fields are never fabricated during ingestion.
