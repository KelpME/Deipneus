---
name: Deipneus-local-web-tool
description: Single-file FastAPI server with embedded mobile-first frontend for local web tools on Raspberry Pi. Covers SQLite setup, systemd service, drag-and-drop touch UX, image thumbnails, responsive layout, and Pi-specific pitfalls.
category: edge-computing
---

# Local Web Tool on Raspberry Pi

Single-file FastAPI server with embedded mobile-first frontend for building local network tools on Raspberry Pi. Served on Tailscale, no auth needed.

## Architecture

- **Single Python file** — FastAPI backend + HTML/CSS/JS embedded as a string constant
- **SQLite** — zero-config database, single file, WAL mode
- **uvicorn** — ASGI server bound to `0.0.0.0` for Tailscale access
- **systemd user service** — auto-start on boot, restart on failure

## Template Structure

```python
# server.py
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
import sqlite3, uvicorn

app = FastAPI()
DB_PATH = "data.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    # ... schema ...
    conn.commit(); conn.close()

# API routes here

@app.get("/", response_class=HTMLResponse)
def frontend():
    return HTML_PAGE

HTML_PAGE = r"""<!DOCTYPE html>
<html>...embedded CSS + JS...</html>
"""

if __name__ == "__main__":
    init_db()
    uvicorn.run(app, host="0.0.0.0", port=8686)
```

## Setup Steps

### 1. Install dependencies (Pi OS requires --break-system-packages)

```bash
pip install --break-system-packages fastapi uvicorn
```

⚠️ Raspberry Pi OS enforces PEP 668. Without `--break-system-packages`, pip refuses to install. Do NOT use a venv for simple single-file tools — it complicates the systemd service path.

### 2. Create the project

```bash
mkdir -p ~/project-name
# Write server.py
```

### 3. Create systemd service

Choose **system-level** (requires sudo, starts after Tailscale) or **user-level** (no sudo, starts with user login).

**System-level (recommended for Pi servers accessible via Tailscale):**

```ini
# /etc/systemd/system/mytool.service
[Unit]
Description=My Tool Server
After=network-online.target tailscaled.service
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/home/mee/project-name
ExecStart=/usr/bin/python3 /home/mee/project-name/server.py
Restart=on-failure
RestartSec=5
User=mee
Group=mee
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
```

⚠️ **Always include `After=network-online.target tailscaled.service`** — without it, the service may start before Tailscale has an IP assigned, making the tool unreachable from other machines.

```bash
sudo systemctl daemon-reload
sudo systemctl enable mytool
sudo systemctl start mytool
```

**User-level (simpler, no sudo):**

```ini
# ~/.config/systemd/user/mytool.service
[Unit]
Description=My Tool Server
After=network.target

[Service]
Type=simple
WorkingDirectory=/home/mee/project-name
ExecStart=/usr/bin/python3 /home/mee/project-name/server.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable mytool.service
systemctl --user start mytool.service
```

⚠️ **PITFALL**: If you tested the server manually (e.g. `python3 server.py &`), kill it before starting the systemd service — the port will be held and the service will fail with `exit-code`.

```bash
sudo systemctl stop mytool  # stop the service first
sudo fuser -k 8686/tcp 2>/dev/null  # kill whatever is holding the port
sudo systemctl start mytool
```

**Auto-restart keeps relaunching old processes:** If the service has `Restart=on-failure`, stopping it via `systemctl stop` may not kill child processes fast enough. Use `sudo fuser -k <port>/tcp` after stopping to ensure the port is truly free before starting. Verify with `sudo fuser <port>/tcp` — it should print nothing.

### 4. Verify

```bash
kill $(lsof -ti:8686) 2>/dev/null
systemctl --user restart mytool.service
```

### Shortcut: Install Script

A ready-made installer is available at `scripts/install-systemd-service.sh` in this skill. Drop it into the project directory, make executable, and `sudo bash install-systemd-service.sh` (or just `bash` for user-level). It auto-detects the server file, builds the unit, and enables/starts the service.

---

## Mobile-First Frontend Patterns

### Drag and Drop (touch devices)

Use native HTML5 drag-and-drop for desktop + custom touch handling for mobile:

- **Desktop**: `dragstart/dragend/dragover/drop` events on cards
- **Touch**: `touchstart` (long-press 400ms to initiate), `touchmove` (show ghost + highlight targets), `touchend` (perform drop)
- Long-press provides `navigator.vibrate(30)` feedback
- Visual ghost element follows finger during drag
- Drop targets get `.drag-over` class with blue ring shadow

