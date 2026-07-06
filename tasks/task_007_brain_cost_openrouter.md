# Task 007 — Brain Metadata + Cost Logging + OpenRouter Model Comparison

## Relationship to the rest of the task set

This task follows the completed FoodPal pipeline:

```text
005a → Orchestrator + Vision
005b → Weight + RAG + Nutrition + USDA Macros
005c → Advisor Agent
006  → Manual Correction
007  → Brain Metadata + Cost Logging + OpenRouter Model Comparison
```

Task 007 adds the evidence behind the agent story:

- what each agent's brain is
- which model or tool each agent used
- token/cost evidence for model calls
- per-session cost visibility
- a small model comparison script

This task does **not** require every agent to call an LLM.

FoodPal uses a hybrid agent architecture:

```text
Vision Agent    → multimodal model brain
Weight Agent    → heuristic brain
RAG Agent       → USDA tool / retrieval brain
Nutrition Agent → deterministic calculator brain
Advisor Agent   → rule-based safety brain
```

## Goal

Add observability and model-routing evidence without breaking the existing app:

1. Add brain metadata to all five agent envelopes.
2. Add optional OpenRouter routing for the Vision model call.
3. Keep the existing OpenAI path available as the default/fallback.
4. Log model-call tokens/cost to an `agent_runs` table.
5. Add a user-scoped `GET /costs` endpoint.
6. Add `eval/compare_models.py` for comparing OpenRouter models on sample images.

## Branch

Work on:

```text
ai/cost-logging
```

Do not commit directly to the default branch (`main` or `master`).

## Human review required

This task adds:

- a new database table
- new environment variables
- a new endpoint
- a new eval script

Present the plan and wait for approval before editing.

## Scope

Allowed files:

- `app.py`
- `eval/compare_models.py`

Do not edit:

- templates
- `static/js/app.js`
- auth flow
- password hashing
- existing endpoint contracts
- existing manual correction behavior

Do not add runtime dependencies.

Use existing `requests`.

## Required changes

### 1. Add brain metadata to all five agent envelopes

Each agent envelope should keep the existing fields:

```text
agent
session_id
status
confidence
data
error
```

Add these fields where appropriate:

```text
brain_type
provider
model
tool
latency_ms
usage
cost_estimate_usd
cost_source
```

Suggested envelope shape:

```python
{
    "agent": "vision",
    "session_id": session_id,
    "status": "ok",
    "confidence": 0.87,
    "brain_type": "multimodal_model",
    "provider": "openai",
    "model": "gpt-4o-mini",
    "tool": None,
    "latency_ms": 1234,
    "usage": {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0
    },
    "cost_estimate_usd": None,
    "cost_source": "unknown",
    "data": {},
    "error": None
}
```

Do not remove or rename existing envelope fields.

### 2. Brain types

Use these brain types:

```text
vision    → multimodal_model
weight    → heuristic
rag       → tool_retrieval
nutrition → deterministic_calculator
advisor   → rule_based
```

Expected metadata:

```text
Vision:
brain_type = "multimodal_model"
provider = "openai" or "openrouter"
model = actual configured model
tool = None

Weight:
brain_type = "heuristic"
provider = None
model = None
tool = "heuristic_default"
cost_estimate_usd = 0.0
cost_source = "zero_cost"

RAG:
brain_type = "tool_retrieval"
provider = None
model = None
tool = "USDA FoodData Central"
cost_estimate_usd = 0.0
cost_source = "zero_cost"

Nutrition:
brain_type = "deterministic_calculator"
provider = None
model = None
tool = "macro_calculator"
cost_estimate_usd = 0.0
cost_source = "zero_cost"

Advisor:
brain_type = "rule_based"
provider = None
model = None
tool = "rule_based_advisor"
cost_estimate_usd = 0.0
cost_source = "zero_cost"
```

Do not make Weight, RAG, Nutrition, or Advisor call an LLM.

### 3. Cost logging rules

Add per-agent cost evidence, but do not fabricate exact costs.

Allowed values:

```text
cost_estimate_usd = 0.0
cost_estimate_usd = None
cost_estimate_usd = approximate numeric value only if safely derivable
```

Allowed cost sources:

```text
zero_cost
provider_usage
configured_estimate
unknown
```

Rules:

- Non-LLM agents use `cost_estimate_usd: 0.0` and `cost_source: "zero_cost"`.
- Vision Agent may use provider token usage if available.
- If exact provider cost is unavailable, use `None` and `cost_source: "unknown"`.
- Do not invent exact pricing.
- Do not hardcode current provider prices unless they are configurable through environment variables.

### 4. Add optional OpenRouter routing for Vision Agent

Add OpenRouter support for the existing Vision call.

Keep the existing OpenAI path available as the default/fallback.

Suggested environment variables:

