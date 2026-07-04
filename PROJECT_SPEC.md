# PROJECT_SPEC.md — FoodPal

This is the single source of truth for the project. Implementer and reviewer
agents (AGENTS.md, CLAUDE.md) must follow it. Section references like "§14"
point to **Part B** below.

---

# Part A — Product & Governance

## Project
FoodPal

## Goal
Build an AI nutrition assistant that helps users log meals, understand
nutrition, and get food-related suggestions.

## Current architecture (as of the July 2026 repo audit)
- **Stack:** Flask (`app.py`, single file, ~620 lines) + SQLite (`foodpal.db`)
  + vanilla JS frontend (`static/js/app.js`) + Jinja templates. Deployed on
  Render via `render.yaml` (gunicorn, 4 workers).
- **Working today (the P0 slice):** session auth (register/login) →
  image upload → OpenAI Vision (`gpt-4o-mini`, direct call) identifies
  ingredients → USDA lookup for kcal + macros → default gram estimates
  (static dict) → user edits weights → `/recalculate` → saved to
  `analyses` table → history view. Demo mode with canned data.
- **Recent patches (do not regress):** werkzeug password hashing,
  `verify=False` removed everywhere, real macros from USDA (no more
  fabricated 25/50/25 split), session-summary accounting fix,
  USDA key from env var.
- **Known gaps vs Part B:** no OpenRouter routing layer or cost logging
  (§6, §16); no advisor or ranked RAG (2 of 5 agents live); no
  `DELETE /meals/{id}`; SQLite on Render's ephemeral disk loses all data
  on redeploy (Supabase migration or persistent disk pending, §10);
  Open Food Facts still called in code but deferred by policy (§7).

## Product rules
- User experience should be simple and beginner-friendly.
- AI features should explain food and nutrition clearly.
- Avoid medical diagnosis or unsafe health claims.
- Nutrition estimates should be labeled as estimates, not exact medical
  advice.
- Users should be able to upload food images and get a clear result.

## Engineering rules
- Keep changes small.
- Prefer existing stack and folder structure.
- Add clear loading and error states.
- Validate user input.
- Avoid exposing API keys or secrets in frontend code.
- Do not hard-code API keys in Python, JavaScript, HTML, or YAML files.
- API keys must come from environment variables.

## Human review required for
- New dependencies
- Database schema changes
- Auth changes
- API endpoint contract changes
- Changes over ~200 lines
- Payment features
- Deployment changes
- Any file deletion
- Any API key or environment variable change

---

# Part B — Technical Scope (§1–§21)


**Hackathon track:** Concierge Agents
**Submission deadline:** July 6, 2026 · 11:59 PM PT
**Team:** 1–4 participants (natural split — backend agents / frontend UI)
**Status:** MVP build · core not yet open-sourced (see §13)

---

## 1. One-line summary

FoodPal is a personal nutrition concierge. You scan a meal, and a small team of cooperating agents identifies the food, estimates the portion, looks up the nutrition, logs it to your meal history, and advises you over time — all behind one model-routing layer so cost stays measurable and controllable.

## 2. Track fit

**Primary track: Concierge Agents.** FoodPal is a personal assistant for an everyday task most people do badly or skip — tracking what they eat. The meal history belongs to the user, and dietary data is treated as sensitive (see §12). That combination — useful daily automation + careful handling of personal data — is what this track rewards.

*Alternative framing (not chosen):* could also enter **Agents for Good (healthcare)** if pitched around diet-related disease prevention. We're entering Concierge because the value is individual daily utility.

## 3. Why this is agentic (the pitch)

FoodPal is deliberately *not* one big "describe this photo" call. The judging story:

