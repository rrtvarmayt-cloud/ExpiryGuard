
from contextlib import contextmanager
from flask import Flask, jsonify, request, send_file
from flask_cors import CORS
from pathlib import Path
from datetime import date
from io import BytesIO
import os
import sqlite3
import math
import secrets
import re
import qrcode

configured_origins = os.environ.get("CORS_ORIGINS")
if configured_origins:
    allowed_origins = [
        origin.strip().rstrip("/")
        for origin in configured_origins.split(",")
        if origin.strip()
    ]
else:
    allowed_origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": allowed_origins}})

BASE_DIR = Path(__file__).resolve().parent.parent


def resolve_database_path():
    configured_path = os.environ.get("DATABASE_PATH")
    is_render = (
        os.environ.get("RENDER", "").strip().lower() in {"1", "true", "yes"}
        or bool(os.environ.get("RENDER_SERVICE_ID"))
    )

    if configured_path:
        db_path = Path(configured_path).expanduser()
    elif is_render:
        db_path = Path("/var/data/expiryguard.db")
    else:
        db_path = BASE_DIR / "database" / "expiryguard.db"

    if not db_path.is_absolute():
        raise ValueError("DATABASE_PATH must be an absolute path")

    return db_path.resolve()


DB_PATH = resolve_database_path()


# --------------------------------------------------
# DATABASE
# --------------------------------------------------

