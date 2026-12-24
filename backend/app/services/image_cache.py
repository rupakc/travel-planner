"""Found hero images, kept across restarts.

A file of its own (``$DATA_DIR/image_cache.sqlite``): everything in it can be
found again, so it stays out of the main database and its backups. Every call is
best effort and blocking: run it in a worker thread."""

import json
import logging
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from ..core.config import settings

logger = logging.getLogger(__name__)

FILE_NAME = "image_cache.sqlite"
MAX_ROWS = 50_000


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(Path(settings.data_dir) / FILE_NAME, timeout=2)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS images"
        " (key TEXT PRIMARY KEY, value TEXT NOT NULL, expires REAL NOT NULL)"
    )
    return conn


def get(key: str):
    """The stored value, or None when there is none (or it expired)."""
    try:
        with closing(_connect()) as conn:
            row = conn.execute(
                "SELECT value FROM images WHERE key = ? AND expires > ?",
                (key, time.time()),
            ).fetchone()
        return json.loads(row[0]) if row else None
    except (sqlite3.Error, OSError, ValueError) as exc:
        logger.warning("image cache read failed: %s", exc)
        return None


def put(key: str, value, ttl_s: float) -> None:
    try:
        now = time.time()
        with closing(_connect()) as conn, conn:
            conn.execute(
                "INSERT OR REPLACE INTO images (key, value, expires) VALUES (?,?,?)",
                (key, json.dumps(value), now + ttl_s),
            )
            conn.execute("DELETE FROM images WHERE expires <= ?", (now,))
            conn.execute(
                "DELETE FROM images WHERE key IN (SELECT key FROM images"
                " ORDER BY expires DESC LIMIT -1 OFFSET ?)",
                (MAX_ROWS,),
            )
    except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
        logger.warning("image cache write failed: %s", exc)


def clear() -> None:
    try:
        with closing(_connect()) as conn, conn:
            conn.execute("DELETE FROM images")
    except (sqlite3.Error, OSError) as exc:
        logger.warning("image cache clear failed: %s", exc)
