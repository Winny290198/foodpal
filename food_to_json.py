#!/usr/bin/env python3
"""
food_to_json.py — Recognize food in an image and save calorie estimate to JSON.

Approach: send the image to a vision LLM (OpenAI GPT-4o shown here; swap for
Claude or Gemini easily), ask for structured JSON output, validate it, save it.

NO model training. NO labeling. NO GPU. Just an API key.

Usage:
    export OPENAI_API_KEY="sk-..."
    python food_to_json.py path/to/food_image.jpg

Output:
    Writes results/<image_name>.json with detected foods + calorie estimates.
"""

import os
import sys
import json
import base64
from pathlib import Path
from datetime import datetime, timezone

# ── Dependencies ──────────────────────────────────────────────
# pip install openai
from openai import OpenAI


# ── Configuration ─────────────────────────────────────────────
MODEL = "gpt-4o"                       # vision-capable model
OUTPUT_DIR = Path("results")
OUTPUT_DIR.mkdir(exist_ok=True)


# ── The prompt — this is the most important part ──────────────
# We force strict JSON output so we can parse it reliably.
SYSTEM_PROMPT = """You are a food recognition and calorie estimation assistant.
You will receive an image. Identify every distinct food item visible.

For each food item, estimate:
- name: simple food name (e.g. "grilled chicken breast", "white rice")
- estimated_grams: your best guess of the weight in grams
- calories_low: low end of a calorie range (account for uncertainty)
- calories_high: high end of a calorie range
- confidence: "high", "medium", or "low"

Rules:
- Output ONLY valid JSON. No prose, no markdown, no backticks.
- Always give a calorie RANGE (low and high), never a single number, because
  portion estimation from images is uncertain.
- If you cannot identify an item, use name "unknown_food" with low confidence.
- Be honest about uncertainty. It is better to give a wide range than a wrong
  precise number.

Output this exact JSON structure:
{
  "items": [
    {
      "name": "string",
      "estimated_grams": number,
      "calories_low": number,
      "calories_high": number,
      "confidence": "high|medium|low"
    }
  ],
  "meal_calories_low": number,
  "meal_calories_high": number,
  "notes": "any caveats about the estimate"
}
"""


def encode_image(image_path: Path) -> str:
    """Read an image file and encode it as base64 for the API."""
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def recognize_food(image_path: Path) -> dict:
    """Send image to the vision LLM and get structured food data back."""
    client = OpenAI()  # reads OPENAI_API_KEY from environment

    base64_image = encode_image(image_path)

    # Guess the media type from extension
    ext = image_path.suffix.lower().lstrip(".")
    media_type = "jpeg" if ext in ("jpg", "jpeg") else ext

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": "Identify the food in this image and estimate calories.",
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/{media_type};base64,{base64_image}"
                        },
                    },
                ],
            },
        ],
        max_tokens=1000,
        temperature=0.2,           # low temp = more consistent output
        response_format={"type": "json_object"},  # forces valid JSON
    )

    raw = response.choices[0].message.content
    return json.loads(raw)


def validate_result(data: dict) -> list[str]:
    """Basic sanity checks. Returns a list of problems (empty = all good)."""
    problems = []
    if "items" not in data or not isinstance(data["items"], list):
        problems.append("missing or invalid 'items' list")
        return problems

    for i, item in enumerate(data["items"]):
        for field in ("name", "estimated_grams", "calories_low", "calories_high"):
            if field not in item:
                problems.append(f"item {i} missing '{field}'")
        # sanity: low <= high
        if item.get("calories_low", 0) > item.get("calories_high", 0):
            problems.append(f"item {i}: calories_low > calories_high")
    return problems


def save_result(image_path: Path, data: dict) -> Path:
    """Save the recognition result as JSON with metadata."""
    output = {
        "source_image": str(image_path),
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "model": MODEL,
        "result": data,
    }
    out_path = OUTPUT_DIR / f"{image_path.stem}.json"
    out_path.write_text(json.dumps(output, indent=2))
    return out_path


def main():
    if len(sys.argv) < 2:
        print("Usage: python food_to_json.py <image_path>")
        sys.exit(1)

    image_path = Path(sys.argv[1])
    if not image_path.exists():
        print(f"Error: {image_path} not found")
        sys.exit(1)

    print(f"Analyzing {image_path}...")
    try:
        data = recognize_food(image_path)
    except json.JSONDecodeError:
        print("Error: API did not return valid JSON. Try again.")
        sys.exit(1)
    except Exception as e:
        print(f"API error: {e}")
        sys.exit(1)

    problems = validate_result(data)
    if problems:
        print("Warning -- result has issues:")
        for p in problems:
            print(f"  - {p}")

    out_path = save_result(image_path, data)

    # Print a human-readable summary
    print("\n-- Detected foods --")
    for item in data.get("items", []):
        print(f"  {item['name']:30s} "
              f"~{item.get('estimated_grams', '?')}g  "
              f"{item.get('calories_low', '?')}-{item.get('calories_high', '?')} kcal "
              f"({item.get('confidence', '?')})")
    print(f"\nMeal total: {data.get('meal_calories_low', '?')}-"
          f"{data.get('meal_calories_high', '?')} kcal")
    if data.get("notes"):
        print(f"Notes: {data['notes']}")
    print(f"\nSaved to {out_path}")


if __name__ == "__main__":
    main()