def get_db():
    os.makedirs(DB_PATH.parent, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def database_transaction():
    connection = get_db()
    try:
        with connection as conn:
            yield conn
    finally:
        close = getattr(connection, "close", None)
        if close is not None:
            close()


def initialize_database():
    with database_transaction() as conn:
        has_existing_tables = conn.execute("""
            SELECT 1
            FROM sqlite_master
            WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
            LIMIT 1
        """).fetchone() is not None

        conn.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS product_batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                batch_number TEXT NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 0,
                price REAL NOT NULL DEFAULT 0,
                expiry_date TEXT NOT NULL,
                qr_token TEXT NOT NULL UNIQUE,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (product_id)
                    REFERENCES products(id),
                UNIQUE(product_id, batch_number)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS discount_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                min_days INTEGER NOT NULL,
                max_days INTEGER NOT NULL,
                discount_percent REAL NOT NULL,
                active INTEGER NOT NULL DEFAULT 1
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS sales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                unit_price REAL NOT NULL,
                sold_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (batch_id)
                    REFERENCES product_batches(id)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                setting_key TEXT PRIMARY KEY,
                setting_value TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS wastage_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                reason TEXT NOT NULL,
                recorded_at TEXT DEFAULT CURRENT_TIMESTAMP,
                unit_price REAL NOT NULL DEFAULT 0,
                FOREIGN KEY (batch_id)
                    REFERENCES product_batches(id)
            )
        """)

        wastage_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(wastage_records)")
        }
        if "unit_price" not in wastage_columns:
            conn.execute("""
                ALTER TABLE wastage_records
                ADD COLUMN unit_price REAL NOT NULL DEFAULT 0
            """)
            conn.execute("""
                UPDATE wastage_records
                SET unit_price = COALESCE((
                    SELECT b.price
                    FROM product_batches b
                    WHERE b.id = wastage_records.batch_id
                ), 0)
            """)

        defaults = [
            ("safe_days", "7"),
            ("near_expiry_min_days", "3"),
            ("urgent_days", "2"),
        ]

        for key, value in defaults:
            conn.execute("""
                INSERT OR IGNORE INTO app_settings
                (setting_key, setting_value)
                VALUES (?, ?)
            """, (key, value))

        if not has_existing_tables and conn.execute(
            "SELECT COUNT(*) FROM discount_rules"
        ).fetchone()[0] == 0:
            conn.executemany("""
                INSERT INTO discount_rules (
                    min_days, max_days, discount_percent
                )
                VALUES (?, ?, ?)
            """, [(3, 5, 10), (1, 2, 20), (0, 0, 30)])


initialize_database()


def get_settings(conn):
    rows = conn.execute(
        "SELECT setting_key, setting_value FROM app_settings"
    ).fetchall()

    return {row["setting_key"]: row["setting_value"] for row in rows}


# --------------------------------------------------
# EXPIRY CLASSIFICATION
# --------------------------------------------------

def classify_expiry(expiry_date, settings):
    days_left = (date.fromisoformat(expiry_date) - date.today()).days

    safe_days = int(settings.get("safe_days", 7))
    near_min = int(settings.get("near_expiry_min_days", 3))
    urgent_days = int(settings.get("urgent_days", 2))

    if days_left < 0:
        status = "Expired"
    elif days_left <= urgent_days:
        status = "Urgent"
    elif days_left <= safe_days:
        status = "Near Expiry"
    else:
        status = "Safe"

    return days_left, status


def batch_to_dict(batch, settings):
    days_left, status = classify_expiry(
        batch["expiry_date"], settings
    )

    return {
        "id": batch["id"],
        "product_id": batch["product_id"],
        "name": batch["name"],
        "category": batch["category"],
        "batch_number": batch["batch_number"],
        "quantity": batch["quantity"],
        "price": batch["price"],
        "expiry_date": batch["expiry_date"],
        "days_left": days_left,
        "status": status,
        "qr_token": batch["qr_token"],
    }


def get_all_batches(conn):
    return conn.execute("""
        SELECT
            b.*,
            p.name,
            p.category
        FROM product_batches b
        JOIN products p ON p.id = b.product_id
        ORDER BY b.expiry_date ASC
    """).fetchall()


def get_eligible_discount(days_remaining, quantity, original_price, rules):
    if days_remaining < 0 or quantity <= 0:
        return None

    for rule in rules:
        if rule["min_days"] <= days_remaining <= rule["max_days"]:
            discount_percent = float(rule["discount_percent"])
            return {
                "discount_percent": discount_percent,
                "final_price": round(
                    original_price * (1 - discount_percent / 100), 2
                )
            }

    return None


# --------------------------------------------------
# VALIDATION
# --------------------------------------------------

def validate_text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} is required")

    return value.strip()


def validate_batch(data):
    if not isinstance(data, dict):
        raise ValueError("Invalid request data")

    product_id = data.get("product_id")

    if isinstance(product_id, bool):
        raise ValueError("Invalid product ID")

    try:
        product_id = int(product_id)
        quantity = int(data.get("quantity"))
        price = float(data.get("price"))
        expiry = date.fromisoformat(data.get("expiry_date", ""))
    except (ValueError, TypeError, OverflowError):
        raise ValueError("Invalid product, quantity, price or expiry date")

    if product_id <= 0:
        raise ValueError("Invalid product ID")

    if quantity < 0:
        raise ValueError("Quantity cannot be negative")

    if not math.isfinite(price) or price < 0:
        raise ValueError("Price must be a valid non-negative number")

    return (
        product_id,
        validate_text(data.get("batch_number"), "Batch number"),
        quantity,
        price,
        expiry.isoformat()
    )


# --------------------------------------------------
# HEALTH
# --------------------------------------------------

@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "success": True,
        "message": "ExpiryGuard upgraded backend is running!"
    })


# --------------------------------------------------
# PRODUCTS
# --------------------------------------------------

@app.route("/api/products", methods=["GET"])
def get_products():
    with get_db() as conn:
        products = conn.execute("""
            SELECT
                p.*,
                COUNT(b.id) AS batch_count,
                COALESCE(SUM(b.quantity), 0) AS total_stock
            FROM products p
            LEFT JOIN product_batches b ON b.product_id = p.id
            GROUP BY p.id
            ORDER BY p.id DESC
        """).fetchall()

    return jsonify([dict(p) for p in products])


@app.route("/api/products", methods=["POST"])
def add_product():
    data = request.get_json(silent=True) or {}

    try:
        name = validate_text(data.get("name"), "Product name")
        category = validate_text(data.get("category"), "Category")

        with get_db() as conn:
            cursor = conn.execute("""
                INSERT INTO products (name, category)
                VALUES (?, ?)
            """, (name, category))

            product_id = cursor.lastrowid

        return jsonify({
            "success": True,
            "id": product_id,
            "name": name,
            "category": category
        }), 201

    except ValueError as error:
        return jsonify({"error": str(error)}), 400


# --------------------------------------------------
# BATCHES
# --------------------------------------------------

@app.route("/api/batches", methods=["GET"])
def get_batches():
    with get_db() as conn:
        settings = get_settings(conn)
        batches = get_all_batches(conn)

    return jsonify([
        batch_to_dict(batch, settings)
        for batch in batches
    ])


@app.route("/api/batches", methods=["POST"])
def add_batch():
    data = request.get_json(silent=True) or {}

    try:
        product_id, batch_number, quantity, price, expiry = (
            validate_batch(data)
        )

        token = secrets.token_urlsafe(24)

        with get_db() as conn:
            product = conn.execute(
                "SELECT id FROM products WHERE id = ?",
                (product_id,)
            ).fetchone()

            if product is None:
                return jsonify({"error": "Product not found"}), 404

            cursor = conn.execute("""
                INSERT INTO product_batches (
                    product_id, batch_number, quantity,
                    price, expiry_date, qr_token
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                product_id, batch_number, quantity,
                price, expiry, token
            ))

            batch_id = cursor.lastrowid

            batch = conn.execute("""
                SELECT b.*, p.name, p.category
                FROM product_batches b
                JOIN products p ON p.id = b.product_id
                WHERE b.id = ?
            """, (batch_id,)).fetchone()

            settings = get_settings(conn)

        return jsonify(batch_to_dict(batch, settings)), 201

    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    except sqlite3.IntegrityError:
        return jsonify({
            "error": "This batch number already exists for this product."
        }), 409


