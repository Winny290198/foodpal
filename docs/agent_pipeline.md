# Agent Pipeline

FoodPal uses a hybrid five-agent pipeline. Not every agent calls an LLM. Vision is currently the only model-calling agent.

## Shared Envelope

Each agent returns a sanitized envelope with the existing fields:

```text
agent
session_id
status
confidence
data
error
```

Task 007 added:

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

These fields appear in `agents`, and selected safe fields appear in `agent_summary` and `run_metrics`.

## Vision Agent

- `brain_type`: `multimodal_model`
- Provider default: OpenAI
- Optional provider: OpenRouter when `LLM_PROVIDER=openrouter`
- Default OpenAI model: `gpt-4o-mini`
- Default OpenRouter model: `openai/gpt-4o-mini`
- Job: identify edible food items from the uploaded image and emit item labels/confidence.

Vision is the only agent that calls a model. If provider usage is returned, the envelope may include token usage. If provider cost is unavailable, `cost_estimate_usd` is `None` and `cost_source` is `unknown`.

## Weight Agent

- `brain_type`: `heuristic`
- `tool`: `heuristic_default`
- Job: assign grams using simple defaults/overrides.
- Cost: `0.0`, `cost_source: zero_cost`

Current limitation: this is not true visual weight estimation.

## RAG Agent

- `brain_type`: `tool_retrieval`
- `tool`: `USDA FoodData Central`
- Job: match item labels to USDA nutrition records.
- Cost: `0.0`, `cost_source: zero_cost`

Active MVP nutrition lookup uses USDA. Open Food Facts remains legacy code and is not part of the active MVP path documented here.

## Nutrition Agent

- `brain_type`: `deterministic_calculator`
- `tool`: `macro_calculator`
- Job: compute `kcal`, `protein_g`, `carbs_g`, and `fat_g` from grams and per-100g USDA fields.
- Cost: `0.0`, `cost_source: zero_cost`

Formula:

```text
value = grams * value_per_100g / 100
```

Missing macro fields remain missing and make totals partial.

## Advisor Agent

- `brain_type`: `rule_based`
- `tool`: `rule_based_advisor`
- Job: produce safe meal-level observations, suggestions, cautions, and disclaimer.
- Cost: `0.0`, `cost_source: zero_cost`

The Advisor is informational only and not medical advice. The current disclaimer is:

```text
Informational only, not medical advice.
```

