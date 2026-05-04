#!/usr/bin/env python3
"""
Deipneus — recipe-to-inventory matching engine.
Modular server assembled from /routers/ submodules.

Usage: python3 server.py
Access: http://<tailscale-ip>:8686
API Docs: http://localhost:8686/docs
"""

import sqlite3, os, uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH  = os.path.join(BASE_DIR, "deipneus.db")
VISION_QUEUE_DIR = os.path.join(BASE_DIR, "vision-queue")

from contextlib import contextmanager

# ── Shared DB factory ───────────────────────────────────────────────────────
@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()

# ── App ─────────────────────────────────────────────────────────────────────
app = FastAPI(title="Deipneus API", version="1.0.0")
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")

# ── Inject shared state into router submodules ──────────────────────────────
def _wire(mod):
    """Populate a router submodule with shared server.py values."""
    import sys
    g = sys.modules.get(mod)
    if not g:
        return
    # Ensure models are importable as .models
    import routers.models as _m
    if not hasattr(g, 'ItemCreate'):
        for attr in dir(_m):
            if not attr.startswith('_'):
                setattr(g, attr, getattr(_m, attr))
    g.app = app
    g.get_db = get_db
    g.BASE_DIR = BASE_DIR
    g.DB_PATH = DB_PATH
    g.VISION_QUEUE_DIR = VISION_QUEUE_DIR
    g.run_knowledge_extraction = _rk

def _rk():
    """Knowledge extraction — fire-and-forget threaded subprocess chain."""
    import subprocess, threading
    def _do():
        try:
            e = os.path.join(BASE_DIR, "scripts", "extract_knowledge.py")
            r = subprocess.run(["python3", e], capture_output=True, text=True, timeout=300)
            if r.returncode == 0:
                print(f"[KNOWLEDGE] {r.stdout.strip().split(chr(10))[-1]}", flush=True)
            else:
                print(f"[KNOWLEDGE] failed: {r.stderr[-200:]}", flush=True)
            try:
                ru = os.path.join(BASE_DIR, "scripts", "extract_rules.py")
                rr = subprocess.run(["python3", ru], capture_output=True, text=True, timeout=300)
                if rr.returncode == 0:
                    for ln in rr.stdout.strip().split("\n"):
                        print(f"[RULES] {ln}", flush=True)
            except Exception:
                pass
        except Exception as e:
            print(f"[KNOWLEDGE] error: {e}", flush=True)
    threading.Thread(target=_do, daemon=True).start()

# ── Populate _db with DB_PATH before any module imports it ───────────────────
import routers._db
routers._db.DB_PATH = DB_PATH
routers._db.BASE_DIR = BASE_DIR
routers._db.VISION_QUEUE_DIR = VISION_QUEUE_DIR

# ── Include router submodules (each uses APIRouter) ──────────────────────────
import routers.db, routers.inventory, routers.recipes
import routers.aliases, routers.books, routers.analyze

for mod in [routers.db, routers.inventory, routers.recipes,
            routers.aliases, routers.books, routers.analyze]:
    _wire(mod)

# Each module has `router = APIRouter()` — include them all
for mod in [routers.inventory, routers.recipes, routers.aliases, routers.books, routers.analyze]:
    if hasattr(mod, 'router'):
        app.include_router(mod.router)

# ── Init tables ─────────────────────────────────────────────────────────────
routers.db.init_db()

# ── Frontend ─────────────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
def frontend():
    with open(os.path.join(BASE_DIR, "templates", "index.html")) as f:
        return f.read()

@app.get("/docs-redir", include_in_schema=False)
def docs_redirect():
    from fastapi.openapi.docs import get_swagger_ui_html
    return get_swagger_ui_html(openapi_url="/openapi.json", title="Deipneus API")

# ── Main ────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        from scripts import match_ingredients
        nm = match_ingredients.auto_match_new_ingredients(conn)
        conn.close()
        if nm > 0:
            print(f"[auto-match] Startup: {nm} new ingredients linked")
    except Exception as e:
        print(f"[auto-match] failed: {e}")
    print("Deipneus running on http://0.0.0.0:8686")
    uvicorn.run(app, host="0.0.0.0", port=8686)