### Bottom-sheet modals

Modals slide up from bottom (`animation: slideUp`) — natural for phone UX. Use `env(safe-area-inset-bottom)` for notch-aware padding.

### Touch targets

Minimum 48px height for all interactive elements. Cards use `min-height: 48px` on `.card-inner`.

## Image Thumbnails (Pillow)

Store thumbnails as base64 in SQLite — no extra files/dirs. Resize on upload, discard original.

```python
import base64, io
from PIL import Image
THUMB_SIZE = 96
def make_thumbnail(image_bytes):
    img = Image.open(io.BytesIO(image_bytes))
    img.thumbnail((THUMB_SIZE, THUMB_SIZE), Image.LANCZOS)
    if img.mode in ('RGBA', 'P'): img = img.convert('RGB')
    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=70, optimize=True)
    return base64.b64encode(buf.getvalue()).decode()
```

Upload: `from fastapi import UploadFile, File` then `async def upload_icon(file: UploadFile = File(...))`. Serve via `Response(content=base64.b64decode(b64), media_type="image/jpeg")`. Strip `icon_data` from list endpoints — use `has_icon: bool` flag + separate GET icon endpoint instead. Requires `pip install python-multipart`.

## Responsive Desktop + Mobile

Use `@media(min-width:768px)` to switch layouts. Mobile: bottom-sheet modals, FAB. Desktop: centered modals, toolbar, CSS grid.

⚠️ FAB sub-buttons have `transform: scale(0); opacity: 0` in base CSS. Desktop media query must use `!important` to override, otherwise buttons stay invisible.

### Database Backup Strategy — Single File Rotation

Use a single backup file that only gets replaced when the database changes. No timestamp hoarding, no retention cleanup.

A reusable script is available at `scripts/backup-sqlite-single.sh` — see references for details.

**How it works:**
1. Computes MD5 of live DB vs the single backup file (e.g. `backups/app.db.bak`)
2. If hashes match — **skips entirely**, no write, instant
3. If hashes differ — overwrites the backup via `dd ... conv=fdatasync` for atomic safety
4. Runs via systemd timer (daily, `Persistent=true`, `RandomizedDelaySec=3600`)

**Why single rotation over timestamped:** 858 MB SQLite databases accumulate fast. A single rotating backup keeps disk usage at 2x the DB size (live + backup) instead of 4x or more. If you need historical snapshots, do a manual copy before risky operations.

**Deipneus example (working reference):** `~/Deipneus/backup-deipneus.sh` — single file `deipneus.db.bak`, hash-compare skip, systemd timer driven.

---

## SQLite Gotchas

⚠️ **PITFALL**: When inserting rows, you MUST specify column names if not providing all values. SQLite does not apply DEFAULT values for omitted columns in INSERT unless column names are explicitly listed:

```python
# WRONG — fails if table has more columns than values provided
conn.execute("INSERT INTO items VALUES (NULL, ?, ?)", (name, desc))

# RIGHT — specify columns, defaults apply for omitted ones
conn.execute("INSERT INTO items (name, description) VALUES (?, ?)", (name, desc))
```

Always use parameterized queries (`?` placeholders) — never f-string SQL.

## Hierarchical Data API Design

For nested/tree data (inventory, file trees, org charts):

- `parent_id INTEGER REFERENCES items(id) ON DELETE SET NULL` — nullable FK for tree structure
- Browse: `GET /api/items?parent_id=X` — returns children of a container
- Search: `GET /api/search?q=term` — partial match across name/description/tags, returns flat results with computed breadcrumb paths
- Move: `PUT /api/items/:id/move` with `{parent_id: new_parent}`
- Delete: reparent children to grandparent (soft cascade), never cascade-delete user data
- Prevent circular references: walk parent chain before allowing move

## Breadcrumb Computation

Walk the parent chain upward from any item. Store `parent_id` only (single source of truth), compute paths on-the-fly:

```python
def get_breadcrumb(conn, item_id):
    crumbs = []
    while item_id:
        row = conn.execute("SELECT id, name, parent_id FROM items WHERE id = ?", (item_id,)).fetchone()
        if not row: break
        crumbs.insert(0, {"id": row["id"], "name": row["name"]})
        item_id = row["parent_id"]
    return crumbs
```

## PITFALL: Editing Embedded JS via str.replace()

