#!/usr/bin/env python3
"""Compare OpenRouter vision models on local sample images."""

import base64
import json
import os
import sys
import time
from pathlib import Path

import requests


OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODELS = ["openai/gpt-4o-mini", "google/gemini-flash-1.5"]


def image_to_data_url(path):
    suffix = path.suffix.lower()
    mime = "image/png" if suffix == ".png" else "image/jpeg"
    encoded = base64.b64encode(path.read_bytes()).decode("utf-8")
    return f"data:{mime};base64,{encoded}"


def configured_models():
    raw = os.environ.get("COMPARE_MODELS")
    if not raw:
        return DEFAULT_MODELS
    models = [model.strip() for model in raw.split(",") if model.strip()]
    return models or DEFAULT_MODELS


def extract_detected_items(raw_text):
    raw = raw_text.strip()
    start = raw.find("[")
    end = raw.rfind("]") + 1
    if start >= 0 and end > start:
        try:
            parsed = json.loads(raw[start:end])
            if isinstance(parsed, list):
                names = []
                for item in parsed:
                    if isinstance(item, dict):
                        names.append(str(item.get("name") or item.get("item") or item.get("food") or "item"))
                    else:
                        names.append(str(item))
                return ", ".join(names[:5])
        except json.JSONDecodeError:
            pass
    return "parsed_unavailable"


def usage_value(usage, key):
    if isinstance(usage, dict) and isinstance(usage.get(key), int):
        return usage.get(key)
    return None


def usage_cost(usage):
    if not isinstance(usage, dict):
        return None
    cost = usage.get("cost") or usage.get("total_cost")
    try:
        return round(float(cost), 8) if cost is not None else None
    except (TypeError, ValueError):
        return None


def analyze_image(api_key, model, image_path):
    prompt = (
        "What EDIBLE food items are in this image? "
        "Respond as a JSON array of objects with name and self-reported confidence from 0.0 to 1.0."
    )
    messages = [{"role": "user", "content": [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": image_to_data_url(image_path)}},
    ]}]

    started = time.time()
    try:
        response = requests.post(
            OPENROUTER_API_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={"model": model, "messages": messages, "temperature": 0.1, "max_tokens": 256},
            timeout=30,
        )
        latency_ms = int((time.time() - started) * 1000)
        if response.status_code != 200:
            return {"status": f"http_{response.status_code}", "latency_ms": latency_ms}
        data = response.json()
        if "error" in data:
            return {"status": "provider_error", "latency_ms": latency_ms}
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        usage = data.get("usage")
        return {
            "status": "ok",
            "detected_items": extract_detected_items(content),
            "tokens_in": usage_value(usage, "prompt_tokens"),
            "tokens_out": usage_value(usage, "completion_tokens"),
            "total_tokens": usage_value(usage, "total_tokens"),
            "cost_usd": usage_cost(usage),
            "latency_ms": latency_ms,
        }
    except requests.exceptions.RequestException:
        return {"status": "network_error", "latency_ms": int((time.time() - started) * 1000)}


def print_table(rows):
    columns = ["model", "image", "detected_items", "tokens_in", "tokens_out", "total_tokens", "cost_usd", "latency_ms", "status"]
    widths = {column: len(column) for column in columns}
    for row in rows:
        for column in columns:
            widths[column] = max(widths[column], len(str(row.get(column, ""))))
    print(" | ".join(column.ljust(widths[column]) for column in columns))
    print("-+-".join("-" * widths[column] for column in columns))
    for row in rows:
        print(" | ".join(str(row.get(column, "")).ljust(widths[column]) for column in columns))


def main(argv):
    if not argv:
        print("Usage: python eval/compare_models.py path/to/image1.jpg path/to/image2.jpg")
        return 0

    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        print("OPENROUTER_API_KEY is not configured.")
        return 1

    rows = []
    for image_arg in argv:
        image_path = Path(image_arg)
        if not image_path.exists():
            for model in configured_models():
                rows.append({"model": model, "image": image_arg, "status": "missing_file"})
            continue
        for model in configured_models():
            result = analyze_image(api_key, model, image_path)
            rows.append({
                "model": model,
                "image": image_path.name,
                "detected_items": result.get("detected_items", ""),
                "tokens_in": result.get("tokens_in"),
                "tokens_out": result.get("tokens_out"),
                "total_tokens": result.get("total_tokens"),
                "cost_usd": result.get("cost_usd"),
                "latency_ms": result.get("latency_ms"),
                "status": result.get("status"),
            })
    print_table(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
