#!/usr/bin/env python3
"""
FoodPal Web App
Architecture: Image -> OpenAI Vision (identify ingredients) -> USDA/OpenFoodFacts (kcal/100g) -> User confirms weight
"""

import os
import io
import json
import uuid
import time
import base64
import sqlite3
import hashlib
import secrets
from pathlib import Path
from datetime import datetime, timezone
from functools import wraps
from concurrent.futures import ThreadPoolExecutor

import requests
from flask import Flask, render_template, request, jsonify, redirect, url_for, session, g
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
secret_key = os.environ.get("SECRET_KEY")
if not secret_key:
    secret_key = secrets.token_hex(32)
    print("[Security] WARNING: SECRET_KEY is not set; using a random per-process key. Sessions will reset on restart.")
app.secret_key = secret_key

UPLOAD_DIR = Path("static/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = Path("foodpal.db")
ALLOWED_EXT = {"jpg", "jpeg", "png", "webp", "gif", "bmp"}


# ── Database ────────────────────────────────────────────────────

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(str(DB_PATH))
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db:
        db.close()


def init_db():
    db = sqlite3.connect(str(DB_PATH))
    db.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            image_url TEXT,
            mode TEXT,
            results_json TEXT,
            analyzed_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS agent_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            session_id TEXT,
            meal_id INTEGER,
            agent_name TEXT,
            provider TEXT,
            model TEXT,
            tokens_in INTEGER,
            tokens_out INTEGER,
            total_tokens INTEGER,
            cost_usd REAL,
            latency_ms INTEGER,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (meal_id) REFERENCES analyses(id)
        )
    """)
    db.commit()
    db.close()


def hash_password(password):
    return generate_password_hash(password)


def verify_password(stored, provided):
    if check_password_hash(stored, provided):
        return True, False
    return verify_legacy_password(stored, provided), True


def verify_legacy_password(stored, provided):
    """Legacy salted SHA-256 verifier for pre-Werkzeug users only."""
    separator = ":" if ":" in stored else "$" if "$" in stored else None
    if not separator:
        return False
    salt, hashed = stored.split(separator, 1)
    if not salt or not hashed:
        return False
    return hashed == hashlib.sha256((salt + provided).encode()).hexdigest()


# ── Auth ────────────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


# ── API Key (server-side) ───────────────────────────────────────

def get_api_key():
    return os.environ.get("OPENAI_API_KEY")


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXT


# ── Step 1: OpenAI Vision → Identify ingredients ────────────────

OPENAI_VISION_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
OPENROUTER_VISION_MODEL = os.environ.get("OPENROUTER_MODEL", "openai/gpt-4o-mini")
OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_ITEM_CONFIDENCE = 0.5
CONFIDENCE_CONFIRM_THRESHOLD = 0.5


def get_llm_provider():
    provider = os.environ.get("LLM_PROVIDER", "openai").strip().lower()
    return provider if provider in {"openai", "openrouter"} else "openai"


def get_openrouter_api_key():
    return os.environ.get("OPENROUTER_API_KEY")


def usage_from_response(data):
    usage = data.get("usage")
    if not isinstance(usage, dict):
        return None
    return {
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "total_tokens": usage.get("total_tokens"),
    }


def metadata_cost_from_usage(data):
    usage = data.get("usage") if isinstance(data, dict) else None
    if not isinstance(usage, dict):
        return None, "unknown"
    cost = usage.get("cost") or usage.get("total_cost")
    try:
        return (round(float(cost), 8), "provider_usage") if cost is not None else (None, "unknown")
    except (TypeError, ValueError):
        return None, "unknown"


def zero_cost_agent(agent, brain_type, tool, latency_ms):
    return {
        **agent,
        "brain_type": brain_type,
        "provider": None,
        "model": None,
        "tool": tool,
        "latency_ms": latency_ms,
        "usage": None,
        "cost_estimate_usd": 0.0,
        "cost_source": "zero_cost",
    }


def resize_for_api(image_path, max_dim=512):
    from PIL import Image
    img = Image.open(image_path)
    w, h = img.size
    if max(w, h) <= max_dim:
        return img
    scale = max_dim / max(w, h)
    return img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)


def image_to_data_url(image_path):
    img = resize_for_api(image_path)
    buf = io.BytesIO()
    ext = str(image_path).rsplit(".", 1)[-1].lower()
    fmt = "PNG" if ext == "png" else "JPEG"
    img.save(buf, format=fmt, quality=85)
    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
    mime = "image/png" if fmt == "PNG" else "image/jpeg"
    return f"data:{mime};base64,{b64}"


def call_openai_vision(api_key, messages, model=None):
    model = model or OPENAI_VISION_MODEL
    resp = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={"model": model, "messages": messages, "temperature": 0.1, "max_tokens": 256},
        timeout=20,
    )
    return resp


def call_openrouter_vision(api_key, messages, model=None):
    model = model or OPENROUTER_VISION_MODEL
    return requests.post(
        OPENROUTER_API_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={"model": model, "messages": messages, "temperature": 0.1, "max_tokens": 256},
        timeout=20,
    )


def call_vision_model(openai_api_key, messages):
    provider = get_llm_provider()
    if provider == "openrouter":
        api_key = get_openrouter_api_key()
        if not api_key:
            raise ValueError("OpenRouter API key not configured. Try Demo mode.")
        model = OPENROUTER_VISION_MODEL
        response = call_openrouter_vision(api_key, messages, model=model)
        return response, provider, model

    model = OPENAI_VISION_MODEL
    response = call_openai_vision(openai_api_key, messages, model=model)
    return response, "openai", model


def normalize_confidence(value):
    """Normalize self-reported/heuristic confidence to the 0.0-1.0 range."""
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        return DEFAULT_ITEM_CONFIDENCE
    return max(0.0, min(1.0, confidence))


def normalize_ingredient_item(item):
    if isinstance(item, str):
        return {"name": item, "confidence": DEFAULT_ITEM_CONFIDENCE}
    if isinstance(item, dict):
        name = item.get("name") or item.get("item") or item.get("food")
        if name:
            return {
                "name": str(name),
                "confidence": normalize_confidence(item.get("confidence")),
            }
    return {"name": str(item), "confidence": DEFAULT_ITEM_CONFIDENCE}


def extract_ingredient_names(raw_text):
    """Parse AI response into ingredient dicts, handling strings for compatibility."""
    raw = raw_text.strip()

    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1] if "\n" in raw else raw[3:]
        if raw.endswith("```"):
            raw = raw[:-3]
        raw = raw.strip()

    # Try JSON array: ["chicken", "rice"]
    arr_start = raw.find("[")
    arr_end = raw.rfind("]") + 1
    if arr_start >= 0 and arr_end > arr_start:
        try:
            parsed = json.loads(raw[arr_start:arr_end])
            if isinstance(parsed, list) and len(parsed) > 0:
                items = [normalize_ingredient_item(item) for item in parsed]
                if items:
                    return items
        except json.JSONDecodeError:
            pass

    # Try JSON object: {"items": ["chicken"]} or {"ingredients": [...]}
    obj_start = raw.find("{")
    obj_end = raw.rfind("}") + 1
    if obj_start >= 0 and obj_end > obj_start:
        try:
            parsed = json.loads(raw[obj_start:obj_end])
            for key in ("items", "ingredients", "foods", "food_items"):
                if key in parsed and isinstance(parsed[key], list):
                    items = [normalize_ingredient_item(item) for item in parsed[key]]
                    if items:
                        return items
        except json.JSONDecodeError:
            pass

    # Fallback: split by newlines, commas, or numbered list
    lines = [l.strip().lstrip("0123456789.-)*) ").strip() for l in raw.replace(",", "\n").split("\n")]
    names = [l for l in lines if l and len(l) > 1 and len(l) < 60]
    if names:
        return [normalize_ingredient_item(name) for name in names[:10]]

    return None


def identify_ingredients(image_path, api_key):
    """Step 1: Use the configured Vision model to identify food items."""
    data_url = image_to_data_url(image_path)

    prompt = (
        "What EDIBLE food items are in this image? "
        "Only list actual food and drinks. Do NOT include plates, bowls, utensils, chopsticks, napkins, or any non-food objects. "
        "Respond as a JSON array of objects with name and self-reported confidence from 0.0 to 1.0. Example:\n"
        '[{"name":"grilled chicken breast","confidence":0.91},{"name":"white rice","confidence":0.78}]'
    )

    messages = [{"role": "user", "content": [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": data_url}},
    ]}]

    started = time.time()
    provider = get_llm_provider()
    model = OPENROUTER_VISION_MODEL if provider == "openrouter" else OPENAI_VISION_MODEL

    try:
        r, provider, model = call_vision_model(api_key, messages)
        latency_ms = int((time.time() - started) * 1000)
        if r.status_code != 200:
            print(f"[Vision] {provider} HTTP {r.status_code}")
            raise ValueError(f"Vision API error (HTTP {r.status_code}). Please try again.")

        data = r.json()
        if "error" in data:
            print(f"[Vision] {provider} API error")
            raise ValueError("Vision API error. Please try again.")

        raw = data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
        if not raw:
            raise ValueError("AI returned empty response. Please try again.")

        ingredients = extract_ingredient_names(raw)
        if not ingredients:
            raise ValueError("Could not identify food items. Please try a clearer photo.")

        print(f"[Vision] {provider}/{model}: {len(ingredients)} item(s)")
        cost_estimate, cost_source = metadata_cost_from_usage(data)
        return ingredients, {
            "provider": provider,
            "model": model,
            "latency_ms": latency_ms,
            "usage": usage_from_response(data),
            "cost_estimate_usd": cost_estimate,
            "cost_source": cost_source,
        }

    except requests.exceptions.RequestException:
        print(f"[Vision] {provider} network error")
        raise ValueError("Network error connecting to Vision provider. Please try again.")


# ── Step 2: USDA + Open Food Facts → kcal/100g ──────────────────

# DEMO_KEY is USDA's public, rate-limited fallback, not a secret.
USDA_API_KEY = os.environ.get("USDA_API_KEY", "DEMO_KEY")
USDA_SEARCH_URL = "https://api.nal.usda.gov/fdc/v1/foods/search"
OFF_SEARCH_URL = "https://world.openfoodfacts.org/cgi/search.pl"


def usda_food_id(food):
    fdc_id = food.get("fdcId")
    if fdc_id:
        return f"usda:{fdc_id}"
    name = (food.get("description") or "unknown").strip().lower().replace(" ", "-")
    return f"usda:{name}"


def parse_usda_nutrients(food):
    nutrients = {
        "kcal_per_100g": None,
        "protein_per_100g": None,
        "carbs_per_100g": None,
        "fat_per_100g": None,
    }
    for nutrient in food.get("foodNutrients", []):
        name = nutrient.get("nutrientName")
        value = nutrient.get("value")
        if value is None:
            continue
        if name == "Energy" and nutrient.get("unitName") == "KCAL":
            nutrients["kcal_per_100g"] = round(value, 1)
        elif name == "Protein":
            nutrients["protein_per_100g"] = round(value, 1)
        elif name == "Carbohydrate, by difference":
            nutrients["carbs_per_100g"] = round(value, 1)
        elif name == "Total lipid (fat)":
            nutrients["fat_per_100g"] = round(value, 1)
    return nutrients


def usda_lookup(food_name):
    """Look up calories and macros per 100g from USDA FoodData Central."""
    try:
        resp = requests.get(
            USDA_SEARCH_URL,
            params={"query": food_name, "pageSize": 3, "api_key": USDA_API_KEY},
            timeout=3,
        )
        if resp.status_code != 200:
            return None
        foods = resp.json().get("foods", [])
        if not foods:
            return None
        for food in foods:
            nutrients = parse_usda_nutrients(food)
            if nutrients["kcal_per_100g"] is not None:
                return {
                    "food_id": usda_food_id(food),
                    "name": food.get("description", ""),
                    "db_name": food.get("description", ""),
                    "source": "USDA",
                    **nutrients,
                }
        return None
    except Exception:
        return None


def openfoodfacts_lookup(food_name):
    """Look up kcal/100g from Open Food Facts."""
    try:
        resp = requests.get(
            OFF_SEARCH_URL,
            params={
                "search_terms": food_name,
                "search_simple": 1,
                "action": "process",
                "json": 1,
                "page_size": 3,
                "fields": "product_name,nutriments",
            },
            timeout=3,
        )
        if resp.status_code != 200:
            return None
        products = resp.json().get("products", [])
        for p in products:
            nutriments = p.get("nutriments", {})
            kcal = nutriments.get("energy-kcal_100g")
            if kcal and kcal > 0:
                return {
                    "name": p.get("product_name", food_name),
                    "kcal_per_100g": round(kcal, 1),
                    "source": "Open Food Facts",
                }
        return None
    except Exception:
        return None


def lookup_nutrition(food_name):
    """Look up nutrition from USDA only for the MVP."""
    # Open Food Facts is deferred per PROJECT_SPEC.md §7.
    return usda_lookup(food_name)


def lookup_all_nutrition(ingredient_names):
    """Parallel lookup of all ingredients. Returns list of nutrition dicts."""
    names = [item.get("name", "") if isinstance(item, dict) else str(item) for item in ingredient_names]
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lookup_nutrition, names))
    return results


# ── Default serving sizes (grams) ───────────────────────────────

DEFAULT_SERVINGS = {
    "rice": 150, "white rice": 150, "brown rice": 150, "fried rice": 200,
    "chicken": 150, "chicken breast": 170, "grilled chicken": 170,
    "chicken thigh": 130, "chicken wing": 80, "chicken leg": 120,
    "beef": 150, "ground beef": 150, "steak": 200, "roast beef": 150,
    "pork": 150, "pork chop": 170, "bacon": 30,
    "fish": 150, "salmon": 170, "tuna": 140, "shrimp": 100,
    "egg": 50, "scrambled eggs": 100, "fried egg": 60,
    "pasta": 180, "spaghetti": 180, "noodles": 170,
    "bread": 30, "toast": 30, "baguette": 50,
    "potato": 150, "french fries": 120, "mashed potato": 200,
    "broccoli": 90, "carrot": 80, "lettuce": 50, "salad": 100,
    "tomato": 120, "corn": 90, "beans": 100, "peas": 80,
    "cheese": 30, "butter": 14, "cream": 30,
    "apple": 180, "banana": 120, "orange": 150, "grape": 100,
    "avocado": 150, "mango": 200, "strawberry": 100, "blueberry": 80,
    "cake": 100, "cookie": 30, "ice cream": 100,
    "soup": 250, "curry": 200, "sauce": 50,
    "tofu": 120, "tempeh": 100,
    "pizza": 200, "burger": 250, "sandwich": 200, "wrap": 200,
    "sushi": 180, "ramen": 400, "pho": 400,
}


def get_default_grams(name):
    if not name:
        return 100
    name_lower = name.lower()
    for key, grams in DEFAULT_SERVINGS.items():
        if key in name_lower:
            return grams
    return 100


# ── Build analysis result ───────────────────────────────────────

def build_analysis(ingredients, nutrition_results):
    """Combine AI-identified ingredients with database nutrition data."""
    items = []
    for ingredient, nutri in zip(ingredients, nutrition_results):
        if isinstance(ingredient, dict):
            name = ingredient.get("name", "")
            confidence = normalize_confidence(ingredient.get("confidence"))
            item_id = ingredient.get("item_id")
        else:
            name = str(ingredient)
            confidence = DEFAULT_ITEM_CONFIDENCE
            item_id = None
        default_grams = get_default_grams(name)
        kcal_per_100g = nutri["kcal_per_100g"] if nutri else None
        source = nutri["source"] if nutri else None
        db_name = (nutri.get("db_name") or nutri.get("name")) if nutri else None
        protein_per_100g = nutri.get("protein_per_100g") if nutri else None
        carbs_per_100g = nutri.get("carbs_per_100g") if nutri else None
        fat_per_100g = nutri.get("fat_per_100g") if nutri else None

        kcal = round(kcal_per_100g * default_grams / 100) if kcal_per_100g else None
        protein_g = round(protein_per_100g * default_grams / 100, 1) if protein_per_100g is not None else None
        carbs_g = round(carbs_per_100g * default_grams / 100, 1) if carbs_per_100g is not None else None
        fat_g = round(fat_per_100g * default_grams / 100, 1) if fat_per_100g is not None else None

        items.append({
            "name": name,
            "db_name": db_name,
            "grams": default_grams,
            "kcal_per_100g": kcal_per_100g,
            "kcal": kcal,
            "protein_per_100g": protein_per_100g,
            "carbs_per_100g": carbs_per_100g,
            "fat_per_100g": fat_per_100g,
            "protein_g": protein_g,
            "carbs_g": carbs_g,
            "fat_g": fat_g,
            "source": source,
            "confidence": confidence,
            "item_id": item_id,
        })

    return items


def apply_agent_envelope(result):
    item_confidences = [normalize_confidence(item.get("confidence")) for item in result.get("items", [])]
    overall_confidence = min(item_confidences) if item_confidences else DEFAULT_ITEM_CONFIDENCE
    result["confidence"] = overall_confidence
    result["status"] = "needs_confirmation" if overall_confidence < CONFIDENCE_CONFIRM_THRESHOLD else "ok"
    result["error"] = None
    return result


# ── Full analysis pipeline ──────────────────────────────────────

def vision_agent(image_path, api_key, session_id, demo_items=None):
    """Run Vision and return sanitized agent evidence."""
    started = time.time()
    if demo_items is None:
        ingredients, model_metadata = identify_ingredients(image_path, api_key)
    else:
        ingredients = [
            {"name": item.get("name", ""), "confidence": normalize_confidence(item.get("confidence"))}
            for item in demo_items
        ]
        model_metadata = {
            "provider": None,
            "model": None,
            "latency_ms": int((time.time() - started) * 1000),
            "usage": None,
            "cost_estimate_usd": 0.0,
            "cost_source": "zero_cost",
        }

    agent_items = []
    for index, ingredient in enumerate(ingredients, start=1):
        if isinstance(ingredient, dict):
            label = ingredient.get("name", "")
            confidence = normalize_confidence(ingredient.get("confidence"))
        else:
            label = str(ingredient)
            confidence = DEFAULT_ITEM_CONFIDENCE
        agent_items.append({"item_id": f"i{index}", "label": label, "confidence": confidence})

    item_confidences = [item["confidence"] for item in agent_items]
    overall_confidence = min(item_confidences) if item_confidences else DEFAULT_ITEM_CONFIDENCE
    status = "needs_confirmation" if overall_confidence < CONFIDENCE_CONFIRM_THRESHOLD else "ok"

    return {
        "agent": "vision",
        "session_id": session_id,
        "status": status,
        "confidence": overall_confidence,
        "brain_type": "multimodal_model",
        "provider": model_metadata.get("provider"),
        "model": model_metadata.get("model"),
        "tool": None,
        "latency_ms": model_metadata.get("latency_ms"),
        "usage": model_metadata.get("usage"),
        "cost_estimate_usd": model_metadata.get("cost_estimate_usd"),
        "cost_source": model_metadata.get("cost_source"),
        "data": {"items": agent_items},
        "error": None,
    }


def agent_summary_from_agents(session_id, agents):
    return {
        "session_id": session_id,
        "agents": [
            {
                "agent": agent.get("agent"),
                "status": agent.get("status"),
                "confidence": agent.get("confidence"),
                "brain_type": agent.get("brain_type"),
                "provider": agent.get("provider"),
                "model": agent.get("model"),
                "latency_ms": agent.get("latency_ms"),
                "cost_estimate_usd": agent.get("cost_estimate_usd"),
                "cost_source": agent.get("cost_source"),
            }
            for agent in agents
        ],
    }


def run_metrics_from_agents(session_id, agents, total_latency_ms):
    cost_values = [agent.get("cost_estimate_usd") for agent in agents]
    partial = any(value is None for value in cost_values)
    known_cost = sum(value for value in cost_values if value is not None)
    return {
        "session_id": session_id,
        "agent_count": len(agents),
        "total_latency_ms": total_latency_ms,
        "total_cost_estimate_usd": round(known_cost, 8),
        "cost_estimate_partial": partial,
        "agents": [
            {
                "agent": agent.get("agent"),
                "brain_type": agent.get("brain_type"),
                "provider": agent.get("provider"),
                "model": agent.get("model"),
                "latency_ms": agent.get("latency_ms"),
                "cost_estimate_usd": agent.get("cost_estimate_usd"),
                "cost_source": agent.get("cost_source"),
            }
            for agent in agents
        ],
    }


def token_value(usage, key):
    if not isinstance(usage, dict):
        return None
    value = usage.get(key)
    return int(value) if isinstance(value, int) else None


def log_model_agent_runs(user_id, meal_id, result):
    try:
        db = get_db()
        for agent in result.get("agents", []):
            if agent.get("brain_type") != "multimodal_model" or not agent.get("provider"):
                continue
            usage = agent.get("usage")
            db.execute(
                """
                INSERT INTO agent_runs (
                    user_id, session_id, meal_id, agent_name, provider, model,
                    tokens_in, tokens_out, total_tokens, cost_usd, latency_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    result.get("session_id"),
                    meal_id,
                    agent.get("agent"),
                    agent.get("provider"),
                    agent.get("model"),
                    token_value(usage, "prompt_tokens"),
                    token_value(usage, "completion_tokens"),
                    token_value(usage, "total_tokens"),
                    agent.get("cost_estimate_usd"),
                    agent.get("latency_ms"),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
        db.commit()
    except Exception:
        print("[Cost] agent_runs logging skipped")


def ingredients_from_vision_agent(agent):
    return [
        {
            "name": item.get("label", ""),
            "confidence": normalize_confidence(item.get("confidence")),
            "item_id": item.get("item_id"),
        }
        for item in agent.get("data", {}).get("items", [])
    ]


def weight_agent(vision, session_id, gram_overrides=None):
    started = time.time()
    gram_overrides = gram_overrides or {}
    items = []
    for item in vision.get("data", {}).get("items", []):
        label = item.get("label", "")
        item_id = item.get("item_id")
        items.append({
            "item_id": item_id,
            "label": label,
            "grams": gram_overrides.get(item_id, get_default_grams(label)),
            "confidence": DEFAULT_ITEM_CONFIDENCE,
            "method": "heuristic_default",
        })
    return zero_cost_agent({
        "agent": "weight",
        "session_id": session_id,
        "status": "ok",
        "confidence": DEFAULT_ITEM_CONFIDENCE,
        "data": {"items": items},
        "error": None,
    }, "heuristic", "heuristic_default", int((time.time() - started) * 1000))


def rag_agent(vision, session_id, resolved_records=None):
    started = time.time()
    items = []
    confidences = []
    safe_error = None
    resolved_records = resolved_records or {}

    for item in vision.get("data", {}).get("items", []):
        item_id = item.get("item_id")
        label = item.get("label", "")
        record = resolved_records.get(item_id)
        if record is None:
            record = usda_lookup(label)
        matches = []
        selected_food_id = None
        confidence = 0.0
        if record:
            match = {
                "food_id": record.get("food_id") or f"usda:{label.strip().lower().replace(' ', '-')}",
                "name": record.get("db_name") or record.get("name"),
                "source": "USDA",
                "score": 0.8,
                "kcal_per_100g": record.get("kcal_per_100g"),
                "protein_per_100g": record.get("protein_per_100g"),
                "carbs_per_100g": record.get("carbs_per_100g"),
                "fat_per_100g": record.get("fat_per_100g"),
            }
            matches.append(match)
            selected_food_id = match["food_id"]
            confidence = match["score"]
        else:
            safe_error = "usda_no_match"
        confidences.append(confidence)
        items.append({
            "item_id": item_id,
            "query_label": label,
            "matches": matches,
            "selected_food_id": selected_food_id,
            "confidence": confidence,
        })

    overall_confidence = min(confidences) if confidences else DEFAULT_ITEM_CONFIDENCE
    status = "ok" if all(item["matches"] for item in items) else "needs_confirmation"
    return zero_cost_agent({
        "agent": "rag",
        "session_id": session_id,
        "status": status,
        "confidence": overall_confidence,
        "data": {"items": items},
        "error": safe_error if status != "ok" else None,
    }, "tool_retrieval", "USDA FoodData Central", int((time.time() - started) * 1000))


def selected_rag_records(rag):
    records = {}
    for item in rag.get("data", {}).get("items", []):
        matches = item.get("matches") or []
        if matches:
            records[item.get("item_id")] = matches[0]
    return records


def weight_records(weight):
    return {
        item.get("item_id"): item
        for item in weight.get("data", {}).get("items", [])
    }


def macro_value(per_100g, grams):
    if per_100g is None or grams is None:
        return None
    return round(per_100g * grams / 100, 1)


def nutrition_totals(items):
    calories = sum(item["kcal"] for item in items if item.get("kcal") is not None)
    protein_values = [item.get("protein_g") for item in items]
    carbs_values = [item.get("carbs_g") for item in items]
    fat_values = [item.get("fat_g") for item in items]
    partial = any(value is None for value in protein_values + carbs_values + fat_values)
    return {
        "calories": calories,
        "protein_g": round(sum(value for value in protein_values if value is not None), 1),
        "carbs_g": round(sum(value for value in carbs_values if value is not None), 1),
        "fat_g": round(sum(value for value in fat_values if value is not None), 1),
        "partial": partial,
    }


def recompute_item_nutrition(item):
    grams = item.get("grams", 0)
    kcal_per_100g = item.get("kcal_per_100g")
    protein_per_100g = item.get("protein_per_100g")
    carbs_per_100g = item.get("carbs_per_100g")
    fat_per_100g = item.get("fat_per_100g")
    return {
        **item,
        "grams": grams,
        "kcal": round(kcal_per_100g * grams / 100) if kcal_per_100g is not None and grams is not None else None,
        "protein_g": macro_value(protein_per_100g, grams),
        "carbs_g": macro_value(carbs_per_100g, grams),
        "fat_g": macro_value(fat_per_100g, grams),
    }


def nutrition_agent(vision, weight, rag, session_id):
    started = time.time()
    weights = weight_records(weight)
    rag_records = selected_rag_records(rag)
    items = []
    confidences = []

    for vision_item in vision.get("data", {}).get("items", []):
        item_id = vision_item.get("item_id")
        label = vision_item.get("label", "")
        weight_item = weights.get(item_id, {})
        record = rag_records.get(item_id, {})
        grams = weight_item.get("grams", get_default_grams(label))
        kcal_per_100g = record.get("kcal_per_100g")
        protein_per_100g = record.get("protein_per_100g")
        carbs_per_100g = record.get("carbs_per_100g")
        fat_per_100g = record.get("fat_per_100g")
        confidence = min(
            normalize_confidence(vision_item.get("confidence")),
            normalize_confidence(weight_item.get("confidence")),
            normalize_confidence(record.get("score")) if record else 0.0,
        )
        confidences.append(confidence)
        items.append({
            "item_id": item_id,
            "food_id": record.get("food_id"),
            "name": label,
            "db_name": record.get("name"),
            "grams": grams,
            "kcal_per_100g": kcal_per_100g,
            "kcal": round(kcal_per_100g * grams / 100) if kcal_per_100g is not None else None,
            "protein_per_100g": protein_per_100g,
            "carbs_per_100g": carbs_per_100g,
            "fat_per_100g": fat_per_100g,
            "protein_g": macro_value(protein_per_100g, grams),
            "carbs_g": macro_value(carbs_per_100g, grams),
            "fat_g": macro_value(fat_per_100g, grams),
            "source": record.get("source") if record else None,
            "confidence": confidence,
        })

    totals = nutrition_totals(items)
    overall_confidence = min(confidences) if confidences else DEFAULT_ITEM_CONFIDENCE
    status = "ok" if all(item.get("kcal") is not None for item in items) else "needs_confirmation"
    return zero_cost_agent({
        "agent": "nutrition",
        "session_id": session_id,
        "status": status,
        "confidence": overall_confidence,
        "data": {
            "items": items,
            "totals": totals,
            "total_kcal": totals["calories"],
        },
        "error": None if status == "ok" else "missing_nutrition_data",
    }, "deterministic_calculator", "macro_calculator", int((time.time() - started) * 1000))


def advisor_agent(nutrition, session_id):
    started = time.time()
    try:
        items = nutrition.get("data", {}).get("items", [])
        totals = nutrition.get("data", {}).get("totals", {})
        total_kcal = totals.get("calories", 0)
        protein_g = totals.get("protein_g")
        carbs_g = totals.get("carbs_g")
        fat_g = totals.get("fat_g")
        partial = bool(totals.get("partial"))

        item_names = [item.get("name", "item") for item in items]
        highest_calorie_item = max(
            (item for item in items if item.get("kcal") is not None),
            key=lambda item: item.get("kcal", 0),
            default=None,
        )

        insights = []
        suggestions = []
        cautions = []

        if item_names:
            insights.append("This meal includes " + ", ".join(item_names[:3]) + ".")
        if protein_g is not None and protein_g >= 30:
            insights.append("This meal is protein-forward.")
        elif protein_g is not None:
            insights.append("This meal has a modest amount of protein.")
        if highest_calorie_item:
            insights.append(f"Most calories come from {highest_calorie_item.get('name', 'one item')}.")
        if carbs_g is not None and protein_g is not None and fat_g is not None and carbs_g >= protein_g and carbs_g >= fat_g:
            suggestions.append("If you want a lighter meal, adjust the main carb portion first.")
        if any((item.get("name") or "").lower() in ("steamed broccoli", "broccoli", "salad") for item in items):
            suggestions.append("Keep the vegetable portion if this is your main meal.")
        else:
            suggestions.append("Add vegetables or fruit if you want more volume and fiber.")
        if total_kcal and total_kcal < 400:
            suggestions.append("If this is a full meal, consider whether it is filling enough for you.")

        if partial:
            cautions.append("Macro totals may be partial because some USDA values were missing.")

        if protein_g is not None and carbs_g is not None and fat_g is not None:
            summary = "Meal estimate with calories and macros available."
            if protein_g >= carbs_g and protein_g >= fat_g:
                summary = "Protein-forward meal with tracked calorie and macro estimates."
            elif carbs_g >= protein_g and carbs_g >= fat_g:
                summary = "Carb-forward meal with tracked calorie and macro estimates."
        else:
            summary = "Meal estimate with some nutrition details unavailable."

        return zero_cost_agent({
            "agent": "advisor",
            "session_id": session_id,
            "status": "ok",
            "confidence": 0.6,
            "data": {
                "summary": summary,
                "insights": insights[:3],
                "suggestions": suggestions[:3],
                "cautions": cautions,
                "disclaimer": "Informational only, not medical advice.",
            },
            "error": None,
        }, "rule_based", "rule_based_advisor", int((time.time() - started) * 1000))
    except Exception:
        return zero_cost_agent({
            "agent": "advisor",
            "session_id": session_id,
            "status": "error",
            "confidence": 0.0,
            "data": {},
            "error": "advisor_unavailable",
        }, "rule_based", "rule_based_advisor", int((time.time() - started) * 1000))


def build_demo_items_from_vision(vision):
    demo_nutrition = {
        "grilled chicken breast": {"db_name": "Chicken breast, grilled", "grams": 170, "kcal_per_100g": 165.0, "kcal": 281, "protein_per_100g": 31.0, "carbs_per_100g": 0.0, "fat_per_100g": 3.6},
        "white rice": {"db_name": "Rice, white, cooked", "grams": 150, "kcal_per_100g": 130.0, "kcal": 195, "protein_per_100g": 2.7, "carbs_per_100g": 28.2, "fat_per_100g": 0.3},
        "steamed broccoli": {"db_name": "Broccoli, cooked", "grams": 90, "kcal_per_100g": 35.0, "kcal": 32, "protein_per_100g": 2.4, "carbs_per_100g": 7.2, "fat_per_100g": 0.4},
    }
    items = []
    for agent_item in vision.get("data", {}).get("items", []):
        label = agent_item.get("label", "")
        nutrition = demo_nutrition.get(label, {})
        items.append({
            "name": label,
            "db_name": nutrition.get("db_name"),
            "grams": nutrition.get("grams", 100),
            "kcal_per_100g": nutrition.get("kcal_per_100g"),
            "kcal": nutrition.get("kcal"),
            "protein_per_100g": nutrition.get("protein_per_100g"),
            "carbs_per_100g": nutrition.get("carbs_per_100g"),
            "fat_per_100g": nutrition.get("fat_per_100g"),
            "protein_g": macro_value(nutrition.get("protein_per_100g"), nutrition.get("grams", 100)),
            "carbs_g": macro_value(nutrition.get("carbs_per_100g"), nutrition.get("grams", 100)),
            "fat_g": macro_value(nutrition.get("fat_per_100g"), nutrition.get("grams", 100)),
            "source": "USDA",
            "confidence": normalize_confidence(agent_item.get("confidence")),
            "item_id": agent_item.get("item_id"),
        })
    return items


def demo_resolved_records(vision):
    records_by_label = {
        "grilled chicken breast": {"food_id": "usda:demo-chicken-breast", "db_name": "Chicken breast, grilled", "name": "Chicken breast, grilled", "source": "USDA", "kcal_per_100g": 165.0, "protein_per_100g": 31.0, "carbs_per_100g": 0.0, "fat_per_100g": 3.6},
        "white rice": {"food_id": "usda:demo-white-rice", "db_name": "Rice, white, cooked", "name": "Rice, white, cooked", "source": "USDA", "kcal_per_100g": 130.0, "protein_per_100g": 2.7, "carbs_per_100g": 28.2, "fat_per_100g": 0.3},
        "steamed broccoli": {"food_id": "usda:demo-broccoli", "db_name": "Broccoli, cooked", "name": "Broccoli, cooked", "source": "USDA", "kcal_per_100g": 35.0, "protein_per_100g": 2.4, "carbs_per_100g": 7.2, "fat_per_100g": 0.4},
    }
    records = {}
    for item in vision.get("data", {}).get("items", []):
        record = records_by_label.get(item.get("label", ""))
        if record:
            records[item.get("item_id")] = record
    return records


def run_foodpal_orchestrator(image_path, mode, api_key=None, session_id=None):
    session_id = session_id or uuid.uuid4().hex
    t0 = time.time()

    agents = []
    if mode == "demo":
        demo_items = [
            {"name": "grilled chicken breast", "confidence": 0.92},
            {"name": "white rice", "confidence": 0.84},
            {"name": "steamed broccoli", "confidence": 0.88},
        ]
        vision = vision_agent(image_path, api_key, session_id, demo_items=demo_items)
        weight = weight_agent(vision, session_id, gram_overrides={"i1": 170, "i2": 150, "i3": 90})
        rag = rag_agent(vision, session_id, resolved_records=demo_resolved_records(vision))
    elif mode == "ai":
        vision = vision_agent(image_path, api_key, session_id)
        # Weight and RAG are independent after Vision and can be parallelized later.
        weight = weight_agent(vision, session_id)
        rag = rag_agent(vision, session_id)
    else:
        raise ValueError(f"Unknown mode: {mode}")

    nutrition = nutrition_agent(vision, weight, rag, session_id)
    items = nutrition["data"]["items"]
    totals = nutrition["data"]["totals"]
    total_kcal = nutrition["data"]["total_kcal"]
    advisor = advisor_agent(nutrition, session_id)
    agents.extend([vision, weight, rag, nutrition, advisor])
    total_latency_ms = int((time.time() - t0) * 1000)
    result = apply_agent_envelope({
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "items": items,
        "total_kcal": total_kcal,
        "totals": totals,
        "advisor": advisor.get("data", {}),
        "latency_seconds": round(total_latency_ms / 1000, 2),
        "session_id": session_id,
        "agents": agents,
    })
    result["agent_summary"] = agent_summary_from_agents(session_id, result["agents"])
    result["run_metrics"] = run_metrics_from_agents(session_id, result["agents"], total_latency_ms)
    return result


def ai_analyze(image_path, api_key, session_id=None):
    return run_foodpal_orchestrator(image_path, "ai", api_key=api_key, session_id=session_id)


def demo_analyze(image_path, session_id=None):
    time.sleep(0.3)
    result = run_foodpal_orchestrator(image_path, "demo", session_id=session_id)
    result["latency_seconds"] = 0.3
    return result


# ── Routes: Auth ────────────────────────────────────────────────

@app.route("/")
def landing():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")

    username = request.form.get("username", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    if not username or not email or not password:
        return render_template("register.html", error="All fields are required.")
    if len(username) < 3:
        return render_template("register.html", error="Username must be at least 3 characters.")
    if len(password) < 6:
        return render_template("register.html", error="Password must be at least 6 characters.")
    if "@" not in email:
        return render_template("register.html", error="Please enter a valid email.")

    db = get_db()
    existing = db.execute("SELECT id FROM users WHERE username = ? OR email = ?", (username, email)).fetchone()
    if existing:
        return render_template("register.html", error="Username or email already taken.")

    pw_hash = hash_password(password)
    db.execute(
        "INSERT INTO users (username, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
        (username, email, pw_hash, datetime.now(timezone.utc).isoformat()),
    )
    db.commit()

    user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    return redirect(url_for("dashboard"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")

    db = get_db()
    user = db.execute("SELECT * FROM users WHERE username = ? OR email = ?", (username, username)).fetchone()
    if not user:
        return render_template("login.html", error="Invalid username or password.")

    password_ok, used_legacy_hash = verify_password(user["password_hash"], password)
    if not password_ok:
        return render_template("login.html", error="Invalid username or password.")

    if used_legacy_hash:
        db.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(password), user["id"]),
        )
        db.commit()

    session["user_id"] = user["id"]
    session["username"] = user["username"]
    return redirect(url_for("dashboard"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))


# ── Routes: App ─────────────────────────────────────────────────

@app.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html", username=session.get("username"))


@app.route("/analyze", methods=["POST"])
@login_required
def analyze():
    if "image" not in request.files:
        return jsonify({"error": "No image uploaded"}), 400

    file = request.files["image"]
    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400
    if not allowed_file(file.filename):
        return jsonify({"error": f"File type not allowed. Use: {', '.join(ALLOWED_EXT)}"}), 400

    ext = file.filename.rsplit(".", 1)[1].lower()
    filename = f"{uuid.uuid4().hex[:12]}.{ext}"
    filepath = UPLOAD_DIR / filename
    file.save(filepath)

    mode = request.form.get("mode", "ai")
    session_id = uuid.uuid4().hex

    try:
        if mode == "ai":
            provider = get_llm_provider()
            api_key = get_openrouter_api_key() if provider == "openrouter" else get_api_key()
            if not api_key:
                return jsonify({"error": "Vision API key not configured. Try Demo mode."}), 503
            result = ai_analyze(filepath, api_key, session_id=session_id)
        elif mode == "demo":
            result = demo_analyze(filepath, session_id=session_id)
        else:
            return jsonify({"error": f"Unknown mode: {mode}"}), 400
    except json.JSONDecodeError:
        return jsonify({"error": "AI returned unexpected data. Please try again."}), 500
    except Exception as e:
        print("[Analyze] safe failure")
        message = str(e) if isinstance(e, ValueError) else "Analyze failed. Please try again."
        return jsonify({"error": message}), 500

    result["image_url"] = f"/static/uploads/{filename}"

    db = get_db()
    cursor = db.execute(
        "INSERT INTO analyses (user_id, image_url, mode, results_json, analyzed_at) VALUES (?, ?, ?, ?, ?)",
        (session["user_id"], result["image_url"], result["mode"],
         json.dumps(result["items"]), result["analyzed_at"]),
    )
    db.commit()
    log_model_agent_runs(session["user_id"], cursor.lastrowid, result)

    return jsonify(result)


@app.route("/correct-item", methods=["POST"])
@login_required
def correct_item():
    """Correct one current-meal item without persisting the correction."""
    data = request.get_json(silent=True) or {}
    items = data.get("items", [])
    item_id = data.get("item_id")
    label = (data.get("label") or "").strip()
    try:
        grams = float(data.get("grams", 0))
    except (TypeError, ValueError):
        grams = 0

    if not item_id or not label or not isinstance(items, list):
        return jsonify({"error": "invalid_correction"}), 400

    target_index = next(
        (
            idx for idx, item in enumerate(items)
            if isinstance(item, dict) and item.get("item_id") == item_id
        ),
        None,
    )
    if target_index is None:
        return jsonify({"error": "item_not_found"}), 404

    current_item = items[target_index] if isinstance(items[target_index], dict) else {}
    record = usda_lookup(label)
    warning = None

    if record:
        corrected_item = {
            **current_item,
            "item_id": item_id,
            "food_id": record.get("food_id"),
            "name": label,
            "db_name": record.get("db_name") or record.get("name"),
            "grams": grams,
            "kcal_per_100g": record.get("kcal_per_100g"),
            "protein_per_100g": record.get("protein_per_100g"),
            "carbs_per_100g": record.get("carbs_per_100g"),
            "fat_per_100g": record.get("fat_per_100g"),
            "source": record.get("source"),
            "confidence": 1.0,
            "corrected": True,
        }
    else:
        warning = "No USDA match found for corrected label."
        corrected_item = {
            **current_item,
            "item_id": item_id,
            "food_id": None,
            "name": label,
            "db_name": None,
            "grams": grams,
            "kcal_per_100g": None,
            "protein_per_100g": None,
            "carbs_per_100g": None,
            "fat_per_100g": None,
            "source": None,
            "confidence": 1.0,
            "corrected": True,
        }

    updated = []
    for idx, item in enumerate(items):
        item_data = corrected_item if idx == target_index else item
        if not isinstance(item_data, dict):
            item_data = {}
        updated.append(recompute_item_nutrition(item_data))

    total_kcal = sum(it["kcal"] for it in updated if it.get("kcal") is not None)
    totals = nutrition_totals(updated)
    totals["calories"] = total_kcal

    response = {
        "item": updated[target_index],
        "items": updated,
        "total_kcal": total_kcal,
        "totals": totals,
        "correction_applied": True,
    }
    if warning:
        response["warning"] = warning
    return jsonify(response)


@app.route("/recalculate", methods=["POST"])
@login_required
def recalculate():
    """Recalculate calories after user updates weights."""
    data = request.get_json()
    items = data.get("items", [])
    updated = []
    for item in items:
        updated.append(recompute_item_nutrition(item))
    total_kcal = sum(it["kcal"] for it in updated if it.get("kcal") is not None)
    totals = nutrition_totals(updated)
    totals["calories"] = total_kcal
    return jsonify({"items": updated, "total_kcal": total_kcal, "totals": totals})


@app.route("/costs")
@login_required
def costs():
    db = get_db()
    session_filter = request.args.get("session_id")
    params = [session["user_id"]]
    where = "WHERE user_id = ?"
    if session_filter:
        where += " AND session_id = ?"
        params.append(session_filter)

    rows = db.execute(
        f"""
        SELECT session_id, agent_name, provider, model, tokens_in, tokens_out,
               total_tokens, cost_usd, latency_ms, created_at
        FROM agent_runs
        {where}
        ORDER BY id DESC
        LIMIT 100
        """,
        params,
    ).fetchall()

    result_rows = [dict(row) for row in rows]
    cost_partial = any(row.get("cost_usd") is None for row in result_rows)
    known_cost = sum(row.get("cost_usd") for row in result_rows if row.get("cost_usd") is not None)
    totals = {
        "sessions": len({row.get("session_id") for row in result_rows if row.get("session_id")}),
        "model_calls": len(result_rows),
        "tokens_in": sum(row.get("tokens_in") or 0 for row in result_rows),
        "tokens_out": sum(row.get("tokens_out") or 0 for row in result_rows),
        "total_tokens": sum(row.get("total_tokens") or 0 for row in result_rows),
        "cost_usd": None if cost_partial else round(known_cost, 8),
        "cost_partial": cost_partial,
    }
    return jsonify({"rows": result_rows, "totals": totals})


@app.route("/history")
@login_required
def history():
    db = get_db()
    rows = db.execute(
        "SELECT * FROM analyses WHERE user_id = ? ORDER BY id DESC LIMIT 20",
        (session["user_id"],),
    ).fetchall()

    items = []
    for row in rows:
        try:
            items.append({
                "image_url": row["image_url"],
                "analyzed_at": row["analyzed_at"],
                "mode": row["mode"],
                "items": json.loads(row["results_json"]),
            })
        except (json.JSONDecodeError, KeyError):
            continue
    return jsonify(items)


# ── Init & Run ──────────────────────────────────────────────────

init_db()

if __name__ == "__main__":
    print("\n  FoodPal - Food Calorie Estimator")
    print("  =================================")
    key = get_api_key()
    print(f"  Vision AI:  {'Ready (OpenAI ' + OPENAI_VISION_MODEL + ')' if key else 'Not configured'}")
    print(f"  Nutrition:  USDA FoodData Central")
    print(f"\n  Open http://localhost:5000\n")
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", host="0.0.0.0", port=5000)
