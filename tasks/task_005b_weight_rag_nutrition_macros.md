# Task 005b — Weight + RAG + Nutrition Agents + USDA Macros

## Relationship to the rest of the task set

Stage B of three: **005a → 005b (this) → 005c**.

This task continues the orchestrator from 005a and delivers the "USDA real macros" part of the work that supersedes the old USDA-macros-only Task 005.

Requires 005a to be merged first because this task depends on:

- `run_foodpal_orchestrator`
- `vision_agent`
- the shared agent envelope
- `session_id`
- `agents`
- `agent_summary`

## Goal

Replace the middle of the pipeline with real agents:

1. `weight_agent`
2. `rag_agent`
3. `nutrition_agent`

Upgrade nutrition from calories-only to USDA-backed calories + real macros that survive a weight edit:

- `protein_g`
- `carbs_g`
- `fat_g`

Do not fabricate macros from calories.

## Branch

Work on `ai/weight-rag-nutrition-macros`.

Do not commit directly to the default branch (`main` or `master`).

## Scope

Allowed files:

- `app.py`
- `static/js/app.js` only to remove fake macro display or render real macro fields safely

Do not edit templates.

## Deadline-safe rule

Keep the single-file Flask app.

Do not refactor into `backend/agents/`.

`app.py` must clearly contain:

- `weight_agent`
- `rag_agent`
- `nutrition_agent`

Each new agent must return the PROJECT_SPEC §6 envelope with the same `session_id` generated in 005a.

## Required changes

### 0. Shared session_id

Reuse the same `session_id` generated in `/analyze` / `run_foodpal_orchestrator`.

- `weight_agent`, `rag_agent`, and `nutrition_agent` must all return envelopes with the same `session_id`.
- Do not create a new `session_id` inside these agents.
- The final `/analyze` response should keep the top-level `session_id` added in 005a.

### 1. Weight Agent

Add:

```python
def weight_agent(...):
    ...
```

P0 rule: this is allowed to run in degraded mode.

It should assign grams using the current default / user-entered / heuristic behavior.

Do not claim real visual weight estimation if it is not implemented.

Each item in the envelope data should look like:

```python
{
    "item_id": "i1",
    "label": "white rice",
    "grams": 150,
    "confidence": 0.5,
    "method": "heuristic_default"
}
```

Allowed methods:

```text
user_entered
heuristic_default
```

If there is no user-entered gram value yet, use the current default / heuristic behavior and mark it clearly as `heuristic_default`.

### 2. RAG / Knowledge Agent

Add:

```python
def rag_agent(...):
    ...
```

For MVP, this is a USDA FoodData Central knowledge lookup / RAG-lite stage.

It should:

- Use USDA only.
- Never call Open Food Facts.
- Return top-1 match at minimum.
- Preserve existing lookup behavior where possible.
- Handle no-match gracefully without crashing.
- Avoid duplicate USDA calls when possible.

If `rag_agent` already retrieved a USDA record with calories/macros, `nutrition_agent` should reuse that record instead of calling USDA again for the same item.

**The selected match must carry the per-100g values**, otherwise the "reuse instead of re-calling USDA" rule above has no channel and Nutrition will be forced to call USDA a second time. Attach them to the match:

Each item in the envelope data should look like:

```python
{
    "item_id": "i1",
    "query_label": "white rice",
    "matches": [
        {
            "food_id": "usda:<id-or-name-if-available>",
            "name": "Rice, white, cooked",
            "source": "USDA",
            "score": 0.8,
            "kcal_per_100g": 130,
            "protein_per_100g": 2.7,
            "carbs_per_100g": 28.0,
            "fat_per_100g": 0.3
        }
    ],
    "selected_food_id": "usda:<id-or-name-if-available>",
    "confidence": 0.8
}
```

(Alternatively, the orchestrator may pass a resolved-records map keyed by `item_id`/`food_id` to `nutrition_agent`. Either way the per-100g values must reach Nutrition without a second USDA call — state which approach you used.)

If the current USDA lookup does not expose a USDA FDC id, use a stable fallback such as:

```text
usda:<normalized food name>
```

Do not invent IDs that were not returned or derivable.

