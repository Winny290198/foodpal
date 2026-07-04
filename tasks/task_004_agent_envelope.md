# Task 004 — Agent Envelope + Confidence Fields

## Goal
Introduce the shared agent I/O envelope and per-item confidence
(PROJECT_SPEC §6, §8) so downstream features such as correction gates and
confidence badges have something to act on. Additive only — must not break the
existing frontend contract.

## Branch
Work on `ai/agent-envelope`. Do not commit directly to the default branch
(`main` or `master`).

## Scope
`app.py` only. The backend produces the data; the UI consumes it in Task 006a.

## Required changes
1. **Per-item confidence from vision:**
   - Update `identify_ingredients` to ask the model for a confidence per item.
   - Extend JSON parsing to accept objects like
     `{ "name": "...", "confidence": 0.0-1.0 }` while still accepting plain
     strings for backward compatibility.
   - If confidence is absent or unparseable, default it safely, for example
     `0.5`; never crash.
   - Add `confidence` to each item in `build_analysis`.
2. **Demo mode consistency:**
   - Demo mode must also include `confidence` fields so the UI/test path
     behaves consistently without an API key.
3. **Envelope shape:**
   - Add the standard fields from PROJECT_SPEC §6 to the analyze result at the
     top level, additively:
     - `status`: `"ok" | "needs_confirmation" | "error"`
     - `confidence`: overall confidence, for example the minimum item
       confidence or a clearly documented aggregate.
   - Keep existing fields such as `items`, `total_kcal`, `mode`, `image_url`,
     etc. exactly as they are so the current frontend keeps working unchanged.
4. **Confidence gate seed** (PROJECT_SPEC §8):
   - Set `status = "needs_confirmation"` when any item's confidence is below a
     threshold constant, for example `0.5`; otherwise `"ok"`.
   - No behavior change beyond returning the field. The UI reacts in Task 006a.

## Do not change
- Do not remove or rename any existing response field.
- Do not change endpoints, schema, templates, or frontend JavaScript.
- Do not change the vision provider; routing is Task 007a.
- Do not add dependencies.
- Do not refactor unrelated code.

## Verification
Must all pass:

```bash
python -m py_compile app.py

# These should be PRESENT:
grep -n '"confidence"' app.py
grep -n '"status"' app.py
```

Windows PowerShell alternatives:

```powershell
python -m py_compile app.py
Select-String -Path app.py -Pattern '"confidence"'
Select-String -Path app.py -Pattern '"status"'
```

Manual checks:
1. Run demo mode and confirm JSON includes top-level `status`, top-level
   `confidence`, and item-level `confidence`.
2. Run AI mode and confirm the same fields exist.
3. Confirm the existing UI still renders results normally.

## Definition of done
Verification passes, response is backward-compatible, demo and AI mode both
return confidence fields, only `app.py` changed, and the report notes the
chosen default confidence and threshold values.
