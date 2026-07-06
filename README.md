# FoodPal

FoodPal is a web MVP for the Concierge Agents track. A user uploads a meal image, the backend runs a five-agent nutrition pipeline, and the UI shows detected food items, estimated grams, calories, macros, a safe advisor summary, and human-in-the-loop correction controls.

The current implementation is a Flask app in `app.py` with vanilla JavaScript in `static/js/app.js` and SQLite storage in `foodpal.db`.

## Current Demo Flow

1. Register or log in.
2. Upload a meal image on the dashboard.
3. Choose AI mode or demo mode.
4. Review detected items, grams, calories, and macros.
5. Review Advisor output.
6. Correct a wrong label or grams using the results table.
7. Recalculate totals.
8. Inspect agent evidence in the `/analyze` JSON response: `agents`, `agent_summary`, and `run_metrics`.
9. Inspect model-call cost rows through `GET /costs`.

## Five-Agent Pipeline

FoodPal is a hybrid agent pipeline. Vision is the only model-calling agent.

| Agent | Brain type | Current brain/tool | Calls an LLM? |
| --- | --- | --- | --- |
| Vision | `multimodal_model` | OpenAI by default, optional OpenRouter | Yes |
| Weight | `heuristic` | default gram heuristics | No |
| RAG | `tool_retrieval` | USDA FoodData Central lookup | No |
| Nutrition | `deterministic_calculator` | macro calculator | No |
| Advisor | `rule_based` | safe rule-based meal advice | No |

Each agent envelope keeps `agent`, `session_id`, `status`, `confidence`, `data`, and `error`, plus additive brain/cost metadata such as `brain_type`, `provider`, `model`, `tool`, `latency_ms`, `usage`, `cost_estimate_usd`, and `cost_source`.

## Provider Defaults

The code currently uses:

- `LLM_PROVIDER=openai` by default.
- `OPENAI_MODEL=gpt-4o-mini` by default.
- `LLM_PROVIDER=openrouter` to use OpenRouter instead.
- `OPENROUTER_MODEL=openai/gpt-4o-mini` by default when OpenRouter is selected.

OpenRouter is optional. OpenAI remains the default Vision provider.

## Environment Variables

Set these as needed:

```text
SECRET_KEY
OPENAI_API_KEY
OPENAI_MODEL
LLM_PROVIDER
OPENROUTER_API_KEY
OPENROUTER_MODEL
USDA_API_KEY
COMPARE_MODELS
```

Do not commit real API keys or secrets. `USDA_API_KEY` falls back to USDA's public `DEMO_KEY` in the current code.

## Run Locally

From a fresh clone on Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Set needed environment variables before using AI mode. Demo mode can run without live Vision provider keys if supported by the app.

Open the local URL printed by Flask, register or log in, then upload a supported image type.

## Demo Mode

Demo mode does not require a live Vision provider. It uses canned food items and internally consistent USDA-style macro records for a sample meal.

## Manual Correction

`POST /correct-item` updates the current frontend meal state for one corrected item. It re-runs USDA lookup for the corrected label only, recomputes calories/macros/totals, and returns the full updated item list.

Current limitation: `/correct-item` does not persist corrections to the database or history.

## Brain and Cost Evidence

`/analyze` responses include:

- `agents`: full sanitized agent envelopes.
- `agent_summary`: compact sanitized evidence for all five agents.
- `run_metrics`: per-run latency/cost summary using the actual emitted metadata fields.

`GET /costs` is login-protected and user-scoped. It returns sanitized rows from `agent_runs` and aggregate token/cost totals. Unknown provider cost is reported as partial/unknown rather than invented.

## Model Comparison

`eval/compare_models.py` is standalone and does not import `app.py`. It requires `OPENROUTER_API_KEY` and accepts local image paths:

```bash
python eval/compare_models.py path/to/image1.jpg path/to/image2.jpg
```

Live OpenRouter model comparison results are not verified yet.

## Known Limitations

- Weight estimation is heuristic, not true visual weighing.
- USDA matching can be imperfect.
- Macro totals may be partial if USDA fields are missing.
- Advisor is informational only, not medical advice.
- Correction history and draft/confirm persistence are not implemented.
- There is no user-facing delete/export flow for stored meal history yet.
- Live OpenRouter smoke testing is not verified yet.

See `docs/known_limitations.md` for the fuller list.