```text
LLM_PROVIDER=openai | openrouter
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-4o-mini

OPENROUTER_API_KEY=...
OPENROUTER_MODEL=openai/gpt-4o-mini
```

Behavior:

- If `LLM_PROVIDER` is missing, default to the existing OpenAI path.
- If `LLM_PROVIDER=openai`, use the existing OpenAI path.
- If `LLM_PROVIDER=openrouter`, call OpenRouter's OpenAI-compatible chat completions endpoint:

```text
https://openrouter.ai/api/v1/chat/completions
```

- If OpenRouter is selected but `OPENROUTER_API_KEY` is missing, fail gracefully with a safe error.
- Do not remove the OpenAI path.
- Do not require OpenRouter for demo mode.
- Do not switch Weight, RAG, Nutrition, or Advisor to LLM calls.
- Do not expose API keys in responses, logs, errors, agents, summaries, or costs output.

### 5. Vision usage metadata

If the provider response includes usage data, capture it safely:

```python
"usage": {
    "prompt_tokens": ...,
    "completion_tokens": ...,
    "total_tokens": ...
}
```

If usage is unavailable, use:

```python
"usage": None
```

Do not include raw provider responses in agent envelopes.

### 6. Add `agent_runs` table

Add a SQLite table in `init_db()`:

```text
agent_runs
```

Suggested columns:

```text
id
user_id
session_id
meal_id
agent_name
provider
model
tokens_in
tokens_out
total_tokens
cost_usd
latency_ms
created_at
```

Rules:

- Use `CREATE TABLE IF NOT EXISTS`.
- `meal_id` may be nullable if no stable analysis/meal id is available at logging time.
- Do not change existing tables.
- Do not add migrations.
- Do not add database columns to existing tables.
- Do not require logging to succeed for `/analyze` to succeed.

### 7. Log one row per model call

For this task, `agent_runs` logs **model calls only**.

In the current pipeline, that usually means:

```text
Vision Agent model call
```

Non-LLM agents should still include brain/cost metadata in their envelopes, but do not need database rows.

Logging rules:

- Best-effort only.
- Logging failure must not break `/analyze`.
- Log only sanitized metadata.
- Do not log prompts.
- Do not log raw model responses.
- Do not log API keys.
- Do not log raw image data.

Suggested logged fields:

```text
user_id
session_id
meal_id
agent_name = "vision"
provider
model
tokens_in
tokens_out
total_tokens
cost_usd
latency_ms
created_at
```

### 8. Add `GET /costs`

Add:

```text
GET /costs
```

Requirements:

- Must use `@login_required`.
- Must filter by current `user_id`.
- May optionally accept:

```text
session_id
```

- Return per-session rows and totals.

Suggested response shape:

```json
{
  "rows": [
    {
      "session_id": "...",
      "agent_name": "vision",
      "provider": "openrouter",
      "model": "openai/gpt-4o-mini",
      "tokens_in": 123,
      "tokens_out": 45,
      "total_tokens": 168,
      "cost_usd": null,
      "latency_ms": 1200,
      "created_at": "..."
    }
  ],
  "totals": {
    "sessions": 1,
    "model_calls": 1,
    "tokens_in": 123,
    "tokens_out": 45,
    "total_tokens": 168,
    "cost_usd": null,
    "cost_partial": true
  }
}
```

If any row has unknown cost, totals should mark:

```json
"cost_partial": true
```

### 9. Add top-level `run_metrics`

Add an additive top-level field to `/analyze` responses:

```python
"run_metrics": {
    "session_id": session_id,
    "agent_count": 5,
    "total_latency_ms": 2345,
    "total_cost_estimate_usd": 0.0,
    "cost_estimate_partial": true,
    "agents": [
        {
            "agent": "vision",
            "brain_type": "multimodal_model",
            "provider": "openai",
            "model": "gpt-4o-mini",
            "latency_ms": 1234,
            "cost_estimate_usd": None,
            "cost_source": "unknown"
        }
    ]
}
```

If any agent has:

```python
cost_estimate_usd is None
```

then set:

```python
"cost_estimate_partial": true
```

Do not remove existing response fields.

### 10. Update `agent_summary`

Update `agent_summary` so it remains sanitized but includes useful demo metadata:

```python
{
    "session_id": session_id,
    "agents": [
        {
            "agent": "vision",
            "status": "ok",
            "confidence": 0.87,
            "brain_type": "multimodal_model",
            "provider": "openai",
            "model": "gpt-4o-mini",
            "latency_ms": 1234,
            "cost_estimate_usd": None,
            "cost_source": "unknown"
        }
    ]
}
```

Do not include:

- API keys
- prompts
- raw model output
- raw model response
- raw USDA responses
- stack traces
- raw exceptions
- secret values

### 11. Add `eval/compare_models.py`

Add a new script:

```text
eval/compare_models.py
```