- **Specialized agents with real tool use.** Five agents each own one job (vision, weight, ranked retrieval, nutrition math, advice) and call different tools/models suited to that job.
- **Orchestration + routing layer.** A single OpenRouter choke point lets us swap any agent's model and measure cost without touching the pipeline.
- **Memory that does work.** Logged meals aren't just storage — the advisor reads history to produce grounded recommendations.
- **Confidence-gated human-in-the-loop.** Agents emit confidence; low-confidence steps ask the user instead of guessing (see §8, §9).
- **Cost-aware by design.** Model choice is a tunable knob, instrumented per session and per item (see §11).

A single LLM call can label a plate. It can't rank database matches, reason about portion weight, remember last week, know when it's unsure, or tell you what it cost. The agent design is the product.

---

## 4. Solution overview

User scans/uploads a meal photo → backend runs the five agents as a dependency graph (independent steps run concurrently — see §16) → result is written to the user's meal history → nutrition + a recommendation surface in the UI. Frontend is a web UI first; a rendered app comes later. Every model call routes through one OpenRouter endpoint so models can be swapped to benchmark cost and quality.

## 5. Agent architecture (backend)

Five agents make up the backend; everything else is wiring them to the frontend.

1. **Computer Vision** — detects and labels food items in the image.
2. **Weight Calculator** — estimates portion weight (grams) per item.
3. **Database RAG (ranked)** — retrieves and re-ranks matching nutrition records.
4. **Nutrition / Calories Calculator** — computes calories + macros and persists the meal.
5. **Advisor** — reads meal history and returns grounded recommendations.

## 6. Agent I/O contracts

All agents share one envelope so the orchestrator can route, gate on confidence, and log cost uniformly:

```jsonc
{
  "agent": "vision",
  "session_id": "uuid",
  "status": "ok | needs_confirmation | error",
  "confidence": 0.87,          // overall agent confidence, 0–1
  "data": { /* agent-specific, below */ },
  "error": null
}
```

**1. Vision** — in: `{ "image_url": "...", "session_id": "..." }`
```jsonc
"data": {
  "items": [
    {
      "item_id": "i1",
      "label": "grilled chicken breast",
      "confidence": 0.91,
      "bbox": [x, y, w, h],
      "alternates": [{ "label": "turkey breast", "confidence": 0.34 }]
    }
  ]
}
```

**2. Weight** — in: `{ "image_url", "items": [{ "item_id", "label" }] }`
```jsonc
"data": {
  "items": [
    { "item_id": "i1", "label": "grilled chicken breast",
      "grams": 145, "confidence": 0.62,
      "method": "model | reference_object | user_entered" }
  ]
}
```

**3. RAG (match + rank)** — in: `{ "items": [{ "item_id", "label" }] }`
```jsonc
"data": {
  "items": [
    {
      "item_id": "i1",
      "query_label": "grilled chicken breast",
      "matches": [
        { "food_id": "usda:171077", "name": "Chicken, broiler, breast, grilled",
          "source": "usda", "score": 0.88 }
      ],
      "selected_food_id": "usda:171077",
      "confidence": 0.88
    }
  ]
}
```

**4. Nutrition** — in: `{ "user_id", "session_id", "items": [{ "item_id", "food_id", "grams" }] }`
```jsonc
"data": {
  "meal_id": "uuid",
  "totals": { "calories": 412, "protein_g": 58, "carbs_g": 2, "fat_g": 18 },
  "items": [
    { "item_id": "i1", "calories": 240, "protein_g": 45, "carbs_g": 0, "fat_g": 6 }
  ]
}
```

**5. Advisor** — in: `{ "user_id", "window_days": 7, "current_meal_id": "uuid?" }`
```jsonc
"data": {
  "insights": [
    { "type": "trend | gap | suggestion",
      "message": "Protein's been low 4 of the last 7 days.",
      "evidence": { "metric": "protein_g", "avg": 41, "target": 90 } }
  ],
  "disclaimer": "Informational, not medical advice."
}
```

Rule: every numeric estimate carries a confidence so the UI and the gate (§8) can act on it, and so corrections (§9) have something to override.

## 7. Nutrition data source