@app.route("/api/batches/<int:batch_id>", methods=["PUT"])
def update_batch(batch_id):
    data = request.get_json(silent=True) or {}

    try:
        product_id, batch_number, quantity, price, expiry = (
            validate_batch(data)
        )

        with get_db() as conn:
            cursor = conn.execute("""
                UPDATE product_batches
                SET product_id = ?,
                    batch_number = ?,
                    quantity = ?,
                    price = ?,
                    expiry_date = ?
                WHERE id = ?
            """, (
                product_id, batch_number, quantity,
                price, expiry, batch_id
            ))

            if cursor.rowcount == 0:
                return jsonify({"error": "Batch not found"}), 404

        return jsonify({"success": True, "message": "Batch updated"})

    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    except sqlite3.IntegrityError:
        return jsonify({"error": "Duplicate batch number"}), 409


@app.route("/api/batches/<int:batch_id>", methods=["DELETE"])
def delete_batch(batch_id):
    try:
        with get_db() as conn:
            cursor = conn.execute(
                "DELETE FROM product_batches WHERE id = ?",
                (batch_id,)
            )

            if cursor.rowcount == 0:
                return jsonify({"error": "Batch not found"}), 404
    except sqlite3.IntegrityError:
        return jsonify({
            "error": "Batch cannot be deleted while sales or wastage history exists."
        }), 409

    return jsonify({"success": True, "message": "Batch deleted"})


# --------------------------------------------------
# DASHBOARD
# --------------------------------------------------

@app.route("/api/dashboard", methods=["GET"])
def dashboard():
    with get_db() as conn:
        settings = get_settings(conn)
        batches = get_all_batches(conn)

        product_count = conn.execute(
            "SELECT COUNT(*) FROM products"
        ).fetchone()[0]

        items = [
            batch_to_dict(batch, settings)
            for batch in batches
        ]

        return jsonify({
            "total_products": product_count,
            "total_batches": len(items),
            "safe": sum(x["status"] == "Safe" for x in items),
            "near_expiry": sum(
                x["status"] == "Near Expiry" for x in items
            ),
            "urgent": sum(x["status"] == "Urgent" for x in items),
            "expired": sum(x["status"] == "Expired" for x in items),
            "total_stock": sum(x["quantity"] for x in items),
            "stock_value": round(
                sum(x["quantity"] * x["price"] for x in items), 2
            )
        })


# --------------------------------------------------
# EXPIRY ALERTS
# --------------------------------------------------

@app.route("/api/alerts", methods=["GET"])
def alerts():
    with get_db() as conn:
        settings = get_settings(conn)
        batches = get_all_batches(conn)

    items = [
        batch_to_dict(batch, settings)
        for batch in batches
    ]

    return jsonify([
        item for item in items
        if item["status"] != "Safe"
    ])


# --------------------------------------------------
# DISCOUNT RECOMMENDATIONS
# --------------------------------------------------