Purpose:

Run the same sample images through two or more OpenRouter models and print a small comparison table.

Requirements:

- Read `OPENROUTER_API_KEY` from environment.
- Accept sample image paths through CLI args:

```bash
python eval/compare_models.py path/to/image1.jpg path/to/image2.jpg
```

- If no image paths are provided, print usage and exit gracefully.
- Use a default list of at least two models, for example:

```text
openai/gpt-4o-mini
google/gemini-flash-1.5
```

- Allow model override via environment variable if simple, such as:

```text
COMPARE_MODELS=openai/gpt-4o-mini,google/gemini-flash-1.5
```

- Print a table with:

```text
model
image
detected_items
tokens_in
tokens_out
total_tokens
cost_usd
latency_ms
status
```

- Do not commit sample images.
- Do not change server behavior from this script.
- Do not add dependencies.

### 12. Safety rules

Do not expose:

- API keys
- raw prompts
- raw model responses
- raw USDA responses
- raw image data
- stack traces
- raw exceptions
- secret values

All errors should be short and safe.

## Frontend compatibility

Existing top-level response fields must remain:

```text
items
total_kcal
latency_seconds
image_url
mode
analyzed_at
status
confidence
error
session_id
agents
agent_summary
totals
advisor
```

Existing item fields must remain:

```text
item_id
food_id
name
db_name
grams
kcal_per_100g
kcal
protein_per_100g
carbs_per_100g
fat_per_100g
protein_g
carbs_g
fat_g
source
confidence
```

Additive fields allowed:

```text
run_metrics
brain_type
provider
model
tool
latency_ms
usage
cost_estimate_usd
cost_source
cost_estimate_partial
```

## Do not change

- auth
- password hashing
- `SECRET_KEY`
- existing endpoint contracts
- existing tables
- database schema except adding `agent_runs`
- dependencies
- templates
- `static/js/app.js`
- manual correction behavior
- existing five-agent pipeline order
- macro calculation semantics
- Open Food Facts
- Advisor safety rules

Do not make all five agents call LLMs.

Do not add persistent storage beyond the `agent_runs` logging table.

Do not remove the existing OpenAI path.

## Verification

Must pass:

```bash
python -m py_compile app.py
python -m py_compile eval/compare_models.py
```

PowerShell checks:

```powershell
Select-String -Path app.py -Pattern "brain_type"
Select-String -Path app.py -Pattern "run_metrics"
Select-String -Path app.py -Pattern "agent_runs"
Select-String -Path app.py -Pattern "cost_estimate_usd|cost_source"
Select-String -Path app.py -Pattern "LLM_PROVIDER|OPENROUTER_API_KEY|OPENROUTER_MODEL"
Select-String -Path app.py -Pattern "openrouter.ai"
Select-String -Path app.py -Pattern "api.openai.com"
Select-String -Path app.py -Pattern "multimodal_model|heuristic|tool_retrieval|deterministic_calculator|rule_based"
Select-String -Path app.py -Pattern "agents|agent_summary"
Select-String -Path app.py -Pattern "session_id"
```

If `api.openai.com` appears, inspect manually. It is allowed as the OpenAI fallback/default path.

If `openfoodfacts_lookup` or `Open Food Facts` appears, inspect manually. It must not be part of active model routing or cost logging.

Manual checks:

1. Demo `/analyze` works.
2. AI `/analyze` works or fails gracefully if API/network is unavailable.
3. OpenAI remains available as default/fallback.
4. OpenRouter can be selected with `LLM_PROVIDER=openrouter`.
5. `/correct-item` still works.
6. `/recalculate` still works.
7. `/history` still works.
8. `/costs` is login-protected.
9. `/costs` returns only rows for the current user.
10. After an analyze call with a model call, an `agent_runs` row is written best-effort.
11. Logging failure does not break `/analyze`.
12. Response keeps old fields.
13. Response includes `run_metrics`.
14. `agents` includes brain metadata for all five agents.
15. `agent_summary` includes sanitized brain metadata for all five agents.
16. No API keys, prompts, raw model responses, raw USDA responses, stack traces, or secret values appear in responses.
17. `eval/compare_models.py` runs with CLI image paths or prints usage gracefully when none are provided.

## Definition of done

Task is done when:

1. All five agent envelopes include brain metadata.
2. `agent_summary` includes safe brain metadata.
3. `/analyze` includes top-level `run_metrics`.
4. `agent_runs` table exists.
5. Vision model calls are logged best-effort to `agent_runs`.
6. `/costs` returns user-scoped cost rows and totals.
7. OpenAI remains available as default/fallback.
8. OpenRouter can be selected by environment variables.
9. `eval/compare_models.py` exists and compiles.
10. Existing demo, correction, recalculate, and history flows still work.
11. Verification passes.
12. Claude review has no Must Fix items.