### 3. USDA macro parsing

Update USDA lookup / parsing so the app can return macros per 100g when available:

- calories / kcal per 100g
- protein per 100g
- carbs per 100g
- fat per 100g

USDA nutrient names to support include:

- `Energy`
- `Protein`
- `Carbohydrate, by difference`
- `Total lipid (fat)`

Canonical backend field names:

```text
kcal_per_100g
protein_per_100g
carbs_per_100g
fat_per_100g
```

Expected USDA lookup output shape:

```python
{
    "food_id": "usda:...",
    "db_name": "Rice, white, cooked",
    "kcal_per_100g": 130,
    "protein_per_100g": 2.7,
    "carbs_per_100g": 28.0,
    "fat_per_100g": 0.3,
    "source": "USDA"
}
```

If a macro is missing from USDA, use `None`.

Do not fabricate missing macro values.

### 4. Nutrition Agent

Add:

```python
def nutrition_agent(...):
    ...
```

It should combine:

- Vision labels / confidence
- Weight grams
- RAG / USDA selected food records

and return item-level nutrition:

```python
{
    "item_id": "i1",
    "food_id": "usda:...",
    "name": "white rice",
    "db_name": "Rice, white, cooked",
    "grams": 150,
    "kcal_per_100g": 130,
    "kcal": 195,
    "protein_per_100g": 2.7,
    "carbs_per_100g": 28.0,
    "fat_per_100g": 0.3,
    "protein_g": 4.0,
    "carbs_g": 42.0,
    "fat_g": 0.4,
    "source": "USDA",
    "confidence": 0.78
}
```

Top-level totals should include:

```python
{
    "total_kcal": 508,
    "totals": {
        "calories": 508,
        "protein_g": 45.2,
        "carbs_g": 62.1,
        "fat_g": 12.8
    }
}
```

Keep `total_kcal` for existing frontend compatibility.

If a per-item macro is missing, preserve it as `None` and exclude it safely from numeric totals or treat it as missing.

Do not turn missing macros into fake numbers.

**Partial-total honesty:** when some items have `None` macros, a total that
simply skips them understates the real value. Mark such totals as partial (e.g.
a `partial: true` flag) or show "partial data" in the UI, rather than presenting
a confidently-wrong lower number as if it were complete.

### 5. Update orchestrator agent list

Update `run_foodpal_orchestrator(...)` so it calls:

```text
vision_agent
weight_agent
rag_agent
nutrition_agent
```

The final `/analyze` response must append the new Weight, RAG, and Nutrition envelopes to the existing `agents` list from 005a.

After this task, demo and analyze responses should include envelopes for:

- `vision`
- `weight`
- `rag`
- `nutrition`

Do not add Advisor yet. Advisor is Task 005c.

Update `agent_summary` so it summarizes all current agents.

Do not remove the Vision evidence from 005a.