The `HTML_PAGE = r\"\"\"...\"\"\"` raw string contains JS. Python `str.replace()` can match the WRONG occurrence of a pattern (e.g. `loadBrowse(null)` appears in multiple functions). If you target an internal call instead of the end-of-script one, the entire frontend breaks.

**Rules**:
1. Use `content.rfind()` for LAST occurrence when targeting end-of-script patterns
2. Print surrounding context before replacing to confirm it's the right spot
3. Verify brace balance after: `js.count('{') == js.count('}')`
4. Check browser console for JS errors after every edit
5. Use unique sentinel comments instead of relying on repeatable code patterns

**Better solution**: When the embedded JS grows beyond ~1000 lines, modularize (see below) — it eliminates this entire class of bugs.

---

## Modularizing: Extracting Frontend from Monolith

When `server.py` exceeds ~1500 lines (mostly frontend), extract CSS/JS/HTML into separate files. The backend stays in `server.py`, frontend moves to `static/` and `templates/`.

### Target Structure

```
project/
├── server.py            ← API routes + DB logic only
├── static/
│   ├── style.css        ← extracted from <style> block
│   └── app.js           ← extracted from <script> block
├── templates/
│   └── index.html       ← HTML shell referencing static files
└── data.db              ← untouched
```

### Step-by-Step Process

1. **Backup first** — always copy server.py AND the database before any refactor.
2. **Install the service BEFORE first launch** — write the systemd unit, enable it, then start. Never just `python3 server.py &` — if you do, the port stays held and systemd will fail with `exit-code`.
**3. Use `pgrep -a` to check if server is running** — `ps aux | grep` produces noise (matches the grep itself, the shell wrapper, etc.). `pgrep -a -f 'server.py'` is clean and reliable. **Do NOT use `ps aux | grep`** on Pi/Hermes sessions — the terminal tool misclassifies the grep output as a long-running server and blocks the command. Always prefer `pgrep -a -f`.
4. **Watch for undefined variables at module scope** — `server.py` runs as `python3 server.py` under systemd, so any bare-name reference at import time (like `_sys.path.insert()` where `_sys` was never imported) crashes the whole service on startup. The `if __name__ == "__main__"` block only runs after imports succeed. Common culprits: typos in import aliases, leftover debug code with undefined names. Check `journalctl -u <service> -n 20` for the exact line.

**2. Extract CSS** — lines between `<style>` and `</style>` tags. Strip the wrapper tags, write pure CSS to `static/style.css`.

**3. Extract JS** — lines between `<script>` and `</script>` tags. Strip wrapper tags, write pure JS to `static/app.js`. Verify no Python f-string interpolations exist in the JS (there shouldn't be if using raw triple-quotes).

**4. Create HTML template** — the `<head>` references `<link rel="stylesheet" href="/static/style.css">`, the `<body>` before `</body>` has `<script src="/static/app.js"></script>`. Everything else (meta tags, body HTML) stays in the template.

**5. Update server.py**:

```python
from fastapi.staticfiles import StaticFiles
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = FastAPI(...)
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")

@app.get("/", response_class=HTMLResponse)
def frontend():
    template_path = os.path.join(BASE_DIR, "templates", "index.html")
    with open(template_path) as f:
        return f.read()
```

**6. Delete the `HTML_PAGE = r\"\"\"...\"\"\"` block** — typically 1000-2000 lines removed from server.py.

### Key Details

- **Use `BASE_DIR`** for all path resolution — `DB_PATH`, `VISION_QUEUE_DIR`, static files, templates. Never hardcode relative paths like `"inventory.db"` — they break when cwd differs from the script directory.
- **No Jinja2 needed** — if the HTML has no Python template variables, plain `open().read()` is simpler than adding a template engine dependency.
- **Relative API URLs work** — JS `fetch('/api/...')` calls work because static files are served from the same origin.
- **StaticFiles mount must come BEFORE route definitions** — FastAPI matches routes in order, and `/static` could conflict with routes if mounted after.

### Verification Process

After each extraction step, restart the server and verify every page/section with screenshots:
1. Main inventory view (containers, icons, cards)
2. Each tab (Books, Recipes)
3. Detail views (recipe matching, What Can I Make)
4. Interactive features (modals, drag-and-drop, dropdowns)

Compare visually against pre-refactor state. Any broken styles = CSS extraction error. Any broken interactivity = JS extraction error. Any missing content = HTML template error.