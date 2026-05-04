"""Database schema + initialization for Deipneus.

Uses `routers._db` for the shared DB connection factory.
DB_PATH is set by server.py on the _db module before this module is imported.
"""
import sqlite3
from routers._db import DB_PATH


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")

    conn.execute("""CREATE TABLE IF NOT EXISTS items (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
        description TEXT DEFAULT '', parent_id INTEGER, tags TEXT DEFAULT '',
        quantity INTEGER DEFAULT 1, unit TEXT DEFAULT '',
        item_type TEXT DEFAULT 'item', scanned_name TEXT DEFAULT '',
        has_icon BOOLEAN DEFAULT FALSE, normalized BOOLEAN DEFAULT FALSE,
        matched_item_id INTEGER, match_score REAL DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")

    conn.execute("""CREATE TABLE IF NOT EXISTS recipes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
        category TEXT DEFAULT '', prep_time TEXT DEFAULT '',
        cook_time TEXT DEFAULT '', cook_temp TEXT DEFAULT '',
        servings TEXT DEFAULT '', instructions TEXT DEFAULT '',
        notes TEXT DEFAULT '', source TEXT DEFAULT '',
        source_type TEXT DEFAULT '', section_id INTEGER,
        diet_tags TEXT DEFAULT '', matched BOOLEAN DEFAULT FALSE,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (section_id) REFERENCES book_sections(id) ON DELETE SET NULL)""")

    conn.execute("""CREATE TABLE IF NOT EXISTS recipe_ingredients (
        id INTEGER PRIMARY KEY AUTOINCREMENT, recipe_id INTEGER NOT NULL,
        name TEXT NOT NULL, quantity TEXT DEFAULT '', unit TEXT DEFAULT '',
        optional BOOLEAN DEFAULT FALSE, matched_item_id INTEGER,
        match_score REAL DEFAULT 0,
        FOREIGN KEY (recipe_id) REFERENCES recipes(id) ON DELETE CASCADE)""")

    conn.execute("""CREATE TABLE IF NOT EXISTS ingredient_aliases (
        id INTEGER PRIMARY KEY AUTOINCREMENT, alias TEXT NOT NULL UNIQUE,
        item_id INTEGER NOT NULL,
        FOREIGN KEY (item_id) REFERENCES items(id) ON DELETE CASCADE)""")

    conn.execute("""CREATE TABLE IF NOT EXISTS books (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
        description TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")

    conn.execute("""CREATE TABLE IF NOT EXISTS book_sections (
        id INTEGER PRIMARY KEY AUTOINCREMENT, book_id INTEGER NOT NULL,
        name TEXT DEFAULT '', status TEXT DEFAULT 'pending',
        content TEXT DEFAULT '', content_html TEXT DEFAULT '',
        sort_idx INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE)""")

    conn.execute("""CREATE TABLE IF NOT EXISTS book_photos (
        id INTEGER PRIMARY KEY AUTOINCREMENT, section_id INTEGER NOT NULL,
        image_data TEXT NOT NULL, position INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (section_id) REFERENCES book_sections(id) ON DELETE CASCADE)""")

    for idx in [
        "CREATE INDEX IF NOT EXISTS idx_bp_section ON book_photos(section_id)",
        "CREATE INDEX IF NOT EXISTS idx_ia_alias ON ingredient_aliases(alias)",
        "CREATE INDEX IF NOT EXISTS idx_ia_item ON ingredient_aliases(item_id)",
        "CREATE INDEX IF NOT EXISTS idx_ri_recipe ON recipe_ingredients(recipe_id)",
        "CREATE INDEX IF NOT EXISTS idx_items_parent ON items(parent_id)",
    ]:
        conn.execute(idx)

    conn.commit()
    conn.close()
