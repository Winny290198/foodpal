#!/usr/bin/env python3
"""
compare_food_apis.py — Run the same food image through 3 APIs and compare.

Sends one image to:
  1. OpenAI GPT-4o   (vision LLM, estimates calories)
  2. LogMeal         (specialized food API, ingredient-level + nutrition DB)
  3. FatSecret       (specialized food API, verified nutrition DB)

Saves all three results side by side in one JSON file so you can directly
compare which is most accurate FOR YOUR food.

────────────────────────────────────────────────────────────────────────
SETUP — you only need the keys for the APIs you want to test. The script
skips any API whose keys are missing, so you can start with just one.

  # OpenAI (https://platform.openai.com)
  export OPENAI_API_KEY="sk-..."

  # LogMeal (https://logmeal.com/signup — 30-day free trial)
  export LOGMEAL_API_TOKEN="..."

  # FatSecret (https://platform.fatsecret.com — free tier)
  export FATSECRET_CLIENT_ID="..."
  export FATSECRET_CLIENT_SECRET="..."

USAGE:
  pip install openai requests
  python compare_food_apis.py path/to/food.jpg

OUTPUT:
  comparison_results/<image_name>_comparison.json
  + a printed side-by-side table
────────────────────────────────────────────────────────────────────────
"""

import os
import sys
import json
import base64
import time
from pathlib import Path
from datetime import datetime, timezone

import requests

OUTPUT_DIR = Path("comparison_results")
OUTPUT_DIR.mkdir(exist_ok=True)


# ══════════════════════════════════════════════════════════════════════
# Normalized output format — every API result is converted to this shape
# so you can compare apples to apples:
# {
#   "api": "gpt-4o" | "logmeal" | "fatsecret",
#   "status": "ok" | "skipped" | "error",
#   "items": [ {name, grams, kcal_low, kcal_high} ],
#   "meal_kcal_low": number,
#   "meal_kcal_high": number,
#   "raw_response": <the original API response, for debugging>,
#   "latency_seconds": number,
#   "error": <message if status==error>
# }
# ══════════════════════════════════════════════════════════════════════


def encode_image(image_path: Path) -> str:
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


# ── API 1: OpenAI GPT-4o ──────────────────────────────────────────────
def call_gpt4o(image_path: Path) -> dict:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return {"api": "gpt-4o", "status": "skipped",
                "error": "OPENAI_API_KEY not set"}

    from openai import OpenAI
    client = OpenAI(api_key=api_key)

    ext = image_path.suffix.lower().lstrip(".")
    media = "jpeg" if ext in ("jpg", "jpeg") else ext
    b64 = encode_image(image_path)

    system = (
        "Identify every food item in the image. Output ONLY JSON: "
        '{"items":[{"name":str,"grams":number,"kcal_low":number,'
        '"kcal_high":number}],"meal_kcal_low":number,"meal_kcal_high":number}. '
        "Always give calorie RANGES, never single numbers. No prose."
    )

    t0 = time.time()
    try:
        resp = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": [
                    {"type": "text", "text": "Analyze this food."},
                    {"type": "image_url",
                     "image_url": {"url": f"data:image/{media};base64,{b64}"}},
                ]},
            ],
            max_tokens=1000,
            temperature=0.2,
            response_format={"type": "json_object"},
        )
        latency = time.time() - t0
        parsed = json.loads(resp.choices[0].message.content)
        return {
            "api": "gpt-4o",
            "status": "ok",
            "items": [
                {"name": i.get("name"), "grams": i.get("grams"),
                 "kcal_low": i.get("kcal_low"), "kcal_high": i.get("kcal_high")}
                for i in parsed.get("items", [])
            ],
            "meal_kcal_low": parsed.get("meal_kcal_low"),
            "meal_kcal_high": parsed.get("meal_kcal_high"),
            "raw_response": parsed,
            "latency_seconds": round(latency, 2),
        }
    except Exception as e:
        return {"api": "gpt-4o", "status": "error", "error": str(e),
                "latency_seconds": round(time.time() - t0, 2)}


# ── API 2: LogMeal ────────────────────────────────────────────────────
def call_logmeal(image_path: Path) -> dict:
    token = os.environ.get("LOGMEAL_API_TOKEN")
    if not token:
        return {"api": "logmeal", "status": "skipped",
                "error": "LOGMEAL_API_TOKEN not set"}

    headers = {"Authorization": f"Bearer {token}"}
    base = "https://api.logmeal.com"
    t0 = time.time()

    try:
        # Step 1: segmentation → returns imageId + recognized dishes
        with open(image_path, "rb") as img:
            seg = requests.post(
                f"{base}/v2/image/segmentation/complete",
                files={"image": img},
                headers=headers,
                timeout=60,
            )
        seg.raise_for_status()
        seg_data = seg.json()
        image_id = seg_data.get("imageId")

        # Step 2: nutritional info for that imageId
        nut = requests.post(
            f"{base}/v2/nutrition/recipe/nutritionalInfo",
            json={"imageId": image_id},
            headers=headers,
            timeout=60,
        )
        nut.raise_for_status()
        nut_data = nut.json()
        latency = time.time() - t0

        # Normalize — LogMeal returns nutritional_info with totalCalories etc.
        # Structure varies; we pull what we can and keep raw for inspection.
        items = []
        # Try to extract per-dish names from segmentation
        for rec in seg_data.get("segmentation_results", []):
            for cand in rec.get("recognition_results", [])[:1]:  # top candidate
                items.append({
                    "name": cand.get("name"),
                    "grams": None,   # LogMeal quantity needs separate endpoint
                    "kcal_low": None,
                    "kcal_high": None,
                })

        total_cal = None
        ni = nut_data.get("nutritional_info", {})
        if isinstance(ni, dict):
            cal = ni.get("calories")
            total_cal = cal if cal is not None else ni.get("totalCalories")

        return {
            "api": "logmeal",
            "status": "ok",
            "items": items,
            "meal_kcal_low": total_cal,    # LogMeal gives a point estimate
            "meal_kcal_high": total_cal,
            "raw_response": {"segmentation": seg_data, "nutrition": nut_data},
            "latency_seconds": round(latency, 2),
        }
    except Exception as e:
        return {"api": "logmeal", "status": "error", "error": str(e),
                "latency_seconds": round(time.time() - t0, 2)}