**Envelope safety (makes verification check #12 enforceable):** any envelope
`error` must be a short safe string (e.g. `"usda_lookup_failed"`), never a raw
exception, stack trace, prompt, or model response. Never put API keys, raw
prompts, or raw model output into any envelope `data`, `error`, or into
`agent_summary`.

### 6. Update /recalculate

`/recalculate` must recompute:

- calories
- `protein_g`
- `carbs_g`
- `fat_g`

from:

- `kcal_per_100g`
- `protein_per_100g`
- `carbs_per_100g`
- `fat_per_100g`
- updated grams

It should preserve the existing response shape while adding macro totals.

Required behavior:

```text
Change grams → calories and macros update.
```

Do not update only calories.

**The item objects the frontend POSTs to `/recalculate` must include the `*_per_100g` fields** (`kcal_per_100g`, `protein_per_100g`, `carbs_per_100g`, `fat_per_100g`). If `static/js/app.js` currently sends a trimmed item object, extend it to send these — otherwise `/recalculate` has nothing to recompute macros from and will silently update calories only, which is the exact bug this section prevents. If a `*_per_100g` value is missing, keep that macro as `None` (do not coerce to 0 and present it as real).

### 7. Demo mode

Demo mode must also include:

- Weight Agent envelope
- RAG Agent envelope
- Nutrition Agent envelope
- real-looking macro fields
- top-level `totals`

Demo mode can use fixed demo values, but they must be internally consistent.

### 8. Static JS macro handling

If `static/js/app.js` currently fabricates macros from calories using fixed ratios, remove that behavior.

The UI should either:

- display real `protein_g`, `carbs_g`, and `fat_g` returned by the backend, or
- show `N/A` when macros are missing

Do not display fake macros as if they are real.

If editing `static/js/app.js`, keep changes minimal.

## Frontend compatibility

Existing response fields must remain:

- `items`
- `total_kcal`
- `latency_seconds`
- `image_url`
- `mode`
- `analyzed_at`
- `status`
- `confidence`
- `error`
- `session_id`
- `agents`
- `agent_summary`

Existing item fields must remain:

- `name`
- `db_name`
- `grams`
- `kcal_per_100g`
- `kcal`
- `source`
- `confidence`

Additive fields are allowed:

- `item_id`
- `food_id`
- `totals`
- `protein_g`
- `carbs_g`
- `fat_g`
- `protein_per_100g`
- `carbs_per_100g`
- `fat_per_100g`

## Do not change

- Do not change auth.
- Do not change `SECRET_KEY`.
- Do not change database schema.
- Do not add dependencies.
- Do not switch to OpenRouter. That is Task 007.
- Do not implement persistent storage. That is Task 009.
- Do not rename routes.
- Do not break `/analyze`, `/history`, or `/recalculate`.
- Do not add Open Food Facts.
- Do not delete existing demo behavior.
- Do not implement Advisor in this task. That is Task 005c.
- Do not edit templates.

## Verification

Must pass:

```bash
python -m py_compile app.py
```

If `static/js/app.js` is modified, also run:

```bash
node --check static/js/app.js
```

PowerShell checks:

```powershell
Select-String -Path app.py -Pattern "def weight_agent"
Select-String -Path app.py -Pattern "def rag_agent"
Select-String -Path app.py -Pattern "def nutrition_agent"
Select-String -Path app.py -Pattern "protein_g|carbs_g|fat_g"
Select-String -Path app.py -Pattern "protein_per_100g|carbs_per_100g|fat_per_100g"
Select-String -Path app.py -Pattern "agents|agent_summary"
Select-String -Path app.py -Pattern "session_id"
Select-String -Path app.py -Pattern "Open Food Facts|openfoodfacts_lookup"
```

If `Open Food Facts` or `openfoodfacts_lookup` appears, inspect manually. It must not be called from the MVP lookup path.

If `static/js/app.js` is modified, inspect fake macro calculations:

```powershell
Select-String -Path static/js/app.js -Pattern "kcal.*0.25|kcal.*0.50|totalKcal.*0.25|totalKcal.*0.50|kcal.*protein|kcal.*carb|kcal.*fat"
```

Any matches must not be fake macro calculations.

Manual checks:

1. Demo `/analyze` works.
2. AI `/analyze` works or fails gracefully if API/network is unavailable.
3. `/history` still works.
4. `/recalculate` updates calories and macros.
5. Response keeps old fields.
6. Response carries `agents` / `agent_summary`.
7. `agents` includes Vision, Weight, RAG, and Nutrition envelopes.
8. All new agent envelopes use the same `session_id`.
9. No Advisor envelope yet.
10. Items include calories and macros when USDA provides them.
11. Demo items have consistent macro totals.
12. No API keys, raw prompts, raw model responses, stack traces, or secret values appear in `agents` / `agent_summary`.

## Definition of done

Task is done when:

1. `weight_agent`, `rag_agent`, and `nutrition_agent` are present.
2. Each new agent returns the shared envelope with the same `session_id`.
3. Orchestrator includes Vision, Weight, RAG, and Nutrition.
4. Final `/analyze` response preserves old fields and adds macro fields.
5. USDA macros are real, not fake fixed-ratio estimates.
6. `/recalculate` updates calories and macros.
7. Demo mode shows Vision, Weight, RAG, and Nutrition agent evidence.
8. Verification passes.
9. Claude review has no Must Fix items.