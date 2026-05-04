"""Shared configuration and database connection for Deipneus routers."""
import sqlite3
from contextlib import contextmanager

DB_PATH = None          # Populated by server.py
BASE_DIR = None         # Populated by server.py
VISION_QUEUE_DIR = None # Populated by server.py


@contextmanager
def get_db():
    """Database connection context manager. Use with: `with get_db() as conn:`."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()
