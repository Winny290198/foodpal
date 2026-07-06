# Evaluation Notes

This project currently includes a lightweight standalone model comparison helper:

```bash
python eval/compare_models.py path/to/image1.jpg path/to/image2.jpg
```

The script:

- Does not import `app.py`.
- Does not start Flask.
- Does not mutate the database.
- Requires `OPENROUTER_API_KEY`.
- Uses OpenRouter's chat completions endpoint.
- Compares default models unless `COMPARE_MODELS` is set.

Default model list:

```text
openai/gpt-4o-mini
google/gemini-flash-1.5
```

Optional override:

```text
COMPARE_MODELS=model-a,model-b
```

## Table Columns

The script prints:

```text
model
image
detected_items
tokens_in
tokens_out
total_tokens
cost_usd
latency_ms
status
```

## What To Collect Manually

- A small fixed set of meal images.
- Expected food labels for each image.
- Model outputs from `eval/compare_models.py`.
- Token counts and provider-reported cost if present.
- Latency observations.
- Notes on parsing failures or missing provider usage.

## Not Verified Yet

Live OpenRouter model comparison has not been verified yet in this documentation task. Do not report accuracy, latency, or cost numbers until the script has been run with a real key and sample images.

