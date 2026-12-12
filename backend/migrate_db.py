import sqlite3
import shutil
import secrets
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "database" / "expiryguard.db"
BACKUP_PATH = BASE_DIR / "database" / (
    f"expiryguard_before_migration_{datetime.now():%Y%m%d_%H%M%S}.db"
)


def migrate():
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Database not found: {DB_PATH}")

    # Create an additional database backup.
    shutil.copy2(DB_PATH, BACKUP_PATH)
    print(f"Database backup created: {BACKUP_PATH.name}")

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    try:
        conn.execute("PRAGMA foreign_keys = ON")

        tables = {
            row["name"]
            for row in conn.execute("""
                SELECT name FROM sqlite_master
                WHERE type = 'table'
            """)
        }

        # Check whether this is the original database.
        if "products" not in tables:
            raise RuntimeError("Original products table was not found.")

        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(products)")
        }

        # Avoid accidentally running the migration twice.
        if "product_batches" in tables:
            print("Migration already appears to be completed.")
            return

        required_columns = {
            "name", "category", "batch_number",
            "quantity", "price", "expiry_date"
        }

        if not required_columns.issubset(columns):
            raise RuntimeError(
                "Unexpected products table structure. Migration stopped."
            )

        conn.execute("BEGIN")

        # Preserve the original table under a legacy name.
        conn.execute("""
            ALTER TABLE products RENAME TO legacy_products
        """)

        # Product master table.
        conn.execute("""
            CREATE TABLE products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Individual batches with separate expiry dates.
        conn.execute("""
            CREATE TABLE product_batches (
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

        # Store discount policies.
        conn.execute("""
            CREATE TABLE discount_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                min_days INTEGER NOT NULL,
                max_days INTEGER NOT NULL,
                discount_percent REAL NOT NULL,
                active INTEGER NOT NULL DEFAULT 1
            )
        """)

        # Sales records.
        conn.execute("""
            CREATE TABLE sales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                unit_price REAL NOT NULL,
                sold_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (batch_id)
                    REFERENCES product_batches(id)
            )
        """)

        # Wastage records.
        conn.execute("""
            CREATE TABLE wastage_records (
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

        # Expiry and discount settings.
        conn.execute("""
            CREATE TABLE app_settings (
                setting_key TEXT PRIMARY KEY,
                setting_value TEXT NOT NULL
            )
        """)

        # Preserve original product IDs and create one batch
        # for every existing product.
        old_products = conn.execute("""
            SELECT * FROM legacy_products ORDER BY id
        """).fetchall()

        for old in old_products:
            conn.execute("""
                INSERT INTO products (id, name, category)
                VALUES (?, ?, ?)
            """, (
                old["id"],
                old["name"],
                old["category"]
            ))

            conn.execute("""
                INSERT INTO product_batches (
                    id, product_id, batch_number,
                    quantity, price, expiry_date, qr_token
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                old["id"],
                old["id"],
                old["batch_number"],
                old["quantity"],
                old["price"],
                old["expiry_date"],
                secrets.token_urlsafe(18)
            ))

        # Default expiry thresholds.
        defaults = [
            ("safe_days", "7"),
            ("near_expiry_min_days", "3"),
            ("urgent_days", "2")
        ]

        conn.executemany("""
            INSERT INTO app_settings (setting_key, setting_value)
            VALUES (?, ?)
        """, defaults)

        # Initial configurable discount examples.
        discount_defaults = [
            (3, 5, 10),
            (1, 2, 20),
            (0, 0, 30)
        ]

        conn.executemany("""
            INSERT INTO discount_rules (
                min_days, max_days, discount_percent
            )
            VALUES (?, ?, ?)
        """, discount_defaults)

        conn.commit()

        print("\nDATABASE MIGRATION SUCCESSFUL!")
        print(f"Products migrated: {len(old_products)}")

        batch_count = conn.execute("""
            SELECT COUNT(*) FROM product_batches
        """).fetchone()[0]

        print(f"Batches created: {batch_count}")
        print("Original records preserved in legacy_products.")
        print("New database tables created successfully.")

    except Exception:
        conn.rollback()
        print("Migration failed. Database transaction rolled back.")
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    migrate()