- **Primary (P0): USDA FoodData Central (FDC).** Free public API, U.S.-government **public-domain** data, broad coverage of foundation foods, SR Legacy, and prepared foods (FNDDS). No per-call cost (marginal cost = model cost only) and **no license obligations** — so P0 stays clean.
- **Caching:** matched records are cached in a local `foods` table (§10) so the RAG agent ranks over our own copy and we don't re-hit the API per scan.
- **Later (P1/P2): Open Food Facts** for packaged/barcoded products — deferred on purpose. It's **ODbL**-licensed (attribution + share-alike), which only bites once we open-source (§13), so it stays out of the MVP to avoid carrying license obligations early.

## 8. Confidence & uncertainty handling

Each agent's `confidence` drives a gate:

| Band | Threshold | Behavior |
|---|---|---|
| High | ≥ 0.80 | Auto-accept, proceed silently |
| Medium | 0.50–0.79 | Accept but flag in UI as "tap to confirm" |
| Low | < 0.50 | Block auto-flow; require user confirmation/correction before nutrition is computed |

Weight estimation is expected to sit in the medium band often, so the MVP lets the user confirm/override grams rather than trusting a shaky guess. Low-confidence vision items show their `alternates` so the user picks instead of retyping.

## 9. Manual correction flow

Every agent output is user-editable, and corrections write back to the meal record:

1. **Relabel** a misidentified item (pick from `alternates` or search) → re-runs RAG + nutrition for that item only.
2. **Swap the food match** (choose a different `food_id` from `matches`) → recomputes nutrition for that item.
3. **Adjust grams** → recomputes nutrition for that item.

Each correction is logged to a `corrections` table (§10) with old/new values — this becomes the feedback signal for evaluation (§18) and any future model tuning. Corrected items set `was_corrected = true` so eval can separate model accuracy from human-assisted accuracy.

---

## 10. Supabase schema
This is the target production schema. The current repo still uses SQLite. Do not migrate from SQLite to Supabase unless the current task explicitly asks for it and the human approves the schema/deployment change.
Every user-owned table has RLS. `foods` is global public reference (read-only to authenticated users, no user scope). `meals`, `agent_runs`, `corrections`, and `advice` scope directly by an owning `user_id`; `meal_items` has no `user_id` and scopes **through its parent meal**. Explicit policies follow the schema.

```sql
-- meals: one logged meal
meals (
  id            uuid primary key default gen_random_uuid(),
  user_id       uuid references auth.users not null,
  session_id    uuid not null,
  image_url     text,
  status        text default 'draft',          -- draft | confirmed
  total_calories  numeric,
  total_protein_g numeric,
  total_carbs_g   numeric,
  total_fat_g     numeric,
  created_at    timestamptz default now()
)

-- meal_items: one detected food within a meal
meal_items (
  id              uuid primary key default gen_random_uuid(),
  meal_id         uuid references meals on delete cascade,
  label           text,
  food_id         text,                         -- e.g. 'usda:171077'
  grams           numeric,
  calories        numeric,
  protein_g       numeric,
  carbs_g         numeric,
  fat_g           numeric,
  cv_confidence     numeric,
  weight_confidence numeric,
  match_confidence  numeric,
  was_corrected   boolean default false
)

-- foods: cached nutrition reference (per 100g)
foods (
  id          text primary key,                 -- 'usda:171077' | 'off:<barcode>'
  source      text,                             -- usda | off
  name        text,
  per_100g    jsonb,                            -- { calories, protein_g, carbs_g, fat_g, ... }
  updated_at  timestamptz default now()
)

-- agent_runs: powers cost + latency instrumentation and eval
agent_runs (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid references auth.users not null,
  session_id  uuid,
  meal_id     uuid,
  agent_name  text,
  model       text,                             -- which OpenRouter model
  tokens_in   int,
  tokens_out  int,
  cost_usd    numeric,
  latency_ms  int,
  created_at  timestamptz default now()
)

-- corrections: human-in-the-loop feedback log
corrections (
  id            uuid primary key default gen_random_uuid(),
  meal_item_id  uuid references meal_items on delete cascade,
  field         text,                           -- label | food_id | grams
  old_value     text,
  new_value     text,
  user_id       uuid references auth.users,
  created_at    timestamptz default now()
)

-- advice: optional, persisted advisor outputs
advice (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid references auth.users,
  meal_id     uuid,
  type        text,
  message     text,
  created_at  timestamptz default now()
)
```

