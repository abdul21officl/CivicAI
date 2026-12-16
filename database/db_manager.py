"""
db_manager.py
-------------
Single point of contact for all SQLite operations in CivicAI.

Design notes:
- Uses sqlite3 with `check_same_thread=False` since CustomTkinter apps
  may perform DB calls from callbacks on the main thread only, but this
  keeps the connection flexible if background threads are added later.
- A single DatabaseManager instance (singleton pattern) is shared across
  the whole application via `get_db()`.
"""

import sqlite3
import os
import sys
from contextlib import contextmanager

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config


class DatabaseManager:
    """Wraps a SQLite connection and exposes helper CRUD methods."""

    _instance = None

    def __new__(cls):
        # Singleton so every part of the app shares one DB connection.
        if cls._instance is None:
            cls._instance = super(DatabaseManager, cls).__new__(cls)
            cls._instance._init_connection()
        return cls._instance

    def _init_connection(self):
        os.makedirs(os.path.dirname(config.DATABASE_PATH), exist_ok=True)
        self.conn = sqlite3.connect(config.DATABASE_PATH, check_same_thread=False)
        self.conn.execute("PRAGMA foreign_keys = ON;")
        self.conn.row_factory = sqlite3.Row
        self.cursor = self.conn.cursor()
        self._create_tables()

    # ------------------------------------------------------------------
    # SCHEMA CREATION
    # ------------------------------------------------------------------
    def _create_tables(self):
        schema = """
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            full_name TEXT NOT NULL,
            mobile TEXT NOT NULL,
            whatsapp TEXT,
            email TEXT UNIQUE NOT NULL,
            district TEXT,
            taluk TEXT,
            village_city TEXT,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'citizen',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS officers (
            officer_id TEXT PRIMARY KEY,
            full_name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            mobile TEXT,
            department TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS complaints (
            complaint_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            category TEXT NOT NULL,
            ai_title TEXT,
            ai_summary TEXT,
            description TEXT,
            severity TEXT,
            priority TEXT,
            department TEXT,
            status TEXT DEFAULT 'Received',
            fake_check_label TEXT DEFAULT 'Genuine',
            image_path TEXT,
            video_path TEXT,
            pdf_path TEXT,
            document_path TEXT,
            voice_path TEXT,
            latitude REAL,
            longitude REAL,
            before_photo TEXT,
            after_photo TEXT,
            verification_result TEXT,
            officer_id TEXT,
            reject_reason TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        );

        CREATE TABLE IF NOT EXISTS suggestions (
            suggestion_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            suggestion_type TEXT NOT NULL,
            description TEXT,
            location TEXT,
            merged_into TEXT,
            status TEXT DEFAULT 'Submitted',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        );

        CREATE TABLE IF NOT EXISTS app_settings (
            setting_key TEXT PRIMARY KEY,
            setting_value TEXT
        );

        CREATE TABLE IF NOT EXISTS schemes (
            scheme_id TEXT PRIMARY KEY,
            category TEXT NOT NULL,
            name TEXT NOT NULL,
            eligibility TEXT,
            benefits TEXT,
            documents_required TEXT
        );

        CREATE TABLE IF NOT EXISTS disaster_alerts (
            alert_id TEXT PRIMARY KEY,
            alert_type TEXT NOT NULL,
            message TEXT NOT NULL,
            area TEXT,
            severity TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS government_events (
            event_id TEXT PRIMARY KEY,
            event_type TEXT NOT NULL,
            title TEXT NOT NULL,
            location TEXT,
            event_date TEXT,
            description TEXT
        );

        CREATE TABLE IF NOT EXISTS departments (
            department_id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            head_officer TEXT,
            contact_email TEXT
        );

        CREATE TABLE IF NOT EXISTS government_offices (
            office_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            office_type TEXT NOT NULL,
            address TEXT,
            phone TEXT,
            district TEXT NOT NULL,
            taluk TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS government_hospitals (
            hospital_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            hospital_type TEXT NOT NULL,
            address TEXT,
            phone TEXT,
            district TEXT NOT NULL,
            taluk TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS gov_service_guides (
            service_key TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            aliases TEXT,
            process TEXT NOT NULL,
            documents_required TEXT NOT NULL,
            where_to_apply TEXT,
            notes TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS notifications_log (
            log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT,
            channel TEXT,
            subject TEXT,
            message TEXT,
            status TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        -- Disaster Alert module (v2 - Palani redesign): last successfully
        -- fetched live weather reading, so the page always has something
        -- real to show even when location permission is off / offline.
        CREATE TABLE IF NOT EXISTS weather_cache (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            city TEXT,
            temperature_c REAL,
            feels_like_c REAL,
            condition TEXT,
            humidity_pct REAL,
            wind_speed_kmh REAL,
            rain_chance_pct REAL,
            uv_index REAL,
            pressure_hpa REAL,
            visibility_km REAL,
            source TEXT,
            updated_at TEXT
        );

        -- Disaster Alert module: current status shown on the citizen page,
        -- set only from the Admin Dashboard.
        CREATE TABLE IF NOT EXISTS disaster_status (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            status TEXT NOT NULL DEFAULT 'NORMAL',
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        -- Disaster Alert module: announcements managed by the Admin Dashboard.
        CREATE TABLE IF NOT EXISTS announcements (
            announcement_id TEXT PRIMARY KEY,
            title TEXT,
            message TEXT NOT NULL,
            pinned INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """
        self.cursor.executescript(schema)
        self.conn.commit()
        self._migrate_schema()
        self._seed_admin()
        self._seed_disaster_status()

    # ------------------------------------------------------------------
    # SCHEMA MIGRATION
    # ------------------------------------------------------------------
    def _migrate_schema(self):
        """
        Adds new columns to tables that may already exist from an older
        version of the database file, without touching existing data.
        SQLite has no 'ADD COLUMN IF NOT EXISTS', so we inspect
        PRAGMA table_info() first and only add columns that are missing.
        """
        migrations = {
            "complaints": [
                ("full_address", "TEXT"),
                ("landmark", "TEXT"),
                ("pincode", "TEXT"),
            ],
            "disaster_alerts": [
                # NULL/blank district or taluk means "applies to every area".
                ("district", "TEXT"),
                ("taluk", "TEXT"),
            ],
        }

        for table, columns in migrations.items():
            existing = {row["name"] for row in self.cursor.execute(f"PRAGMA table_info({table})").fetchall()}
            for col_name, col_type in columns:
                if col_name not in existing:
                    try:
                        self.cursor.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_type}")
                    except sqlite3.Error as e:
                        print(f"[DB MIGRATION WARNING] Could not add {table}.{col_name}: {e}")
        self.conn.commit()

    def _seed_admin(self):
        """Ensure a default admin account always exists."""
        from utils.security import hash_password  # local import avoids circular import

        self.cursor.execute("SELECT * FROM users WHERE role = 'admin' LIMIT 1")
        if self.cursor.fetchone() is None:
            self.cursor.execute(
                """INSERT INTO users
                   (user_id, full_name, mobile, whatsapp, email, district, taluk,
                    village_city, password_hash, role)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    "ADMIN001",
                    "System Administrator",
                    "9999999999",
                    "9999999999",
                    "admin@civicai.gov.in",
                    "HQ",
                    "HQ",
                    "HQ",
                    hash_password("admin123"),
                    "admin",
                ),
            )
            self.conn.commit()

    def _seed_disaster_status(self):
        """Ensure the single-row disaster_status table always has a row."""
        self.cursor.execute("SELECT COUNT(*) as c FROM disaster_status")
        if self.cursor.fetchone()["c"] == 0:
            self.cursor.execute(
                "INSERT INTO disaster_status (id, status) VALUES (1, 'NORMAL')"
            )
            self.conn.commit()

    # ------------------------------------------------------------------
    # GENERIC HELPERS
    # ------------------------------------------------------------------
    def execute(self, query, params=()):
        """Run an INSERT/UPDATE/DELETE and commit."""
        try:
            self.cursor.execute(query, params)
            self.conn.commit()
            return self.cursor
        except sqlite3.Error as e:
            print(f"[DB ERROR] {e} | Query: {query}")
            raise

    def fetch_one(self, query, params=()):
        self.cursor.execute(query, params)
        return self.cursor.fetchone()

    def fetch_all(self, query, params=()):
        self.cursor.execute(query, params)
        return self.cursor.fetchall()

    @contextmanager
    def transaction(self):
        """
        Run several statements as ONE atomic unit.

            with db.transaction() as cur:
                cur.execute(...)
                cur.execute(...)

        Commits when the block finishes; rolls everything back if any
        exception escapes. Use the yielded cursor (NOT db.execute(), which
        commits after every call) for statements inside the block.
        """
        if self.conn.in_transaction:
            self.conn.commit()
        self.cursor.execute("BEGIN IMMEDIATE")
        try:
            yield self.cursor
        except BaseException:
            self.conn.rollback()
            raise
        else:
            self.conn.commit()

    def close(self):
        self.conn.close()

    # ------------------------------------------------------------------
    # APP SETTINGS (generic key/value store, e.g. Theme Mode)
    # ------------------------------------------------------------------
    def get_setting(self, key, default=None):
        row = self.fetch_one("SELECT setting_value FROM app_settings WHERE setting_key = ?", (key,))
        return row["setting_value"] if row is not None else default

    def set_setting(self, key, value):
        self.execute(
            "INSERT INTO app_settings (setting_key, setting_value) VALUES (?, ?) "
            "ON CONFLICT(setting_key) DO UPDATE SET setting_value = excluded.setting_value",
            (key, value),
        )


def get_db() -> DatabaseManager:
    """Convenience accessor used across the whole codebase."""
    return DatabaseManager()
