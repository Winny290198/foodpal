# Privacy And Security

FoodPal handles meal images and diet-related data, so privacy and safe handling matter.

## Secrets

- API keys are read from environment variables.
- API keys are not included in frontend code.
- Agent evidence does not include API keys.
- Docs must not include real keys, auth tokens, passwords, or raw provider responses.

Relevant environment variables include:

```text
SECRET_KEY
OPENAI_API_KEY
OPENAI_MODEL
LLM_PROVIDER
OPENROUTER_API_KEY
OPENROUTER_MODEL
USDA_API_KEY
COMPARE_MODELS
```

## Provider Data

Uploaded food images may be sent to the configured Vision provider:

- OpenAI by default.
- OpenRouter when `LLM_PROVIDER=openrouter`.

Only Vision calls a model in the current code. Weight, RAG, Nutrition, and Advisor do not call an LLM.

## Stored Data

- Uploaded images are saved under `static/uploads`.
- Meal analysis rows are stored in SQLite.
- `/history` is filtered by the current logged-in user.
- `agent_runs` stores sanitized model-call metadata.
- `/costs` is login-protected and user-scoped.

Known limitation: there is no user-facing delete/export flow for stored meal history yet.

## Correction Data

`/correct-item` updates the current frontend meal state and returns recomputed totals. It does not persist correction history to the database in the current implementation.

## Safety

- Advisor output is informational only, not medical advice.
- Advisor avoids diagnostic claims.
- Raw prompts, raw model responses, raw USDA responses, stack traces, and secret values should not appear in responses.