**RLS policies**

```sql
-- direct owner scoping (tables that carry user_id)
alter table meals       enable row level security;
alter table agent_runs  enable row level security;
alter table corrections enable row level security;
alter table advice      enable row level security;

create policy owner_meals       on meals       using (user_id = auth.uid()) with check (user_id = auth.uid());
create policy owner_agent_runs  on agent_runs  using (user_id = auth.uid()) with check (user_id = auth.uid());
create policy owner_corrections on corrections using (user_id = auth.uid()) with check (user_id = auth.uid());
create policy owner_advice      on advice      using (user_id = auth.uid()) with check (user_id = auth.uid());

-- meal_items: no user_id column → scope through the parent meal
alter table meal_items enable row level security;
create policy owner_meal_items on meal_items
  using      (exists (select 1 from meals m where m.id = meal_items.meal_id and m.user_id = auth.uid()))
  with check (exists (select 1 from meals m where m.id = meal_items.meal_id and m.user_id = auth.uid()));

-- foods: global reference, read-only to any authenticated user
alter table foods enable row level security;
create policy read_foods on foods for select using (auth.role() = 'authenticated');
```

## 11. API endpoints

REST backend the web UI calls:

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/scan` | Upload image → run pipeline → return `session_id` + draft meal |
| `GET` | `/meals/{id}` | Fetch a meal (items, totals, confidences) |
| `PATCH` | `/meals/{id}/items/{item_id}` | Apply a correction (relabel / re-match / re-weigh) |
| `POST` | `/meals/{id}/confirm` | Finalize a draft meal into history |
| `DELETE` | `/meals/{id}` | Delete a meal + its items (cascades; backs the §12 right-to-delete) |
| `GET` | `/history?window=7d` | List the user's logged meals |
| `GET` | `/advice?window=7d` | Run/fetch advisor output |
| `GET` | `/costs?session_id=` | Per-session / per-item cost from `agent_runs` (eval view) |

---

## 12. Data, privacy & safety

Dietary/health data is sensitive and a Concierge-track requirement, so it's first-class scope.

- Meal history belongs to the user; per-user isolation via Supabase RLS.
- Only the data needed for a step enters a model prompt — no broad history dumps to third-party inference except the scoped advisor call.
- Nutrition output is informational, not medical advice; the advisor avoids diagnostic claims (`disclaimer` field).
- User can view and delete their own logged meals.

## 13. Scope boundaries

**In scope (MVP)**
- Five backend agents working end-to-end on a fixed sample-meal set.
- Supabase-backed meal history (save + read back) + correction logging.
- Single OpenRouter routing layer with model swapping.
- Per-session and per-item cost instrumentation + a short model comparison.
- Web UI running the full flow with manual correction.

**Out of scope (deferred on purpose)**
- **Open-sourcing** — held off. When we do, we'll separately protect the core (some engines moved to compiled/library form before any public release).
- Native mobile app render (web UI ships first).
- Redis / heavier caching (only once data volume justifies it).
- Custom-trained vision models, social features, long-horizon personalization.

## 14. MVP priority (P0 / P1 / P2)

**Submission target = all five agents live.** P0 is an integration-first *checkpoint*, not the submission scope. The five-stage pipeline contract (§6) exists from day one; in P0 two stages run in a degraded mode behind the same envelope — the **weight** stage in `user_entered` mode and the **advisor** off — so the architecture is five-agent throughout, and P1 brings those stages fully online for the judged demo. This keeps the "five specialized agents" pitch (§3) honest: the contract and orchestration are real from the start, only two stages start stubbed.

**P0 — demo-critical checkpoint (target: Jul 2–3).** The thinnest honest vertical slice that proves integration end-to-end:
- `POST /scan` → Vision labels items → RAG top-1 match → nutrition computed → saved to history → shown in web UI.
- **Weight stage runs in `user_entered` mode** (same contract, `method: "user_entered"`) — real estimation is the first P1 upgrade, not a missing agent.
- Single OpenRouter routing + `agent_runs` cost logging.
- Manual **relabel** correction (so a wrong CV guess never blocks the demo).
- Sample eval set + item-detection and calorie-error numbers.

**P1 — strong demo, do once P0 is stable:**
- Weight agent as a real estimation step.
- Ranked RAG (beyond top-1) with re-ranking.
- Advisor agent over history.
- Model-swap cost comparison across 2+ models.

**P2 — stretch / post-deadline:**
- Full confidence-gated auto-vs-confirm UX.
- Open Food Facts / packaged-food (barcode) support — deferred to keep P0 license-clean (its ODbL share-alike interacts with the open-source decision, §13).
- Redis caching, native app render, open-source + core-compile.

**P0 demo script (the happy path to record):**

1. **Sign in** as the demo user (Supabase auth) → land on an empty history.
2. **Scan** a sample meal:
   ```bash
   curl -X POST $API/scan -H "Authorization: Bearer $JWT" \
     -F image=@data/sample_meals/chicken_rice.jpg
   # → { "session_id": "...", "meal_id": "...", "status": "draft" }
   ```
3. **Show the draft:** UI renders detected items with confidence badges — e.g. "grilled chicken breast" 0.91 (green), "white rice" 0.78 (amber, "tap to confirm").
4. **Correct one item** to prove the human-in-the-loop:
   ```bash
   curl -X PATCH $API/meals/$MEAL/items/$ITEM -H "Authorization: Bearer $JWT" \
     -H "Content-Type: application/json" -d '{"label":"steamed jasmine rice"}'
   # → re-runs RAG + nutrition for that item; was_corrected = true
   ```
5. **Enter weight** per item (P0 `user_entered` mode) → nutrition recomputes; meal totals update live.
6. **Confirm:** `POST /meals/$MEAL/confirm` → status `confirmed`, meal appears in history.
7. **Show the cost:** `GET /costs?session_id=$SESSION` → per-item and per-session USD pulled from `agent_runs`. This is the money shot for the agentic + cost-aware story.

Run end-to-end, this *is* the entire P0 claim. Everything in P1 makes a step smarter, not the demo longer.

## 15. Tech stack

- **Backend:** Python agents (vision → weight → RAG → nutrition → advisor) as a pipeline + REST API.
- **Inference:** OpenRouter (single API, swappable models).
- **Data:** Supabase (auth + meal history + nutrition cache + run logs); Redis deferred.
- **Frontend:** Web UI first (upload → results → history → advice), native render later.

## 16. Latency & async execution strategy

FoodPal treats the five agents as a **dependency graph**, not a strictly sequential chain — the orchestrator runs independent steps concurrently to keep the scan response fast.

- **Vision runs first** — every downstream agent needs its detected food labels.
- **Weight estimation and RAG retrieval run concurrently** (`asyncio.gather`) once labels exist; neither depends on the other.
- **Nutrition calculation** runs once both weight and the food match are available — it's the join point of the two parallel branches.
- **Advisor runs in the background after the meal is saved** — it reads history and never blocks the scan result the user is waiting on.
- **Cost / agent-run logging is non-blocking** — writes to `agent_runs` (§10) are fire-and-forget so instrumentation never adds latency to the request path.
- **Scaling:** under higher traffic, `POST /scan` (§11) enqueues to a worker queue with workers autoscaled on queue depth; the API returns a `session_id` immediately and the UI polls (or subscribes via Supabase realtime) for the result.

Critical path to first result = **Vision → max(Weight, RAG) → Nutrition**, not the sum of all five. Advisor and logging sit off the critical path, so the user sees nutrition as soon as the join completes.

## 17. GitHub repo structure
Note: This is the target structure after cleanup/migration, not the current repository layout. For the current MVP, do not refactor the existing Flask single-file app into this structure unless explicitly assigned in a task.
```
foodpal/
├── README.md
├── docs/
│   └── SCOPE.md                 # this document
├── backend/
│   ├── api/                     # REST endpoints (§11)
│   ├── orchestrator/            # pipeline + confidence gate (§8)
│   ├── agents/
│   │   ├── vision.py
│   │   ├── weight.py
│   │   ├── rag.py
│   │   ├── nutrition.py
│   │   └── advisor.py
│   ├── routing/
│   │   └── openrouter_client.py # single call site + cost logging
│   ├── core/                    # candidate for compiled lib before OSS (§13)
│   ├── db/                      # Supabase client, schema, migrations (§10)
│   └── data_sources/            # USDA FDC (MVP); Open Food Facts deferred to P1/P2 (§7)
├── frontend/                    # web UI
├── eval/
│   ├── dataset/                 # ground-truth sample meals
│   ├── run_eval.py              # metrics (§18)
│   └── results/
└── data/
    └── sample_meals/            # demo images
