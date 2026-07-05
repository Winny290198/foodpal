# Task 006 — Manual Correction

## Relationship to the rest of the task set

This task follows the completed five-agent pipeline:

```text
005a → Orchestrator + Vision
005b → Weight + RAG + Nutrition + USDA Macros
005c → Advisor Agent
006  → Manual Correction
```

Task 006 adds the human-in-the-loop correction flow.

The goal is **not** to add draft/confirm history or schema changes. Keep this task focused on correcting the current meal result.

## Goal

Let the user fix a wrong item label or weight after `/analyze`, then update nutrition for that item and recompute meal totals.

Demo flow:

```text
Upload meal image
→ FoodPal returns items + calories + macros + advisor
→ User corrects an item label or grams
→ FoodPal re-runs USDA lookup for that item only
→ Updated item calories/macros and totals appear
```

This makes FoodPal visibly human-in-the-loop without adding database complexity.

## Branch

Work on:

```text
ai/manual-correction
```

Do not commit directly to the default branch (`main` or `master`).

## Scope

Allowed files:

- `app.py`
- `static/js/app.js`

Do not edit templates.

Do not change database schema.

Do not add dependencies.

Do not persist corrections to the database in this task. This task only updates the current frontend meal state.

## Required changes

### 1. Add a focused correction endpoint

Add a backend endpoint such as:

```text
POST /correct-item
```

The endpoint should accept the current meal state plus the corrected item input.

Suggested request shape:

```json
{
  "item_id": "i1",
  "label": "salmon",
  "grams": 150,
  "items": [
    {
      "item_id": "i1",
      "name": "tuna",
      "grams": 150,
      "kcal_per_100g": 132,
      "protein_per_100g": 28.0,
      "carbs_per_100g": 0.0,
      "fat_per_100g": 1.0
    }
  ]
}
```

Every object in `items` must include its `*_per_100g` fields:

```text
kcal_per_100g
protein_per_100g
carbs_per_100g
fat_per_100g
```

Meal totals are recomputed across all items, not just the corrected one.

If a non-corrected item's per-100g fields are missing:

- its macros become `None`
- meal totals are marked `partial`
- the server must not fabricate missing macro values

Required behavior:

- Re-run USDA lookup for the corrected label only.
- Do not re-analyze the image.
- Do not re-run Vision.
- Do not call Open Food Facts.
- Do not update database schema.
- Do not persist corrections to history.
- Preserve old item fields.
- Return updated calories and macros.

Suggested response shape:

```json
{
  "item": {
    "item_id": "i1",
    "food_id": "usda:...",
    "name": "salmon",
    "db_name": "Salmon, cooked",
    "grams": 150,
    "kcal_per_100g": 206,
    "kcal": 309,
    "protein_per_100g": 22.1,
    "carbs_per_100g": 0.0,
    "fat_per_100g": 12.4,
    "protein_g": 33.2,
    "carbs_g": 0.0,
    "fat_g": 18.6,
    "source": "USDA",
    "confidence": 1.0,
    "corrected": true
  },
  "items": [
    "...the full updated items list, with the corrected item replaced..."
  ],
  "total_kcal": 620,
  "totals": {
    "calories": 620,
    "protein_g": 45.2,
    "carbs_g": 60.1,
    "fat_g": 18.3,
    "partial": false
  },
  "correction_applied": true
}
```

`items` must be the full recomputed meal list with the corrected item swapped in.

The server is the source of truth for totals, and the frontend should replace `currentItems` with the returned `items`.

The `item` field is the corrected row for convenience.

### 2. Totals algorithm

Use this algorithm to avoid ambiguity:

1. Start from the posted `items`.
2. Find the item matching `item_id`.
3. Replace that item with its re-matched USDA result.
4. Recompute each item's:

```text
kcal
protein_g
carbs_g
fat_g
```

from:

```text
grams × *_per_100g / 100
```

5. Sum all items into `total_kcal` and `totals`.
6. If any item has missing per-100g macro data, set:

```json
"partial": true
```

If USDA has no match for the corrected label:

- Do not crash.
- Keep the corrected label and grams.
- Use `None` for missing per-100g nutrition fields.
- Use `None` for item macros.
- Mark totals as partial.
- Return a short safe `message` or `warning` if helpful.

### 3. Reuse existing nutrition logic

Reuse the same macro calculation rules from Task 005b:

```text
kcal = grams × kcal_per_100g / 100
protein_g = grams × protein_per_100g / 100
carbs_g = grams × carbs_per_100g / 100
fat_g = grams × fat_per_100g / 100
```

Do not fabricate macros from calories.

Do not use fixed macro ratios.

