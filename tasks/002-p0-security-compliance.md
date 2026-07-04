# Task 002 — P0 Security and Rule Compliance Patch

## Goal

Fix the smallest set of P0 security and project-rule compliance issues before adding new features.

This task exists because the current code does not fully match `PROJECT_SPEC.md` and `CLAUDE.md` rules yet.

## Branch

Work on `ai/p0-security-patch`.

Do not commit directly to the default branch (`main` or `master`).

## Scope

Edit `app.py` only.

## Already-applied note

Some of these may already be fixed from earlier manual edits or prior AI changes.

If a fix is already present, confirm it and skip it. Do not undo it, re-add the old behavior, or duplicate it.

Report which items were already done.

## Required fixes

### 1. Remove insecure TLS settings

Remove `verify=False` from all outbound `requests` calls:

- OpenAI vision
- USDA
- Open Food Facts

Expected: 3 call sites if still present.

### 2. Remove urllib3 warning suppression

Remove:

- `import urllib3`
- `urllib3.disable_warnings(...)`

Do not suppress TLS warnings globally.

### 3. Remove the `.api_key` file mechanism

Remove the local disk API-key loading mechanism:

- Remove `KEY_FILE`
- Remove `load_saved_key`
- Remove the module-level `stored_api_key`

`get_api_key()` should read only from:

```python
os.environ.get("OPENAI_API_KEY")
```

Do not read API keys from `.api_key` or any other local file.

### 4. Load USDA key from environment

Load USDA key using:

```python
USDA_API_KEY = os.environ.get("USDA_API_KEY", "DEMO_KEY")
```

Add a comment noting that `DEMO_KEY` is a public, rate-limited USDA fallback, not a secret, so it does not violate the no-hardcoded-keys rule.

### 5. Make nutrition lookup USDA-only for MVP

Per `PROJECT_SPEC.md` §7, MVP nutrition lookup should use USDA only.

In `lookup_nutrition()`:

- Return the USDA result only.
- Remove the `openfoodfacts_lookup` fallback call.
- Leave `openfoodfacts_lookup` defined but unused.
- Add a comment marking Open Food Facts as deferred per `PROJECT_SPEC.md` §7.
- Do not delete `openfoodfacts_lookup`.

### 6. Change Flask debug mode

Debug mode should be enabled only when:

```python
os.environ.get("FLASK_DEBUG") == "1"
```

Do not run with `debug=True` by default.

Leave host and port unchanged.

## Do not change

- Do not change password hashing in this task.
- Do not change `SECRET_KEY` behavior in this task.
- Do not change database schema.
- Do not edit templates.
- Do not edit frontend JavaScript.
- Do not add dependencies.
- Do not refactor unrelated code.
- Do not change endpoint contracts.

## Verification

Must pass:

```bash
python -m py_compile app.py
```

These should return no matches:

```bash
grep -n "verify=False" app.py
grep -n "urllib3" app.py
grep -n "KEY_FILE\|load_saved_key\|stored_api_key" app.py
grep -n "debug=True" app.py
```

These should be present:

```bash
grep -n 'os.environ.get("OPENAI_API_KEY")' app.py
grep -n 'os.environ.get("USDA_API_KEY"' app.py
grep -n 'FLASK_DEBUG' app.py
```

If running in Windows PowerShell, use these instead.

These should return no output:

```powershell
Select-String -Path app.py -Pattern "verify=False"
Select-String -Path app.py -Pattern "urllib3"
Select-String -Path app.py -Pattern "KEY_FILE|load_saved_key|stored_api_key"
Select-String -Path app.py -Pattern "debug=True"
```

These should return output:

```powershell
Select-String -Path app.py -Pattern 'os.environ.get\("OPENAI_API_KEY"\)'
Select-String -Path app.py -Pattern 'os.environ.get\("USDA_API_KEY"'
Select-String -Path app.py -Pattern "FLASK_DEBUG"
```

`lookup_nutrition()` must no longer call `openfoodfacts_lookup`.

## Definition of done

All verification commands pass, only `app.py` changed, and the report lists:

1. What changed
2. Which items were already done
3. Changed files
4. How to test
5. Risks or assumptions