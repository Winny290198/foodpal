# Architecture

FoodPal is currently a single Flask MVP with a browser UI and a backend orchestrator in `app.py`.

```text
Browser UI
  |
  | upload image, edit labels/grams
  v
Flask routes
  |
  | /analyze, /correct-item, /recalculate, /history, /costs
  v
FoodPal orchestrator
  |
  | Vision -> Weight -> RAG -> Nutrition -> Advisor
  v
USDA lookup, macro math, advisor output, run_metrics, agent_runs
```

## Main Parts

- Frontend: Jinja templates plus `static/js/app.js`.
- Backend: Flask app in `app.py`.
- Database: SQLite file `foodpal.db`.
- Upload storage: local `static/uploads`.
- Nutrition source: USDA FoodData Central for active MVP nutrition lookup.
- Model provider: OpenAI by default for Vision, optional OpenRouter when `LLM_PROVIDER=openrouter`.

## Request Flow

1. User uploads an image to `POST /analyze`.
2. The backend saves the image under `static/uploads`.
3. The orchestrator creates a `session_id`.
4. Vision identifies food labels.
5. Weight assigns heuristic grams.
6. RAG retrieves USDA records for labels.
7. Nutrition computes calories and macros from grams times per-100g fields.
8. Advisor returns rule-based, informational guidance.
9. The response includes `items`, `totals`, `advisor`, `agents`, `agent_summary`, and `run_metrics`.
10. The meal result is saved to `analyses`.
11. Vision model-call metadata is logged best-effort to `agent_runs`.

## Correction Flow

`POST /correct-item` is separate from `/analyze`. It accepts the current meal state, one corrected label/grams pair, reruns USDA lookup for that corrected label only, and recomputes item and meal totals.

Current limitation: correction is not persisted to history or a corrections table.

## Cost Evidence

`GET /costs` is login-protected and filters rows by the current session user's `user_id`. It can optionally filter by `session_id`.

