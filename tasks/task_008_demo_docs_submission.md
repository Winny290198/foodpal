# Task 008 — Demo / Docs / Submission

## Relationship to the rest of the task set

This is the final task after:

```text
005a → Orchestrator + Vision
005b → Weight + RAG + Nutrition + USDA Macros
005c → Advisor Agent
006  → Manual Correction
007  → Brain Metadata + Cost Logging + OpenRouter
008  → Demo / Docs / Submission
```

Task 008 makes FoodPal easy to understand, run, demo, and submit.

This task should not add major new features.

## Goal

Prepare the project for judging/submission by adding clear documentation and demo evidence.

The final submission should clearly explain:

- what FoodPal does
- why it fits the Concierge Agents track
- the five-agent architecture
- what each agent's brain is
- how USDA RAG/tool lookup works
- how correction/human-in-the-loop works
- how cost/brain metadata works
- how to run and test the demo
- known limitations and privacy notes

## Branch

Work on:

```text
ai/demo-docs-submission
```

Do not commit directly to the default branch (`main` or `master`).

## Scope

Allowed files:

- `README.md`
- `PROJECT_SPEC.md` only for light polishing if needed
- files under `docs/`
- optional small text files for demo/eval notes

Recommended new files:

```text
docs/demo_script.md
docs/architecture.md
docs/agent_pipeline.md
docs/evaluation_notes.md
docs/privacy_security.md
docs/known_limitations.md
docs/submission_checklist.md
```

Do not edit:

- `app.py`
- `static/js/app.js`
- database schema
- dependencies
- auth
- routes
- templates

No major code changes in this task.

## Accuracy rule (read before writing)

Every statement in these docs must match the **actual current code**, not the
task descriptions or intentions. Before documenting provider defaults, field
names, endpoints, or "tested" claims, open `app.py` / the relevant file and
confirm. Where the code and a task file disagree, the code wins and the doc
describes the code. If something was not verified, say "not verified yet."

## Required changes

### 1. Update `README.md`

README should include:

- short project summary
- target track: Concierge Agents
- main demo flow
- current features
- five-agent pipeline
- setup instructions
- environment variables
- how to run locally
- how to use demo mode
- how to test correction flow
- how to view brain/cost evidence
- known limitations
- submission notes

README should be honest about limitations.

Do not claim features that are not implemented.

### 2. Add architecture documentation

Create:

```text
docs/architecture.md
```

It should explain the system at a high level:

```text
Frontend
↓
Flask backend
↓
FoodPal orchestrator
↓
Vision → Weight → RAG → Nutrition → Advisor
↓
USDA lookup, correction, run_metrics, agent_runs
```

Include a simple text diagram.

### 3. Add agent pipeline documentation

Create:

```text
docs/agent_pipeline.md
```

Explain each agent:

```text
Vision Agent
- brain_type: multimodal_model
- provider: whatever the app is actually configured to use (see note below)
- job: identify food items from image

Weight Agent
- brain_type: heuristic
- job: assign grams using heuristic/default/user correction

RAG Agent
- brain_type: tool_retrieval
- tool: USDA FoodData Central
- job: match item labels to USDA records

Nutrition Agent
- brain_type: deterministic_calculator
- job: compute calories and macros from grams × per-100g fields

Advisor Agent
- brain_type: rule_based
- job: safe meal-level guidance
- disclaimer: Informational only, not medical advice.
```

Make clear that not every agent calls an LLM.

FoodPal is a hybrid agent pipeline.

**Provider accuracy:** describe the Vision provider exactly as Task 007
implemented it. If 007 made OpenRouter the single routing call site, do NOT
call it "optional" — say OpenRouter is the route and note any fallback
truthfully. If OpenAI remains the default with OpenRouter as an alternate, say
that instead. Match the code.

**Field-name accuracy:** the `brain_type`, `run_metrics`, and cost/metadata
field names used in these docs must be the exact names emitted by the Task 007
code. If the implementation used different names, use the real ones — do not
document idealized names.

### 4. Add demo script

Create:

```text
docs/demo_script.md
```

It should give a step-by-step demo flow:

1. Start the app.
2. Open the website.
3. Upload a meal image or use demo mode.
4. Show detected items.
5. Show calories/macros.
6. Show Advisor output.
7. Show five agents in response/evidence.
8. Correct one wrong label or grams.
9. Show recalculated calories/macros/totals.
10. Show `run_metrics` / brain metadata / cost evidence (use the real field
    names and the real endpoint, e.g. `/costs`, as implemented in 007).