@app.route("/api/discounts", methods=["GET"])
def discounts():
    with get_db() as conn:
        settings = get_settings(conn)
        batches = get_all_batches(conn)

        rules = conn.execute("""
            SELECT * FROM discount_rules
            WHERE active = 1
            ORDER BY discount_percent DESC
        """).fetchall()

    recommendations = []

    for batch in batches:
        item = batch_to_dict(batch, settings)
        days = item["days_left"]

        original_price = float(item["price"])
        offer = get_eligible_discount(
            days, item["quantity"], original_price, rules
        )
        if offer is None:
            continue

        recommendations.append({
            **item,
            "discount_percent": offer["discount_percent"],
            "original_price": original_price,
            "offer_price": offer["final_price"],
            "potential_revenue": round(
                offer["final_price"] * item["quantity"], 2
            )
        })

    return jsonify(recommendations)


# --------------------------------------------------
# DISCOUNT RULE MANAGEMENT
# --------------------------------------------------

@app.route("/api/discount-rules", methods=["GET"])
def get_discount_rules():
    with get_db() as conn:
        rules = conn.execute("""
            SELECT * FROM discount_rules ORDER BY min_days
        """).fetchall()

    return jsonify([dict(rule) for rule in rules])


@app.route("/api/discount-rules", methods=["POST"])
def add_discount_rule():
    data = request.get_json(silent=True) or {}

    try:
        min_days = int(data["min_days"])
        max_days = int(data["max_days"])
        discount = float(data["discount_percent"])

        if min_days < 0 or max_days < min_days:
            raise ValueError("Invalid day range")

        if not math.isfinite(discount) or not 0 <= discount <= 100:
            raise ValueError("Discount must be between 0 and 100")

        with get_db() as conn:
            cursor = conn.execute("""
                INSERT INTO discount_rules (
                    min_days, max_days, discount_percent
                )
                VALUES (?, ?, ?)
            """, (min_days, max_days, discount))

        return jsonify({
            "success": True,
            "id": cursor.lastrowid
        }), 201

    except (ValueError, TypeError, KeyError):
        return jsonify({"error": "Invalid discount rule"}), 400


# --------------------------------------------------
# CUSTOMER TRANSPARENCY
# --------------------------------------------------

@app.route("/api/public/batch/<token>", methods=["GET"])
def public_batch(token):
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,128}", token):
        return jsonify({"error": "Batch not found"}), 404

    with get_db() as conn:
        batch = conn.execute("""
            SELECT
                b.batch_number, b.quantity,
                b.price, b.expiry_date,
                p.name, p.category
            FROM product_batches b
            JOIN products p ON p.id = b.product_id
            WHERE b.qr_token = ?
        """, (token,)).fetchone()

        settings = get_settings(conn)

        rules = conn.execute("""
            SELECT * FROM discount_rules
            WHERE active = 1
            ORDER BY discount_percent DESC
        """).fetchall()

    if batch is None:
        return jsonify({"error": "Batch not found"}), 404

    days_remaining, status = classify_expiry(batch["expiry_date"], settings)
    original_price = float(batch["price"])
    offer = get_eligible_discount(
        days_remaining, batch["quantity"], original_price, rules
    )

    return jsonify({
        "product_name": batch["name"],
        "category": batch["category"],
        "batch_number": batch["batch_number"],
        "expiry_date": batch["expiry_date"],
        "days_remaining": days_remaining,
        "status": status,
        "original_price": original_price,
        "eligible_discount": offer
    })


# --------------------------------------------------
# QR CODE GENERATION
# --------------------------------------------------

@app.route("/api/qr/<int:batch_id>", methods=["GET"])
def generate_qr(batch_id):
    with get_db() as conn:
        batch = conn.execute("""
            SELECT qr_token FROM product_batches
            WHERE id = ?
        """, (batch_id,)).fetchone()

    if batch is None:
        return jsonify({"error": "Batch not found"}), 404

    frontend_url = request.args.get(
        "frontend",
        "http://localhost:5173"
    ).rstrip("/")

    public_url = (
        f"{frontend_url}/customer/{batch['qr_token']}"
    )

    qr = qrcode.make(public_url)

    image_buffer = BytesIO()
    qr.save(image_buffer, format="PNG")
    image_buffer.seek(0)

    return send_file(
        image_buffer,
        mimetype="image/png",
        download_name=f"expiryguard_batch_{batch_id}.png"
    )


# --------------------------------------------------
# SALES
# --------------------------------------------------

