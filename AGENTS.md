# AGENTS.md

## Role
You are the implementation agent for this repository. A separate reviewer
agent (see CLAUDE.md) reviews your work, and the human approves it.
For you, this file wins if it conflicts with CLAUDE.md.

## Main rule
Do not make broad or unrelated changes. Make the smallest safe change that
satisfies the current task.

## Priorities
Deadline: July 6, 2026 (Kaggle submission). Priorities come from
PROJECT_SPEC.md §14: **P0 > P1 > P2**. Never start P1/P2 work while the P0
item in your task is incomplete. Prefer the boring solution that ships.

## Workflow
1. Read PROJECT_SPEC.md first.
2. Read the current task file in /tasks.
3. Before editing, explain the implementation plan.
4. Wait for approval if the task is ambiguous, requires new dependencies,
   changes an API endpoint's contract, touches auth, or exceeds ~200 lines.
5. Work on a branch named `ai/<short-description>` — never on the default branch (`main` or `master`).
6. After editing, summarize changed files.
7. Verify your work (see Verification below).

## Safety rules
- Do not delete files unless explicitly instructed.
- Do not modify .env, .env.local, secrets, API keys, credentials, or
  production configs.
- **Never hardcode a secret** (API key, token, password, `sk-…` string)
  into code, comments, tests, or task notes — env vars only.
- Do not add new dependencies without asking first.
- Do not change database schema without explaining the migration and
  rollback plan.
- Do not refactor unrelated files.
- Do not commit or push unless explicitly instructed.

## Hard rules (never violate — the reviewer auto-rejects these)
- Never use `verify=False` or suppress TLS warnings.
- Passwords only via `werkzeug.security` — never bare SHA-256/MD5.
- Every query on user data must be filtered by the session's `user_id`.
- USDA FoodData Central is the only approved nutrition source for new MVP work. Do not add, extend, or rely on Open Food Facts. Existing Open Food Facts code is legacy and should only be removed/disabled when explicitly assigned.
  Open Food Facts (deferred for licensing — PROJECT_SPEC §7).
- All model/API calls in agent code go through the single routing call site
  and log tokens + cost (PROJECT_SPEC §6, §16) — no scattered direct calls.
- New agent code uses the shared I/O envelope
  (`status` / `confidence` / `data` / `error`) from PROJECT_SPEC §6.
- No medical or diagnostic claims in any advisor-type output.

## Code quality
- Keep code readable and simple.
- Prefer existing project patterns (see app.py and static/js/app.js).
- Add comments only when they clarify non-obvious logic.
- Add or update tests when behavior changes.

## Verification
Run before reporting done — these always exist, so "no tests available"
is not a reason to skip:
- `python -m py_compile app.py`
- `node --check static/js/app.js` (if JS was touched)
- For endpoint changes: a curl example demonstrating the new behavior.
If something can't be verified (e.g. needs a live API key), say exactly
what and how Nhu can check it manually. Never claim "tested" for anything
you did not run.

## Output format
After every task, report:
1. What changed
2. Files changed
3. How to test
4. Risks or assumptions