# Task 005a — Orchestrator + Envelope + Vision Agent

## Relationship to the rest of the task set

This task builds on Task 004, which already added additive status/confidence/error fields.

The staged Task 005 series supersedes only the old Task 005 USDA-macros-only task by expanding it into:

1. Five-agent orchestrator
2. USDA real macros
3. Advisor output

This file implements Stage A only: orchestrator + Vision agent. USDA macros and Advisor are handled in 005b and 005c.

Run this before 006 (correction/confirm), 007 (OpenRouter/cost), and 008 (docs).

This is stage A of three: **005a → 005b → 005c**.

## Goal

Introduce a visible orchestrator and formalize the per-agent envelope, starting with the Vision agent.

After this stage the app coordinates its pipeline through `run_foodpal_orchestrator`, and `/analyze` exposes agent evidence without changing existing behavior or breaking the frontend.

## Branch

Work on `ai/orchestrator-envelope-vision`.

Do not commit directly to the default branch (`main` or `master`).

## Scope

`app.py` only.

Do not edit templates or `static/js/app.js` in this stage.

## Deadline-safe rule

Keep the single-file Flask app.

Do not refactor into `backend/agents/`.

But `app.py` must clearly contain:

- `run_foodpal_orchestrator`
- `vision_agent`

The other agents arrive in 005b and 005c.

## Agent envelope

Each agent returns:

```python
{
    "agent": "vision",
    "session_id": session_id,
    "status": "ok",
    "confidence": 0.87,
    "data": {},
    "error": None,
}
```

Keep the top-level `status` / `confidence` / `error` fields Task 004 already added.

This stage adds per-agent evidence via an additive `agents` array and/or `agent_summary`.

## Required changes

### 1. session_id

Generate one UUID per `/analyze` call and thread it to the agent pipeline.

Task 007 will reuse this `session_id` for cost logging, so include it now.

### 2. run_foodpal_orchestrator

Add:

```python
def run_foodpal_orchestrator(...):
    ...
```

It should coordinate the pipeline in this order:

```text
Vision → Weight + RAG → Nutrition → Advisor
```

In this stage, only Vision is a real agent. The rest of the current pipeline should stay functionally the same behind the orchestrator so `/analyze` keeps working.

Add a comment that Weight and RAG are independent after Vision and can be parallelized later.

`/analyze` should call the orchestrator instead of inlining the full pipeline.

Do not create fake Weight/RAG/Nutrition/Advisor agent envelopes in this stage. Add comments or placeholders only if needed. Real envelopes for those agents arrive in 005b/005c.

### 3. vision_agent

Add:

```python
def vision_agent(...):
    ...
```

It should wrap the existing image recognition logic.

Envelope data should look like:

```python
{
    "items": [
        {
            "item_id": "i1",
            "label": "white rice",
            "confidence": 0.78
        }
    ]
}
```

Confidence is self-reported by the model and should be treated as a heuristic, not a calibrated probability.

Use default confidence `0.5` if absent.

Reuse the confidence parsing/normalization from Task 004.

### 4. agent evidence

Expose agent evidence on the `/analyze` response as additive fields:

- `agents`
- and/or `agent_summary`

The `agents` / `agent_summary` output must not include API keys, raw prompts, raw model responses, stack traces, or secret values.

### 5. demo mode

`demo_analyze` must include the same Vision envelope shape and `agents` / `agent_summary`.

This lets the demo show the agent architecture without requiring a live API key.

## Frontend compatibility

Do not remove or rename existing response fields:

- `items`
- `total_kcal`
- `latency_seconds`
- `image_url`
- `mode`
- `analyzed_at`

Do not remove or rename existing item fields:

- `name`
- `db_name`
- `grams`
- `kcal_per_100g`
- `kcal`
- `source`

Additive fields are allowed:

- `agents`
- `agent_summary`
- `session_id`
- `item_id`
- `confidence`

## Do not change

- Do not change auth.
- Do not change `SECRET_KEY`.
- Do not change database schema.
- Do not change dependencies.
- Do not switch to OpenRouter. That is Task 007.
- Do not implement persistent storage. That is Task 009.
- Do not rename routes.
- Do not break `/analyze`, `/history`, or `/recalculate`.
- Do not add Open Food Facts.
- Do not delete existing demo behavior.
- Do not touch macros in this stage. That is Task 005b.
- Do not edit templates.
- Do not edit `static/js/app.js`.

## Verification

Must pass:

```bash
python -m py_compile app.py
```

PowerShell checks:

```powershell
Select-String -Path app.py -Pattern "def run_foodpal_orchestrator"
Select-String -Path app.py -Pattern "def vision_agent"
Select-String -Path app.py -Pattern "session_id"
Select-String -Path app.py -Pattern "agents|agent_summary"
```

Manual checks:

1. Demo `/analyze` works.
2. AI `/analyze` works or fails gracefully if API/network is unavailable.
3. `/history` still works.
4. `/recalculate` still works.
5. Response keeps old fields.
6. Response now carries `session_id`.
7. Response now carries `agents` and/or `agent_summary`.
8. No API keys, raw prompts, raw model responses, stack traces, or secret values appear in `agents` / `agent_summary`.

## Definition of done

Task is done when:

1. `run_foodpal_orchestrator` is present.
2. `vision_agent` is present.
3. Vision agent returns a proper envelope with `session_id`.
4. `/analyze` preserves old fields and adds agent evidence.
5. Demo mode includes the same Vision agent evidence.
6. Verification passes.
7. Claude review has no Must Fix items.