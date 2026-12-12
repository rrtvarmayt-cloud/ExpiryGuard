from contextlib import contextmanager
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import app as backend


class CustomerTransparencyTests(unittest.TestCase):
    def setUp(self):
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        database_path = Path(temporary_directory.name) / "customer-tests.db"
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
                    qr_token TEXT NOT NULL UNIQUE
                );
                CREATE TABLE discount_rules (
                    id INTEGER PRIMARY KEY,
                    min_days INTEGER NOT NULL,
                    max_days INTEGER NOT NULL,
                    discount_percent REAL NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1
                );
            """)
        finally:
            connection.close()

        backend.initialize_database()
        self.tokens = {
            "expired": "expired_batch_token_123456",
            "near": "near_expiry_batch_token_1234",
            "safe": "safe_batch_token_123456789",
        }

        with backend.get_db() as connection:
            connection.executemany("""
                INSERT INTO products (id, name, category)
                VALUES (?, ?, ?)
            """, [
                (1, "Expired Yogurt", "Dairy"),
                (2, "Near Expiry Milk", "Dairy"),
                (3, "Safe Cereal", "Breakfast"),
            ])
            connection.executemany("""
                INSERT INTO product_batches (
                    id, product_id, batch_number, quantity, price,
                    expiry_date, qr_token
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, [
                (1, 1, "EX-001", 7, 100, self.expiry(-1), self.tokens["expired"]),
                (2, 2, "NE-001", 4, 100, self.expiry(5), self.tokens["near"]),
                (3, 3, "SF-001", 12, 100, self.expiry(30), self.tokens["safe"]),
            ])
            connection.executemany("""
                INSERT INTO discount_rules (
                    min_days, max_days, discount_percent, active
                )
                VALUES (?, ?, ?, 1)
            """, [(3, 5, 10), (0, 2, 25)])

        self.client = backend.app.test_client()

    @staticmethod
    def expiry(days_from_today):
        return (date.today() + timedelta(days=days_from_today)).isoformat()

    def test_valid_near_expiry_token_returns_only_customer_safe_fields(self):
        response = self.client.get(
            f"/api/public/batch/{self.tokens['near']}"
        )

        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(set(result), {
            "product_name",
            "category",
            "batch_number",
            "expiry_date",
            "days_remaining",
            "status",
            "original_price",
            "eligible_discount",
        })
        self.assertEqual(result["status"], "Near Expiry")
        self.assertEqual(result["days_remaining"], 5)
        self.assertEqual(result["original_price"], 100)
        self.assertEqual(result["eligible_discount"], {
            "discount_percent": 10,
            "final_price": 90,
        })

    def test_invalid_token_is_not_found(self):
        response = self.client.get(
            "/api/public/batch/unknown_batch_token_123456"
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.get_json(), {"error": "Batch not found"})

    def test_malformed_token_is_not_found(self):
        response = self.client.get("/api/public/batch/not-a-valid-token")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.get_json(), {"error": "Batch not found"})

    def test_expired_batch_never_receives_a_discount(self):
        response = self.client.get(
            f"/api/public/batch/{self.tokens['expired']}"
        )

        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["status"], "Expired")
        self.assertIsNone(result["eligible_discount"])

    def test_safe_batch_has_no_discount_when_no_rule_matches(self):
        response = self.client.get(
            f"/api/public/batch/{self.tokens['safe']}"
        )

        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["status"], "Safe")
        self.assertIsNone(result["eligible_discount"])

    def test_batch_without_available_stock_has_no_discount(self):
        with backend.get_db() as connection:
            connection.execute(
                "UPDATE product_batches SET quantity = 0 WHERE id = 2"
            )

        response = self.client.get(
            f"/api/public/batch/{self.tokens['near']}"
        )

        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertIsNone(result["eligible_discount"])
        self.assertNotIn("quantity", result)

    def test_qr_code_targets_the_batch_customer_page(self):
        customer_url = "https://store.example"
        expected_url = f"{customer_url}/customer/{self.tokens['near']}"

        with patch.object(
            backend.qrcode, "make", wraps=backend.qrcode.make
        ) as make_qr:
            response = self.client.get(
                "/api/qr/2?frontend=https%3A%2F%2Fstore.example"
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/png")
        make_qr.assert_called_once_with(expected_url)


if __name__ == "__main__":
    unittest.main()