@app.route("/api/sales", methods=["POST"])
def record_sale():
    data = request.get_json(silent=True) or {}

    try:
        raw_batch_id = data["batch_id"]
        raw_quantity = data["quantity"]
        if (
            isinstance(raw_batch_id, bool)
            or isinstance(raw_quantity, bool)
            or (
                isinstance(raw_batch_id, float)
                and not raw_batch_id.is_integer()
            )
            or (
                isinstance(raw_quantity, float)
                and not raw_quantity.is_integer()
            )
        ):
            raise ValueError()

        batch_id = int(raw_batch_id)
        quantity = int(raw_quantity)

        if batch_id <= 0 or quantity <= 0:
            raise ValueError()

        with get_db() as conn:
            batch = conn.execute("""
                SELECT * FROM product_batches WHERE id = ?
            """, (batch_id,)).fetchone()

            if batch is None:
                return jsonify({"error": "Batch not found"}), 404

            settings = get_settings(conn)
            days_left, status = classify_expiry(
                batch["expiry_date"], settings
            )

            if status == "Expired":
                return jsonify({
                    "error": "Expired products cannot be sold."
                }), 400

            if quantity > batch["quantity"]:
                return jsonify({
                    "error": "Insufficient batch stock."
                }), 400

            conn.execute("""
                UPDATE product_batches
                SET quantity = quantity - ?
                WHERE id = ?
            """, (quantity, batch_id))

            conn.execute("""
                INSERT INTO sales (batch_id, quantity, unit_price)
                VALUES (?, ?, ?)
            """, (batch_id, quantity, batch["price"]))

        return jsonify({
            "success": True,
            "message": "Sale recorded successfully"
        }), 201

    except (ValueError, TypeError, KeyError):
        return jsonify({"error": "Invalid sales data"}), 400


# --------------------------------------------------
# WASTAGE
# --------------------------------------------------

@app.route("/api/wastage", methods=["POST"])
def record_wastage():
    data = request.get_json(silent=True) or {}

    try:
        batch_id = int(data["batch_id"])
        quantity = int(data["quantity"])
        reason = validate_text(data.get("reason"), "Reason")

        if batch_id <= 0 or quantity <= 0:
            raise ValueError()

        with get_db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            batch = conn.execute("""
                SELECT id, quantity, price
                FROM product_batches
                WHERE id = ?
            """, (batch_id,)).fetchone()

            if batch is None:
                return jsonify({"error": "Batch not found"}), 404

            cursor = conn.execute("""
                UPDATE product_batches
                SET quantity = quantity - ?
                WHERE id = ? AND quantity >= ?
            """, (quantity, batch_id, quantity))

            if cursor.rowcount == 0:
                return jsonify({
                    "error": "Wastage quantity exceeds available stock."
                }), 400

            conn.execute("""
                INSERT INTO wastage_records (
                    batch_id, quantity, reason, unit_price
                )
                VALUES (?, ?, ?, ?)
            """, (batch_id, quantity, reason, batch["price"]))

        return jsonify({
            "success": True,
            "message": "Wastage recorded successfully"
        }), 201

    except (ValueError, TypeError, KeyError):
        return jsonify({"error": "Invalid wastage data"}), 400
    except sqlite3.Error:
        app.logger.exception("Failed to record wastage")
        return jsonify({
            "error": "Wastage could not be recorded. No stock was changed."
        }), 500


@app.route("/api/wastage", methods=["GET"])
def get_wastage_history():
    with get_db() as conn:
        records = conn.execute("""
            SELECT
                w.id,
                w.quantity,
                w.reason,
                w.recorded_at,
                w.unit_price,
                ROUND(w.quantity * w.unit_price, 2) AS financial_loss,
                p.name AS product_name,
                p.category,
                b.batch_number
            FROM wastage_records w
            JOIN product_batches b ON b.id = w.batch_id
            JOIN products p ON p.id = b.product_id
            ORDER BY w.recorded_at DESC, w.id DESC
        """).fetchall()

    return jsonify([dict(record) for record in records])


# --------------------------------------------------
# WASTAGE ANALYTICS
# --------------------------------------------------

