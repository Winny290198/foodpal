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

OPENAI_VISION_MODEL = "gpt-4o-mini"
DEFAULT_ITEM_CONFIDENCE = 0.5
CONFIDENCE_CONFIRM_THRESHOLD = 0.5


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


def call_openai_vision(api_key, messages):
    resp = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={"model": OPENAI_VISION_MODEL, "messages": messages, "temperature": 0.1, "max_tokens": 256},
        timeout=20,
    )
    return resp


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
    """Step 1: Use OpenAI Vision to identify food items in image."""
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

    try:
        r = call_openai_vision(api_key, messages)
        if r.status_code != 200:
            print(f"[Vision] OpenAI HTTP {r.status_code}: {r.text[:300]}")
            raise ValueError(f"Vision API error (HTTP {r.status_code}). Please try again.")

        data = r.json()
        if "error" in data:
            print(f"[Vision] OpenAI API error: {data['error']}")
            raise ValueError("Vision API error. Please try again.")

        raw = data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
        if not raw:
            raise ValueError("AI returned empty response. Please try again.")

        print(f"[Vision] {OPENAI_VISION_MODEL}: {raw[:200]}")

        ingredients = extract_ingredient_names(raw)
        if not ingredients:
            raise ValueError("Could not identify food items. Please try a clearer photo.")

        return ingredients

    except requests.exceptions.RequestException as e:
        print(f"[Vision] Network error: {e}")
        raise ValueError("Network error connecting to OpenAI. Please try again.")


# ── Step 2: USDA + Open Food Facts → kcal/100g ──────────────────

# DEMO_KEY is USDA's public, rate-limited fallback, not a secret.
USDA_API_KEY = os.environ.get("USDA_API_KEY", "DEMO_KEY")
USDA_SEARCH_URL = "https://api.nal.usda.gov/fdc/v1/foods/search"
OFF_SEARCH_URL = "https://world.openfoodfacts.org/cgi/search.pl"


def usda_lookup(food_name):
    """Look up kcal/100g from USDA FoodData Central."""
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
            for n in food.get("foodNutrients", []):
                if n.get("nutrientName") == "Energy" and n.get("unitName") == "KCAL":
                    return {
                        "name": food.get("description", ""),
                        "kcal_per_100g": round(n.get("value", 0), 1),
                        "source": "USDA",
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
        db_name = nutri["name"] if nutri else None

        kcal = round(kcal_per_100g * default_grams / 100) if kcal_per_100g else None

        items.append({
            "name": name,
            "db_name": db_name,
            "grams": default_grams,
            "kcal_per_100g": kcal_per_100g,
            "kcal": kcal,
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
    if demo_items is None:
        ingredients = identify_ingredients(image_path, api_key)
    else:
        ingredients = [
            {"name": item.get("name", ""), "confidence": normalize_confidence(item.get("confidence"))}
            for item in demo_items
        ]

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
            }
            for agent in agents
        ],
    }


def ingredients_from_vision_agent(agent):
    return [
        {
            "name": item.get("label", ""),
            "confidence": normalize_confidence(item.get("confidence")),
            "item_id": item.get("item_id"),
        }
        for item in agent.get("data", {}).get("items", [])
    ]


def build_demo_items_from_vision(vision):
    demo_nutrition = {
        "grilled chicken breast": {"db_name": "Chicken breast, grilled", "grams": 170, "kcal_per_100g": 165.0, "kcal": 281},
        "white rice": {"db_name": "Rice, white, cooked", "grams": 150, "kcal_per_100g": 130.0, "kcal": 195},
        "steamed broccoli": {"db_name": "Broccoli, cooked", "grams": 90, "kcal_per_100g": 35.0, "kcal": 32},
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
            "source": "USDA",
            "confidence": normalize_confidence(agent_item.get("confidence")),
            "item_id": agent_item.get("item_id"),
        })
    return items


def run_foodpal_orchestrator(image_path, mode, api_key=None, session_id=None):
    session_id = session_id or uuid.uuid4().hex
    t0 = time.time()

    if mode == "demo":
        demo_items = [
            {"name": "grilled chicken breast", "confidence": 0.92},
            {"name": "white rice", "confidence": 0.84},
            {"name": "steamed broccoli", "confidence": 0.88},
        ]
        vision = vision_agent(image_path, api_key, session_id, demo_items=demo_items)
        items = build_demo_items_from_vision(vision)
    elif mode == "ai":
        vision = vision_agent(image_path, api_key, session_id)
        ingredients = ingredients_from_vision_agent(vision)
        # Weight and RAG are independent after Vision and can be parallelized later.
        nutrition_results = lookup_all_nutrition(ingredients)
        items = build_analysis(ingredients, nutrition_results)
    else:
        raise ValueError(f"Unknown mode: {mode}")

    total_kcal = sum(it["kcal"] for it in items if it["kcal"])
    result = apply_agent_envelope({
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "items": items,
        "total_kcal": total_kcal,
        "latency_seconds": round(time.time() - t0, 2),
        "session_id": session_id,
        "agents": [vision],
    })
    result["agent_summary"] = agent_summary_from_agents(session_id, result["agents"])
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
            api_key = get_api_key()
            if not api_key:
                return jsonify({"error": "API key not configured. Try Demo mode."}), 503
            result = ai_analyze(filepath, api_key, session_id=session_id)
        elif mode == "demo":
            result = demo_analyze(filepath, session_id=session_id)
        else:
            return jsonify({"error": f"Unknown mode: {mode}"}), 400
    except json.JSONDecodeError:
        return jsonify({"error": "AI returned unexpected data. Please try again."}), 500
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

    result["image_url"] = f"/static/uploads/{filename}"

    db = get_db()
    db.execute(
        "INSERT INTO analyses (user_id, image_url, mode, results_json, analyzed_at) VALUES (?, ?, ?, ?, ?)",
        (session["user_id"], result["image_url"], result["mode"],
         json.dumps(result["items"]), result["analyzed_at"]),
    )
    db.commit()

    return jsonify(result)


@app.route("/recalculate", methods=["POST"])
@login_required
def recalculate():
    """Recalculate calories after user updates weights."""
    data = request.get_json()
    items = data.get("items", [])
    updated = []
    for item in items:
        grams = item.get("grams", 0)
        kcal_per_100g = item.get("kcal_per_100g")
        kcal = round(kcal_per_100g * grams / 100) if kcal_per_100g and grams else None
        updated.append({**item, "kcal": kcal, "grams": grams})
    total_kcal = sum(it["kcal"] for it in updated if it["kcal"])
    return jsonify({"items": updated, "total_kcal": total_kcal})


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
    print(f"  Nutrition:  USDA + Open Food Facts")
    print(f"\n  Open http://localhost:5000\n")
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", host="0.0.0.0", port=5000)
