# Task 003 — Auth / Password Safety + Secret Handling

## Goal
Make credential and secret handling safe: real password hashing and no usable
hardcoded secrets. Complements Task 002, which explicitly left auth and
SECRET_KEY behavior alone.

## Branch
Work on `ai/auth-password-safety`. Do not commit directly to the default branch
(`main` or `master`).

## Human review required
This is an auth change. Before editing, Codex must explain the migration plan
for users created with the old password format.

Pinning `werkzeug` in `requirements.txt` is a dependency-management change;
flag it in the plan. If Flask already installs Werkzeug transitively and the
project does not need an explicit pin, explain that and ask before modifying
`requirements.txt`.

## Already-applied note
Some of this may already be fixed from earlier manual edits or prior AI
changes. If so, confirm and skip that part. Do not revert to SHA-256-only
password handling. Report what was already done.

## Scope
`app.py` and, only if needed, `requirements.txt`.

## Required changes
1. **Password hashing via Werkzeug** (PROJECT_SPEC engineering rules,
   CLAUDE.md tripwire):
   - New password hashes must use `werkzeug.security.generate_password_hash`.
   - Login verification must use `werkzeug.security.check_password_hash` for
     new hashes.
   - Existing users created under the old `salt$sha256` format must still be
     able to log in through a clearly marked legacy fallback.
   - On successful legacy login, rehash the password with Werkzeug and update
     the stored password hash so the account is migrated automatically.
   - If `hashlib` / `sha256` remains, it must only be used inside the legacy
     verification/migration path. Do not use it for new passwords.
2. **SECRET_KEY — no shipped known secret:**
   - Read `SECRET_KEY` from the environment.
   - If it is missing, generate a random per-process key and log a clear
     warning.
   - Do not fall back to a hardcoded literal such as
     `"foodpal-dev-secret-key-2024"`.
   - Do not print the generated secret value.
3. **Secret hygiene:**
   - Confirm no secret, API key, token, or password is printed, logged, or
     written to disk anywhere.
   - Do not expose secret values in error messages.

## Do not change
- Do not change database schema.
- Do not change endpoint contracts.
- Do not edit templates or frontend JavaScript.
- Do not add any dependency other than an explicitly approved Werkzeug pin.
- Do not weaken the existing input validation in register/login.
- Do not refactor unrelated code.

## Verification
Must all pass:

```bash
python -m py_compile app.py

# These should be PRESENT:
grep -n "generate_password_hash\|check_password_hash" app.py
grep -n "legacy" app.py

# This should return NOTHING:
grep -n "foodpal-dev-secret-key" app.py

# If hashlib/sha256 remains, it must be legacy-only. Inspect the lines:
grep -n "hashlib\|sha256" app.py
```

Windows PowerShell alternatives:

```powershell
python -m py_compile app.py

# These should be PRESENT:
Select-String -Path app.py -Pattern "generate_password_hash|check_password_hash"
Select-String -Path app.py -Pattern "legacy"

# This should return NOTHING:
Select-String -Path app.py -Pattern "foodpal-dev-secret-key"

# If these appear, they must be legacy-only:
Select-String -Path app.py -Pattern "hashlib|sha256"
```

Manual checks:
1. Register a new user, log out, log back in — must succeed.
2. Existing users created under the old SHA-256 format should still log in via
   legacy fallback.
3. After successful legacy login, confirm the stored hash has been upgraded to
   Werkzeug format.
4. Confirm no secret values are printed in terminal logs.

## Definition of done
Verification passes, old demo users are not broken, new passwords use
Werkzeug, legacy hashes are migrated on successful login, no known fallback
SECRET_KEY remains, and the report states what changed, what was already done,
and any dependency decision about Werkzeug.
