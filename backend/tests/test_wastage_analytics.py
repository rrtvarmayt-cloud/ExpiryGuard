from contextlib import contextmanager
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import app as backend


class WastageAnalyticsTests(unittest.TestCase):
    def setUp(self):
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        database_path = Path(temporary_directory.name) / "wastage-tests.db"
        database_patch = patch.object(backend, "DB_PATH", database_path)
        database_patch.start()
        self.addCleanup(database_patch.stop)

        @contextmanager
        def test_connection():
            connection = sqlite3.connect(database_path)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            try:
                yield connection
                connection.commit()
            finally:
                connection.close()

        connection_patch = patch.object(backend, "get_db", test_connection)
        connection_patch.start()
        self.addCleanup(connection_patch.stop)

        connection = sqlite3.connect(database_path)
        try:
            connection.executescript("""
                CREATE TABLE products (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL
                );
                CREATE TABLE product_batches (
                    id INTEGER PRIMARY KEY,
                    product_id INTEGER NOT NULL,
                    batch_number TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    price REAL NOT NULL,
                    expiry_date TEXT NOT NULL,
                    qr_token TEXT NOT NULL
                );
                CREATE TABLE wastage_records (
                    id INTEGER PRIMARY KEY,
                    batch_id INTEGER NOT NULL,
                    quantity INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    recorded_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (batch_id) REFERENCES product_batches(id)
                );
                CREATE TABLE sales (
                    id INTEGER PRIMARY KEY,
                    batch_id INTEGER NOT NULL,
                    quantity INTEGER NOT NULL,
                    unit_price REAL NOT NULL,
                    sold_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
            """)
            connection.execute(
                "INSERT INTO products (id, name, category) VALUES (1, 'Milk', 'Dairy')"
            )
            connection.execute("""
                INSERT INTO product_batches (
                    id, product_id, batch_number, quantity, price,
                    expiry_date, qr_token
                )
                VALUES (1, 1, 'M-001', 10, 12.5, ?, 'wastage-test-token')
            """, ((date.today() + timedelta(days=30)).isoformat(),))
            connection.execute("""
                INSERT INTO wastage_records (
                    id, batch_id, quantity, reason, recorded_at
                )
                VALUES (1, 1, 1, 'Broken', '2000-01-15 10:00:00')
            """)
            connection.commit()
        finally:
            connection.close()

        backend.initialize_database()
        self.client = backend.app.test_client()

    def test_existing_history_is_preserved_and_cost_is_backfilled(self):
        response = self.client.get("/api/wastage")

        self.assertEqual(response.status_code, 200)
        records = response.get_json()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["reason"], "Broken")
        self.assertEqual(records[0]["quantity"], 1)
        self.assertEqual(records[0]["unit_price"], 12.5)
        self.assertEqual(records[0]["financial_loss"], 12.5)

    def test_recording_wastage_updates_stock_history_and_analytics(self):
        response = self.client.post("/api/wastage", json={
            "batch_id": 1,
            "quantity": 3,
            "reason": "Spoiled",
        })

        self.assertEqual(response.status_code, 201)
        with backend.get_db() as connection:
            batch = connection.execute(
                "SELECT quantity FROM product_batches WHERE id = 1"
            ).fetchone()
            connection.execute(
                "UPDATE product_batches SET price = 20 WHERE id = 1"
            )
        self.assertEqual(batch["quantity"], 7)

        history_response = self.client.get("/api/wastage")
        self.assertEqual(history_response.status_code, 200)
        history = history_response.get_json()
        new_record = next(record for record in history if record["reason"] == "Spoiled")
        self.assertEqual(new_record["unit_price"], 12.5)
        self.assertEqual(new_record["financial_loss"], 37.5)

        analytics_response = self.client.get("/api/analytics/wastage")
        self.assertEqual(analytics_response.status_code, 200)
        analytics = analytics_response.get_json()
        self.assertEqual(analytics["recorded_wastage_units"], 4)
        self.assertEqual(analytics["recorded_wastage_value"], 50)
        self.assertEqual(analytics["product_wastage"], [{
            "product": "Milk",
            "category": "Dairy",
            "wasted_units": 4,
            "financial_loss": 50,
        }])
        reasons = {item["reason"]: item for item in analytics["reason_wastage"]}
        self.assertEqual(reasons["Spoiled"]["wasted_units"], 3)
        self.assertEqual(reasons["Spoiled"]["financial_loss"], 37.5)
        monthly = {item["month"]: item for item in analytics["monthly_wastage"]}
        self.assertEqual(monthly["2000-01"]["wasted_units"], 1)
        current_month = date.today().strftime("%Y-%m")
        self.assertEqual(monthly[current_month]["wasted_units"], 3)

    def test_quantity_above_stock_is_rejected_without_writes(self):
        response = self.client.post("/api/wastage", json={
            "batch_id": 1,
            "quantity": 11,
            "reason": "Spoiled",
        })

        self.assertEqual(response.status_code, 400)
        with backend.get_db() as connection:
            batch_quantity = connection.execute(
                "SELECT quantity FROM product_batches WHERE id = 1"
            ).fetchone()["quantity"]
            record_count = connection.execute(
                "SELECT COUNT(*) FROM wastage_records"
            ).fetchone()[0]
        self.assertEqual(batch_quantity, 10)
        self.assertEqual(record_count, 1)

    def test_insert_failure_rolls_back_the_stock_decrement(self):
        with backend.get_db() as connection:
            connection.execute("""
                CREATE TRIGGER reject_wastage
                BEFORE INSERT ON wastage_records
                BEGIN
                    SELECT RAISE(ABORT, 'forced insert failure');
                END;
            """)

        response = self.client.post("/api/wastage", json={
            "batch_id": 1,
            "quantity": 2,
            "reason": "Damaged",
        })

        self.assertEqual(response.status_code, 500)
        self.assertIn("No stock was changed", response.get_json()["error"])
        with backend.get_db() as connection:
            batch_quantity = connection.execute(
                "SELECT quantity FROM product_batches WHERE id = 1"
            ).fetchone()["quantity"]
            record_count = connection.execute(
                "SELECT COUNT(*) FROM wastage_records"
            ).fetchone()[0]
        self.assertEqual(batch_quantity, 10)
        self.assertEqual(record_count, 1)

    def test_missing_batch_is_rejected(self):
        response = self.client.post("/api/wastage", json={
            "batch_id": 999,
            "quantity": 1,
            "reason": "Damaged",
        })

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.get_json(), {"error": "Batch not found"})

    def test_batch_with_wastage_history_cannot_be_deleted(self):
        response = self.client.delete("/api/batches/1")

        self.assertEqual(response.status_code, 409)
        with backend.get_db() as connection:
            batch_exists = connection.execute(
                "SELECT COUNT(*) FROM product_batches WHERE id = 1"
            ).fetchone()[0]
            history_count = connection.execute(
                "SELECT COUNT(*) FROM wastage_records WHERE batch_id = 1"
            ).fetchone()[0]
        self.assertEqual(batch_exists, 1)
        self.assertEqual(history_count, 1)


if __name__ == "__main__":
    unittest.main()