```

## 18. Evaluation plan

A small **ground-truth set of ~20–30 meal photos**, each labeled with true items, portions (grams), and calories. Metrics at three levels:

**Per-agent**
- Vision: item-detection **precision / recall / F1** vs. ground-truth labels.
- Weight: **MAE / MAPE** on grams.
- RAG: **top-1 / top-3 match accuracy** against the correct food record.

**End-to-end**
- **Calorie error** (MAE / MAPE) for the whole meal — the headline number.
- Macro error (protein/carbs/fat).
- **Correction rate**: fraction of items a user had to fix (from the `corrections` table) — measures trust, not just accuracy.

**Cost (powered by `agent_runs`)**
- **Cost per session** (full scan → logged meal → advice).
- **Cost per item scanned** (marginal cost of one food item).
- Same eval re-run across ≥2 swapped models → find the cheapest model that holds accuracy per agent.

Eval is automated (`eval/run_eval.py`) so the model-swap comparison reruns with one command and the results table goes straight into the submission.

## 19. Timeline (June 20 release → July 6 submission)

**Timeline assumptions**
- Project release / build start: **June 20, 2026**.
- Submission deadline: **July 6, 2026 · 11:59 PM PT**.
- Existing before the final compliance sprint: web UI, Flask prototype, image-upload flow, and API keys.
- Remaining work is **not starting from zero**. The goal is to make the existing prototype match the project rules: env-only secrets, secure auth, user-scoped data, USDA-only nutrition for MVP, agent-style I/O envelope, manual correction, history, cost logging, demo/eval evidence, and submission notes.
- Priority order: **P0 demo stability + rule compliance > P1 agent quality > P2 stretch**. Do not refactor the app into a new architecture during the deadline window unless the current task explicitly requires it.

## 20. Success criteria / demo

A working end-to-end run: scan a meal → see recognized items with portions and confidence → correct one item → accurate-enough nutrition saved to history → one grounded piece of advice. Alongside it, the cost table (per session, per item) across ≥2 swapped models, proving the routing design does what it claims.

## 21. Kaggle submission checklist

- [ ] One project, one track (Concierge Agents).
- [ ] Team confirmed (1–4 participants).
- [ ] Working end-to-end demo (recorded).
- [ ] Eval results: accuracy + correction rate + cost/model comparison.
- [ ] Privacy/data-handling notes included.
- [ ] Submitted before **July 6, 2026 · 11:59 PM PT**.

---

