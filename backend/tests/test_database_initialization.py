from contextlib import contextmanager
import os
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import app as backend
import migrate_db


class DatabaseInitializationTests(unittest.TestCase):
    def setUp(self):
        self.original_get_db = backend.get_db
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        database_path = Path(temporary_directory.name) / "nested" / "expiryguard.db"
        database_patch = patch.object(backend, "DB_PATH", database_path)
        database_patch.start()
        self.addCleanup(database_patch.stop)

        connection = backend.get_db()
        connection.close()

        @contextmanager
        def managed_connection():
            connection = sqlite3.connect(database_path)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            try:
                yield connection
                connection.commit()
            finally:
                connection.close()

        connection_patch = patch.object(backend, "get_db", managed_connection)
        connection_patch.start()
        self.addCleanup(connection_patch.stop)

        backend.initialize_database()
        self.client = backend.app.test_client()

    def test_creates_parent_directory_and_required_schema(self):
        self.assertTrue(backend.DB_PATH.parent.is_dir())
        with backend.get_db() as connection:
            tables = {
                row["name"]
                for row in connection.execute("""
                    SELECT name FROM sqlite_master WHERE type = 'table'
                """)
            }

        self.assertTrue({
            "products",
            "product_batches",
            "discount_rules",
            "sales",
            "wastage_records",
            "app_settings",
        }.issubset(tables))
        self.assertEqual(len(self.client.get("/api/discount-rules").get_json()), 3)

    def test_dashboard_inventory_alert_and_analytics_apis_work_after_first_boot(self):
        product_response = self.client.post("/api/products", json={
            "name": "First-boot Milk",
            "category": "Dairy",
        })
        self.assertEqual(product_response.status_code, 201)
        product_id = product_response.get_json()["id"]

        batch_response = self.client.post("/api/batches", json={
            "product_id": product_id,
            "batch_number": "FB-001",
            "quantity": 6,
            "price": 4.25,
            "expiry_date": (date.today() + timedelta(days=1)).isoformat(),
        })
        self.assertEqual(batch_response.status_code, 201)
        batch = batch_response.get_json()

        get_paths = [
            "/api/health",
            "/api/products",
            "/api/batches",
            "/api/dashboard",
            "/api/alerts",
            "/api/discounts",
            "/api/discount-rules",
            "/api/analytics/wastage",
            "/api/wastage",
            "/api/settings",
            f"/api/public/batch/{batch['qr_token']}",
        ]
        for path in get_paths:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

        self.assertEqual(
            self.client.get("/api/dashboard").get_json()["total_batches"], 1
        )
        self.assertEqual(
            self.client.get("/api/batches").get_json()[0]["quantity"], 6
        )
        self.assertEqual(len(self.client.get("/api/alerts").get_json()), 1)

        qr_response = self.client.get(f"/api/qr/{batch['id']}")
        self.assertEqual(qr_response.status_code, 200)
        self.assertEqual(qr_response.mimetype, "image/png")

        sale_response = self.client.post("/api/sales", json={
            "batch_id": batch["id"],
            "quantity": 1,
        })
        self.assertEqual(sale_response.status_code, 201)

        wastage_response = self.client.post("/api/wastage", json={
            "batch_id": batch["id"],
            "quantity": 2,
            "reason": "Damaged",
        })
        self.assertEqual(wastage_response.status_code, 201)
        self.assertEqual(
            self.client.get("/api/batches").get_json()[0]["quantity"], 3
        )

        settings_response = self.client.put("/api/settings", json={
            "urgent_days": 2,
            "near_expiry_min_days": 3,
            "safe_days": 10,
        })
        self.assertEqual(settings_response.status_code, 200)
        rule_response = self.client.post("/api/discount-rules", json={
            "min_days": 8,
            "max_days": 9,
            "discount_percent": 5,
        })
        self.assertEqual(rule_response.status_code, 201)
        self.assertEqual(self.client.delete(
            f"/api/batches/{batch['id']}"
        ).status_code, 409)

    def test_database_path_overrides_match_between_application_and_migration(self):
        configured_path = Path(backend.DB_PATH.parent) / "configured.db"
        with patch.dict(os.environ, {"DATABASE_PATH": str(configured_path)}):
            self.assertEqual(
                backend.resolve_database_path(), configured_path.resolve()
            )
            self.assertEqual(
                migrate_db.resolve_database_path(), configured_path.resolve()
            )

    def test_migration_command_safely_initializes_a_missing_database(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            fresh_path = Path(temporary_directory) / "new" / "expiryguard.db"
            with (
                patch.object(backend, "DB_PATH", fresh_path),
                patch.object(migrate_db, "DB_PATH", fresh_path),
                patch.object(backend, "get_db", self.original_get_db),
            ):
                migrate_db.migrate()

            self.assertTrue(fresh_path.is_file())
            connection = sqlite3.connect(fresh_path)
            try:
                tables = {
                    row[0]
                    for row in connection.execute("""
                        SELECT name FROM sqlite_master WHERE type = 'table'
                    """)
                }
            finally:
                connection.close()
            self.assertTrue({
                "products",
                "product_batches",
                "discount_rules",
                "sales",
                "wastage_records",
                "app_settings",
            }.issubset(tables))

    def test_reinitializing_does_not_replace_existing_inventory(self):
        product_response = self.client.post("/api/products", json={
            "name": "Preserved Product",
            "category": "Grocery",
        })
        self.assertEqual(product_response.status_code, 201)

        backend.initialize_database()

        products = self.client.get("/api/products").get_json()
        self.assertEqual(len(products), 1)
        self.assertEqual(products[0]["name"], "Preserved Product")
        self.assertEqual(len(self.client.get("/api/discount-rules").get_json()), 3)


if __name__ == "__main__":
    unittest.main()