@app.route("/api/analytics/wastage", methods=["GET"])
def wastage_analytics():
    with get_db() as conn:
        settings = get_settings(conn)
        batches = get_all_batches(conn)

        wastage = conn.execute("""
            SELECT
                COALESCE(SUM(w.quantity), 0) AS wasted_units,
                COALESCE(SUM(w.quantity * w.unit_price), 0) AS wasted_value
            FROM wastage_records w
        """).fetchone()

        product_wastage = conn.execute("""
            SELECT
                p.name AS product,
                p.category,
                SUM(w.quantity) AS wasted_units,
                ROUND(SUM(w.quantity * w.unit_price), 2) AS financial_loss
            FROM wastage_records w
            JOIN product_batches b ON b.id = w.batch_id
            JOIN products p ON p.id = b.product_id
            GROUP BY p.id, p.name, p.category
            ORDER BY wasted_units DESC, p.name
        """).fetchall()

        reason_wastage = conn.execute("""
            SELECT
                w.reason,
                SUM(w.quantity) AS wasted_units,
                ROUND(SUM(w.quantity * w.unit_price), 2) AS financial_loss
            FROM wastage_records w
            GROUP BY w.reason
            ORDER BY wasted_units DESC, w.reason
        """).fetchall()

        monthly_wastage = conn.execute("""
            SELECT
                strftime('%Y-%m', w.recorded_at) AS month,
                SUM(w.quantity) AS wasted_units,
                ROUND(SUM(w.quantity * w.unit_price), 2) AS financial_loss
            FROM wastage_records w
            WHERE strftime('%Y-%m', w.recorded_at) IS NOT NULL
            GROUP BY strftime('%Y-%m', w.recorded_at)
            ORDER BY month
        """).fetchall()

        sales = conn.execute("""
            SELECT COALESCE(SUM(quantity), 0)
            FROM sales
        """).fetchone()[0]

    items = [
        batch_to_dict(batch, settings)
        for batch in batches
    ]

    at_risk = [
        item for item in items
        if item["status"] in ("Near Expiry", "Urgent")
    ]

    expired_stock = [
        item for item in items
        if item["status"] == "Expired"
    ]

    return jsonify({
        "at_risk_units": sum(x["quantity"] for x in at_risk),
        "at_risk_value": round(
            sum(x["quantity"] * x["price"] for x in at_risk), 2
        ),
        "expired_stock_units": sum(
            x["quantity"] for x in expired_stock
        ),
        "recorded_wastage_units": wastage["wasted_units"],
        "recorded_wastage_value": round(
            wastage["wasted_value"], 2
        ),
        "product_wastage": [dict(row) for row in product_wastage],
        "reason_wastage": [dict(row) for row in reason_wastage],
        "monthly_wastage": [dict(row) for row in monthly_wastage],
        "total_units_sold": sales
    })


# --------------------------------------------------
# SETTINGS
# --------------------------------------------------

@app.route("/api/settings", methods=["GET"])
def get_app_settings():
    with get_db() as conn:
        settings = get_settings(conn)

    return jsonify(settings)


@app.route("/api/settings", methods=["PUT"])
def update_app_settings():
    data = request.get_json(silent=True) or {}

    allowed = {
        "safe_days",
        "near_expiry_min_days",
        "urgent_days"
    }

    try:
        updates = {}

        for key in allowed:
            if key in data:
                value = int(data[key])

                if value < 0:
                    raise ValueError()

                updates[key] = str(value)

        if not updates:
            return jsonify({"error": "No valid settings supplied"}), 400

        safe = int(updates.get("safe_days", "7"))
        near = int(updates.get("near_expiry_min_days", "3"))
        urgent = int(updates.get("urgent_days", "2"))

        if near > safe or urgent >= near:
            return jsonify({
                "error": "Expiry thresholds must be ordered correctly."
            }), 400

        with get_db() as conn:
            for key, value in updates.items():
                conn.execute("""
                    INSERT INTO app_settings (setting_key, setting_value)
                    VALUES (?, ?)
                    ON CONFLICT(setting_key)
                    DO UPDATE SET setting_value = excluded.setting_value
                """, (key, value))

        return jsonify({
            "success": True,
            "message": "Settings updated successfully"
        })

    except (ValueError, TypeError):
        return jsonify({"error": "Invalid settings"}), 400


# --------------------------------------------------
# START APPLICATION
# --------------------------------------------------

if __name__ == "__main__":
    print("ExpiryGuard upgraded backend starting...")
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=True
    )