11. Describe model routing as it actually works in 007 (state whether
    OpenRouter is the default route or an alternate — do not assume "optional").

Include a short voiceover script for a 2–3 minute demo video.

### 5. Add evaluation notes

Create:

```text
docs/evaluation_notes.md
```

Include:

- how to run `eval/compare_models.py`
- what it measures
- what model comparison means
- what evidence to collect manually
- sample table format

Do not fabricate eval results.

If live OpenRouter was not tested yet, say so clearly.

### 6. Add privacy and security notes

Create:

```text
docs/privacy_security.md
```

Mention:

- API keys are read from environment variables
- API keys are not stored in responses
- raw prompts/model responses are not exposed in agent evidence
- correction does not persist to DB in Task 006
- cost logs store sanitized metadata only
- no medical diagnosis
- Advisor is informational only, not medical advice
- known privacy limitation: uploaded food images may be sent to the configured vision provider
- known privacy limitation: meal history is stored server-side (SQLite) and
  there is currently no user-facing delete/export of stored history
  (right-to-delete is not implemented yet) — state this honestly rather than
  implying full data control

### 7. Add known limitations

Create:

```text
docs/known_limitations.md
```

Include honest limitations:

- portion/weight estimation is heuristic, not true visual weighing
- USDA matching may be imperfect
- macros may be partial when USDA fields are missing
- Advisor is rule-based and not medical advice
- OpenRouter live smoke test should be run with a real key
- local TLS/network issues may affect live provider calls
- no persistent correction history/draft-confirm flow yet
- no user-facing delete of stored meal history yet (right-to-delete pending)
- UI is functional but not fully polished

### 8. Add submission checklist

Create:

```text
docs/submission_checklist.md
```

Include:

- repo pushed to GitHub
- README complete
- demo script complete
- architecture docs complete
- environment variables documented
- local demo tested
- demo mode tested
- correction flow tested
- `/costs` tested
- OpenRouter smoke test if key is available
- screenshots/video recorded
- known limitations included
- no secrets committed

### 9. Optional `PROJECT_SPEC.md` polish

If needed, lightly update `PROJECT_SPEC.md` so it matches the current implementation.

Do not rewrite the whole file.

Only fix stale or misleading statements.

### 10. No fake claims

Documentation must not claim:

- real visual weight estimation if Weight Agent is heuristic
- medical advice
- perfect nutrition accuracy
- persistent correction history
- a user-facing delete/right-to-delete that is not implemented
- all five agents call LLMs
- a specific vision provider default that does not match the code
- OpenRouter live test passed unless it actually passed
- model comparison numbers, screenshots, or demo results that were not actually produced

## Verification

Run:

```bash
git status
```

PowerShell checks (docs must not leak secrets, and referenced files must exist):

```powershell
# No secrets pasted into docs (inspect any match; keys/tokens must not appear):
Select-String -Path README.md,PROJECT_SPEC.md,docs/*.md -Pattern "sk-[A-Za-z0-9]|OPENAI_API_KEY\s*=\s*sk|Bearer [A-Za-z0-9]"
# Referenced files exist:
Test-Path docs/architecture.md, docs/agent_pipeline.md, docs/demo_script.md, docs/evaluation_notes.md, docs/privacy_security.md, docs/known_limitations.md, docs/submission_checklist.md
```

Manual review:

1. README exists and explains FoodPal clearly.
2. `docs/` folder exists.
3. Demo script exists.
4. Architecture doc exists.
5. Agent pipeline doc explains five agents and brain types.
6. Privacy/security doc exists.
7. Known limitations doc exists.
8. Submission checklist exists.
9. No code files were modified unless explicitly justified.
10. No secrets/API keys are included.
11. Docs are honest and do not overclaim.
12. Links or file references are correct.
13. Provider/default and metadata field names in the docs match `app.py`.

## Definition of done

Task is done when:

1. README is submission-ready.
2. Demo script is ready for recording.
3. Architecture and agent pipeline docs explain the system.
4. Privacy/security notes are included.
5. Known limitations are included.
6. Submission checklist is included.
7. Documentation matches the current implementation (verified against `app.py`,
   not against task files).
8. No secrets are committed.
9. Claude review has no Must Fix items.