# ── API 3: FatSecret ──────────────────────────────────────────────────
def call_fatsecret(image_path: Path) -> dict:
    client_id = os.environ.get("FATSECRET_CLIENT_ID")
    client_secret = os.environ.get("FATSECRET_CLIENT_SECRET")
    if not (client_id and client_secret):
        return {"api": "fatsecret", "status": "skipped",
                "error": "FATSECRET_CLIENT_ID / FATSECRET_CLIENT_SECRET not set"}

    t0 = time.time()
    try:
        # Step 1: OAuth2 client-credentials token
        token_resp = requests.post(
            "https://oauth.fatsecret.com/connect/token",
            data={"grant_type": "client_credentials", "scope": "image-recognition"},
            auth=(client_id, client_secret),
            timeout=30,
        )
        token_resp.raise_for_status()
        access_token = token_resp.json()["access_token"]

        # Step 2: image.recognition with base64 image
        b64 = encode_image(image_path)
        rec = requests.post(
            "https://platform.fatsecret.com/rest/image-recognition/v1",
            headers={"Authorization": f"Bearer {access_token}",
                     "Content-Type": "application/json"},
            json={"image_b64": b64, "region": "US", "language": "en",
                  "include_food_data": True},
            timeout=60,
        )
        rec.raise_for_status()
        data = rec.json()
        latency = time.time() - t0

        # Normalize — FatSecret returns food_response list with nutrition
        items = []
        total = 0
        for food in data.get("food_response", []):
            eaten = food.get("eaten", {})
            content = eaten.get("total_nutritional_content", {})
            kcal = content.get("calories")
            kcal_num = float(kcal) if kcal not in (None, "") else None
            if kcal_num is not None:
                total += kcal_num
            items.append({
                "name": eaten.get("food_name_singular") or food.get("food_entry_name"),
                "grams": eaten.get("total_metric_amount"),
                "kcal_low": kcal_num,
                "kcal_high": kcal_num,
            })

        return {
            "api": "fatsecret",
            "status": "ok",
            "items": items,
            "meal_kcal_low": total if items else None,
            "meal_kcal_high": total if items else None,
            "raw_response": data,
            "latency_seconds": round(latency, 2),
        }
    except Exception as e:
        return {"api": "fatsecret", "status": "error", "error": str(e),
                "latency_seconds": round(time.time() - t0, 2)}


# ── Orchestration ─────────────────────────────────────────────────────
def compare(image_path: Path) -> dict:
    print(f"Analyzing {image_path.name} with all available APIs...\n")
    results = []
    for fn in (call_gpt4o, call_logmeal, call_fatsecret):
        r = fn(image_path)
        status_icon = {"ok": "+", "skipped": "-", "error": "x"}.get(r["status"], "?")
        print(f"  [{status_icon}] {r['api']:12s} {r['status']}"
              + (f" ({r.get('latency_seconds')}s)" if r.get("latency_seconds") else "")
              + (f" -- {r['error']}" if r.get("error") else ""))
        results.append(r)

    return {
        "source_image": str(image_path),
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "results": results,
    }


def print_comparison_table(comparison: dict):
    print("\n" + "=" * 70)
    print("SIDE-BY-SIDE COMPARISON")
    print("=" * 70)
    for r in comparison["results"]:
        print(f"\n>> {r['api'].upper()}  [{r['status']}]")
        if r["status"] != "ok":
            if r.get("error"):
                print(f"    {r['error']}")
            continue
        for item in r.get("items", []):
            grams = f"~{item['grams']}g" if item.get("grams") is not None else "?g"
            lo, hi = item.get("kcal_low"), item.get("kcal_high")
            if lo is not None and hi is not None and lo != hi:
                kcal = f"{lo}-{hi} kcal"
            elif lo is not None:
                kcal = f"{lo} kcal"
            else:
                kcal = "? kcal"
            name = item.get("name") or "(unknown)"
            print(f"    {name[:30]:30s} {grams:>8s}  {kcal}")
        ml, mh = r.get("meal_kcal_low"), r.get("meal_kcal_high")
        if ml is not None:
            meal = f"{ml}" if ml == mh else f"{ml}-{mh}"
            print(f"    {'MEAL TOTAL':30s} {'':>8s}  {meal} kcal")


def main():
    if len(sys.argv) < 2:
        print("Usage: python compare_food_apis.py <image_path>")
        sys.exit(1)

    image_path = Path(sys.argv[1])
    if not image_path.exists():
        print(f"Error: {image_path} not found")
        sys.exit(1)

    comparison = compare(image_path)

    out_path = OUTPUT_DIR / f"{image_path.stem}_comparison.json"
    out_path.write_text(json.dumps(comparison, indent=2))

    print_comparison_table(comparison)
    print(f"\n\nFull results (incl. raw API responses) saved to:\n  {out_path}")
    print("\nTo find the most accurate API for YOUR food:")
    print("  1. Run this on 10-15 images where you KNOW the real calories")
    print("  2. Compare each API's estimate to the truth")
    print("  3. Whichever is consistently closest wins -- use that one")


if __name__ == "__main__":
    main()
