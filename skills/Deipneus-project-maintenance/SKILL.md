---
name: Deipneus-project-maintenance
description: Path audits, reorganization tracking, and maintenance patterns for the Deipneus baking recipe & inventory project. Covers script relocation audits, SQLite column management, database cleanup operations, and frontend modal troubleshooting.
category: edge-computing
---

# Deipneus Project Maintenance

This project tracks specific patterns unique to how Deipneus is organized and maintained. The project lives at `~/Deipneus/` with a modular structure: `server.py` + `scripts/` + `static/` + `templates/` + `references/` + `skills/`.

## Project Structure (Current)

```
Deipneus/
├── server.py              # FastAPI backend
├── deipneus.db            # SQLite database (WAL mode)
├── Makefile               # install, restart, uninstall, etc.
├── .gitignore
├── requirements.txt
├── references/
│   ├── brands.default.json
│   ├── PERSONALITY.md
│   ├── conversion-rules/   # Diet conversion rules
│   ├── knowledge/          # Extracted book knowledge
│   └── backups/            # DB backups here
├── scripts/                # All utility/installer scripts
├── static/                 # CSS (split into /css/*.css) + app.js
├── skills/                 # Hermes skills (symlinked)
├── templates/
│   └── index.html          # SPA HTML shell
└── vision-queue/           # Image scan queue
```

## Path Reorganization Patterns

### Hardcoded path audit (do this after ANY reorganization)

Every script needs checking for these patterns:

- **`Path.home() / "Deipneus"`** — needs subdirectory appended
- **`os.path.join(BASE_DIR, ...)`** — verify still correct after move
- **Hardcoded `/home/mee/Deipneus/...`** — update to use `BASE_DIR` or new path
- **`from scripts import X`** — may need fixing after relocation
- **Shell script `DEIPNEUS_DIR="/home/mee/Deipneus"`** — usually OK but verify sub-paths

### Key path locations (update when reorganizing)

| Concept | Current Location |
|---------|-----------------|
| Conversion rules | `references/conversion-rules/` |
| Knowledge files | `references/knowledge/` |
| DB backups | `references/backups/` |
| All scripts | `scripts/` |
| CSS split files | `static/css/*.css` |
| HTML template | `templates/index.html` |

### Common breakage patterns

1. **Missing `+` in JS string concatenation** — silently drops everything after, NO JS error. Verify with `node -c static/app.js`
2. **Missing `</div>` closing tag in JS HTML strings** — entire modal content after it disappears silently
3. **SQLite `DROP COLUMN` not available** — use rebuild pattern: create new table, copy data (selecting only columns to keep), drop old, rename
4. **Terminal CWD deleted** — after `rm -rf project_dir`, shell CWD still points to deleted path, ALL commands fail. Always `cd /tmp` or `cd ~` after deleting the current directory
5. **Old service still bound to port** — kill existing process with `sudo fuser -k 8686/tcp` before starting new service
6. **`import X` vs `from scripts import X`** — bare import fails when running from project root; use `from scripts import X`

### Database column management

**Removing a column from existing database:**
```python
# Check current columns
cols = [row[1] for row in conn.execute("PRAGMA table_info(items)")]

# Safe removal (works on all SQLite versions)
if 'serial_number' in cols:
    # Create new table with desired schema
    conn.execute("""CREATE TABLE items_new (...)""")  # omit removed column
    conn.execute("""INSERT INTO items_new (...) SELECT ... FROM items""")  # omit removed column
    conn.execute("DROP TABLE items")
    conn.execute("ALTER TABLE items_new RENAME TO items")
    conn.commit()

# On startup: check and fix existing databases
if "serial_number" in cols:
    conn.execute("ALTER TABLE items DROP COLUMN serial_number")  # works in newer SQLite
    # Or use the rebuild pattern above for safety
```

### Backup integrity

After any path reorganization:
1. Test `make install` on clean restore from backup
2. Verify all systemd units start cleanly
3. Check `journalctl -u deipneus -n 20` for startup errors
4. Hit every frontend page and verify no console errors
5. Test CRUD operations (create item, edit, delete, move)

## .gitignore patterns to update after reorganization

```
# Old format (root files)
knowledge/
conversion_rules_overrides.json
rules_schema.json

# New format (references/ subdirectory)
references/knowledge/
references/backups/
references/conversion-rules/conversion_rules_overrides.json
references/conversion-rules/rules_staging.json
references/conversion-rules/rules_schema.json
```

## Frontend modal troubleshooting

When a modal appears empty or missing buttons:
1. Check browser console for JS errors
2. Verify JS string concatenation — every line must end with `+` except the last
3. Verify all HTML tags are properly closed (`<div>...</div>`)
4. Check `node -c static/app.js` for syntax errors
5. Force-reload the page (browser may cache old app.js)

## Makefile targets

| Target | Description |
|--------|-------------|
| `make install` | Full setup: personality + skills + systemd + backup timer |
| `make install-skills` | Just symlink skills into Hermes |
| `make uninstall` | Remove everything: services, skills, personality, project dir |
| `make restart` | Restart the systemd service |
| `make start/stop` | Control the systemd service |
| `make status` | Show service status |
| `make logs` | Follow live service logs |
| `make run` | Run server in foreground (dev only) |
| `make deploy-personality` | Re-register personality in Hermes |
| `make clean` | Remove __pycache__ and .pyc files |
