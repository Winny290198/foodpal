# Demo Script

This is a practical 2-3 minute demo path for the current MVP. Do not claim live OpenRouter or model-comparison results unless they have been run with a real key.

## Setup

1. Set environment variables for the mode being shown.
2. Run the app:

```bash
python app.py
```

3. Open the local Flask URL.
4. Register or log in.

## Click-Through Demo

1. Start on the upload dashboard.
2. Upload a meal image.
3. Use demo mode if no live provider key is available.
4. Show detected food rows.
5. Point out grams, calories, macros, USDA source, and confidence.
6. Show Advisor output and its safety disclaimer.
7. Open the network/JSON response or use a client request to show `agents`, `agent_summary`, and `run_metrics`.
8. Edit one label or grams in the table.
9. Click the row correction action.
10. Show that `/correct-item` updates the current meal state and recomputes totals.
11. Call or inspect `GET /costs` after an AI-mode analyze run to show user-scoped cost metadata.
12. Mention `eval/compare_models.py` for offline model comparison.

## Voiceover Outline

"FoodPal is a personal nutrition concierge for the Concierge Agents track. I upload a meal image, and the backend runs a hybrid five-agent pipeline. Vision is the only model-calling agent. Weight uses heuristics, RAG retrieves USDA records, Nutrition calculates calories and macros deterministically, and Advisor gives safe, rule-based guidance.

The response includes agent evidence: each agent has `brain_type`, provider/tool metadata, latency, usage when available, and cost fields. OpenAI is the default Vision provider, and OpenRouter can be selected with `LLM_PROVIDER=openrouter`.

Now I can correct a wrong item label or grams. FoodPal reruns USDA lookup for that corrected item only, recomputes item calories/macros and meal totals, and updates the current meal state. Corrections are not persisted in this task.

For cost visibility, `/costs` is login-protected and user-scoped. It returns sanitized model-call metadata from `agent_runs`. Live OpenRouter model comparison should be run with a real key before final submission if we want to claim live comparison results."

## Not Verified Yet

- Live OpenRouter smoke test is not verified yet.
- Real model comparison numbers are not verified yet.
- Final screenshots/video are not produced by this documentation task.

