"""Local SQLite cache for INPI trademark data."""

import json
import logging
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

logger = logging.getLogger(__name__)

DB_PATH = Path(__file__).parent / "data" / "cache.db"


class TrademarkCache:
    """SQLite-backed cache for trademark notices and images."""

    def __init__(self, db_path: Path = DB_PATH, ttl_days: int = 30):
        self.db_path = db_path
        self.ttl_days = ttl_days
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        with self._conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS notices (
                    registration_number TEXT PRIMARY KEY,
                    xml_data TEXT NOT NULL,
                    enriched_json TEXT,
                    fetched_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS images (
                    registration_number TEXT PRIMARY KEY,
                    image_data BLOB,
                    has_image INTEGER NOT NULL DEFAULT 0,
                    fetched_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_notices_fetched ON notices(fetched_at);
                CREATE INDEX IF NOT EXISTS idx_images_fetched ON images(fetched_at);
            """)

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _is_fresh(self, fetched_at: str) -> bool:
        """Check if a cached entry is still within TTL."""
        fetched = datetime.fromisoformat(fetched_at)
        return datetime.now() - fetched < timedelta(days=self.ttl_days)

    # --- Notice cache ---

    def get_notice(self, registration_number: str) -> str | None:
        """Get cached XML notice, or None if not cached or expired."""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT xml_data, fetched_at FROM notices WHERE registration_number = ?",
                (registration_number,),
            ).fetchone()

        if row and self._is_fresh(row[1]):
            return row[0]
        return None

    def put_notice(self, registration_number: str, xml_data: str):
        """Store an XML notice in cache."""
        with self._conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO notices (registration_number, xml_data, fetched_at) VALUES (?, ?, ?)",
                (registration_number, xml_data, datetime.now().isoformat()),
            )

    def get_enriched(self, registration_number: str) -> dict | None:
        """Get cached enriched trademark data."""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT enriched_json, fetched_at FROM notices WHERE registration_number = ?",
                (registration_number,),
            ).fetchone()

        if row and row[0] and self._is_fresh(row[1]):
            return json.loads(row[0])
        return None

    def put_enriched(self, registration_number: str, data: dict):
        """Store enriched trademark data alongside the notice."""
        with self._conn() as conn:
            conn.execute(
                "UPDATE notices SET enriched_json = ? WHERE registration_number = ?",
                (json.dumps(data, ensure_ascii=False, default=str), registration_number),
            )

    # --- Image cache ---

    def get_image(self, registration_number: str) -> tuple[bool, bytes | None]:
        """Get cached image. Returns (found_in_cache, image_data_or_None)."""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT image_data, has_image, fetched_at FROM images WHERE registration_number = ?",
                (registration_number,),
            ).fetchone()

        if row and self._is_fresh(row[2]):
            if row[1]:  # has_image
                return True, row[0]
            return True, None  # Cached "no image" result
        return False, None

    def put_image(self, registration_number: str, image_data: bytes | None):
        """Store an image (or absence of image) in cache."""
        with self._conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO images (registration_number, image_data, has_image, fetched_at) VALUES (?, ?, ?, ?)",
                (registration_number, image_data, 1 if image_data else 0, datetime.now().isoformat()),
            )

    # --- Maintenance ---

    def cleanup_expired(self):
        """Remove entries older than TTL."""
        cutoff = (datetime.now() - timedelta(days=self.ttl_days)).isoformat()
        with self._conn() as conn:
            deleted_notices = conn.execute("DELETE FROM notices WHERE fetched_at < ?", (cutoff,)).rowcount
            deleted_images = conn.execute("DELETE FROM images WHERE fetched_at < ?", (cutoff,)).rowcount
        if deleted_notices or deleted_images:
            logger.info("Cache cleanup: removed %d notices, %d images", deleted_notices, deleted_images)

    def stats(self) -> dict:
        """Return cache statistics."""
        with self._conn() as conn:
            notices = conn.execute("SELECT COUNT(*) FROM notices").fetchone()[0]
            images = conn.execute("SELECT COUNT(*) FROM images").fetchone()[0]
        return {"notices": notices, "images": images, "db_path": str(self.db_path)}