Missing macro values should stay `None`.

Totals should be partial if any item has missing macro data.

### 4. Preserve `/recalculate`

Keep `/recalculate` working for grams-only edits.

`/correct-item` handles label changes that require USDA re-match.

`/recalculate` continues to recompute calories/macros from existing `*_per_100g` fields.

If only grams change and the label does not change, the frontend may continue using `/recalculate`.

Do not break the existing `/recalculate` contract.

### 5. Frontend correction UI

Update `static/js/app.js` minimally so the user can correct an item.

Required frontend behavior:

- User can edit an item label.
- User can edit grams, or keep using the existing grams edit flow.
- User can apply correction for one item.
- Frontend calls `/correct-item`.
- Updated item replaces the old row/item in `currentItems`.
- Total calories and macro totals update.
- Use existing `showError` behavior for failures.

Keep UI changes minimal.

Do not edit templates.

If a full UI control is too risky, use the smallest safe existing DOM pattern in `static/js/app.js`.

### 6. Low-confidence item flag

Use item `confidence` from previous tasks to mark low-confidence items in the UI.

Suggested threshold:

```text
confidence < 0.5
```

Behavior can be simple:

- show a small warning label
- add a CSS class already available if possible
- or display text such as `Low confidence — please confirm`

A corrected item is human-confirmed.

After correction, the returned item should have:

```text
confidence: 1.0
corrected: true
```

The UI must clear the low-confidence warning for the corrected item.

A user should not correct an item and still see it flagged as uncertain.

Do not add large styling changes.

Do not edit templates.

### 7. Advisor after correction

Do not recompute Advisor in this task.

The correction response may omit `advisor`.

Advisor refresh can wait for Task 008 polish/docs.

Do not add a new LLM call.

Do not block correction on Advisor logic.

### 8. Error and safety rules

Do not expose:

- API keys
- raw exceptions
- stack traces
- raw USDA responses
- prompts
- raw model output
- secret values

All error responses should be short and safe.

## Frontend compatibility

Existing top-level response fields from `/analyze` must remain unchanged.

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

The correction endpoint may add fields such as:

```text
message
warning
correction_applied
corrected
```

but must not require schema changes.

## Do not change

- auth
- `SECRET_KEY`
- database schema
- dependencies
- OpenRouter
- cost logging
- persistent storage
- route names except adding `/correct-item`
- templates
- existing five agents
- macro calculation semantics
- Open Food Facts

Do not implement draft/confirm history in this task.

Do not add a status column.

Do not add a migration.

Do not persist corrections to database/history.

## Verification

Must pass:

```bash
python -m py_compile app.py
node --check static/js/app.js
```

PowerShell checks:

```powershell
Select-String -Path app.py -Pattern "correct-item|correct_item"
Select-String -Path app.py -Pattern "protein_g|carbs_g|fat_g"
Select-String -Path app.py -Pattern "protein_per_100g|carbs_per_100g|fat_per_100g"
Select-String -Path app.py -Pattern "Open Food Facts|openfoodfacts_lookup"
Select-String -Path static/js/app.js -Pattern "correct-item|correctItem|correction"
Select-String -Path static/js/app.js -Pattern "confidence|Low confidence|low-confidence"
Select-String -Path static/js/app.js -Pattern "kcal.*0.25|kcal.*0.50|totalKcal.*0.25|totalKcal.*0.50|kcal.*protein|kcal.*carb|kcal.*fat"
```

If `Open Food Facts` or `openfoodfacts_lookup` appears, inspect manually. It must not be called from the active correction path.

If the JS fake-macro regex returns matches, inspect manually. There must be no fake calorie-ratio macro calculation.

Manual checks:

1. Demo `/analyze` works.
2. Correction endpoint works for a single item label change.
3. Correcting label re-runs USDA for that one item only.
4. Correcting grams still updates calories and macros.
5. Totals update after correction.
6. Missing USDA match does not crash.
7. Low-confidence items are visually flagged or text-flagged.
8. Corrected items clear the low-confidence warning.
9. `/history` still works.
10. `/recalculate` still works.
11. Existing five-agent `/analyze` response is not broken.
12. No API keys, stack traces, raw USDA responses, or secret values appear in frontend or correction responses.

## Definition of done

Task is done when:

1. User can correct an item label.
2. Corrected item is re-matched through USDA only.
3. Corrected item calories and macros update.
4. Meal totals update.
5. Gram edits still work.
6. Low-confidence items are flagged.
7. Corrected items clear the low-confidence warning.
8. No database schema change was made.
9. No corrections are persisted to database/history.
10. Verification passes.
11. Claude review has no Must Fix items.