# Submission Checklist

## Repo And Docs

- [ ] Repo pushed to GitHub.
- [ ] README complete.
- [ ] Architecture doc complete.
- [ ] Agent pipeline doc complete.
- [ ] Demo script complete.
- [ ] Evaluation notes complete.
- [ ] Privacy/security notes complete.
- [ ] Known limitations included.
- [ ] No secrets committed.

## Local Demo

- [ ] App starts locally with `python app.py`.
- [ ] Register/login tested.
- [ ] Demo mode `/analyze` tested.
- [ ] AI mode `/analyze` tested if provider key is available.
- [ ] Manual correction flow tested.
- [ ] `/recalculate` tested.
- [ ] `/history` tested.
- [ ] `/costs` tested while logged in.
- [ ] `/costs` confirmed not accessible anonymously.

## Evidence

- [ ] `agents` show all five agent envelopes.
- [ ] `agent_summary` shows sanitized brain metadata.
- [ ] `run_metrics` appears in `/analyze`.
- [ ] `agent_runs` rows are created for Vision model calls.
- [ ] OpenRouter smoke test run if `OPENROUTER_API_KEY` is available.
- [ ] `eval/compare_models.py` run on sample images if claiming model comparison results.
- [ ] Screenshots/video recorded.

## Not Verified Yet

- [ ] Live OpenRouter smoke test.
- [ ] Live model comparison numbers.
- [ ] Final recorded demo video.

