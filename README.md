# Deipneus

Baking science AI agent with inventory tracking, recipe matching, and ingredient substitution support.

## Quick Start

```bash
cd ~/Deipneus && make install
```

This registers the Deipneus personality in Hermes, symlinks all skills into Hermes, installs the systemd service for auto-start, and sets up daily database backups.

Access at **http://localhost:8686**

Toggle the agent personality in chat:
```
/personality deipneus
```

## User Flow

For a complete guide on how to set up Deipneus, manage inventory, add recipes, convert diets, and integrate with Hermes, see **[docs/FLOW.md](docs/FLOW.md)**.

## Makefile Targets

```
make install          Full install (personality + skills + systemd + backup)
make install-skills   Symlink Deipneus skills into Hermes
make uninstall        Remove everything (services, skills, personality, project dir)
make start            Start the server
make stop             Stop the server
make restart          Restart the server
make status           Show service status
make logs             Follow live service logs
make run              Run in foreground (dev)
make deploy-personality  Re-register the Deipneus personality in Hermes
make clean            Remove __pycache__ and .pyc
```

## Systemd Service (runs on boot)

Installed automatically by `make install`. You can also install manually:

```bash
sudo bash scripts/install-deipneus-service.sh
```

```bash
systemctl status deipneus        # Check status
journalctl -u deipneus -f        # Watch logs live
sudo systemctl stop deipneus     # Stop temporarily
sudo systemctl restart deipneus  # Restart
```

## Daily Backup

Installed automatically by `make install`. Also available manually:

```bash
sudo bash scripts/install-deipneus-backup-timer.sh
```

Runs daily at midnight (with up to 1 hour random delay). Checkpoints WAL journal files, compares database hash against the last backup, and only writes if something changed. Stores a single rotating file at `references/backups/deipneus.db.bak`.

```bash
systemctl list-timers --all | grep deipneus   # Check schedule
sudo systemctl start deipneus-backup.service   # Run now
journalctl -u deipneus-backup                  # View logs
```

## Skills (Deipneus-*)

All skills live in `skills/` and are symlinked into `~/.hermes/skills/` during install. They give Hermes agent the domain knowledge needed for:

| Skill | Purpose |
|-------|---------|
| `Deipneus-baking-science-conversion` | GF/DF/egg-free/vegan recipe conversion rules |
| `Deipneus-deipneus-ingredient-matching` | Auto-match recipe ingredients to inventory |
| `Deipneus-deipneus-knowledge-extractor` | Extract structured knowledge from book scans |
| `Deipneus-deipneus-recipe-extraction` | Extract recipes from cookbook photos |
| `Deipneus-deipneus-recipe-matching` | Match recipes against current inventory |
| `Deipneus-deipneus-recipe-standards` | Cookbook pattern recognition and tagging |
| `Deipneus-hermes-vision-bridge` | Bridge Deipneus to Hermes vision analysis |
| `Deipneus-ingredient-normalizer` | Strip brands, modifiers, and noise from names |
| `Deipneus-inventory-server` | Inventory server integration |
| `Deipneus-local-web-tool` | Local web tool utilities |
| `Deipneus-vision-bridge-server` | Vision bridge server integration |

## Architecture

| File | Purpose |
|------|---------|
| `server.py` | FastAPI backend + embedded SPA frontend |
| `scripts/normalize.py` | Ingredient name normalizer |
| `scripts/match_ingredients.py` | Fuzzy ingredient matching engine |
| `scripts/llm_ingredient_matcher.py` | Hermes vision-bridge ingredient resolution |
| `scripts/extract_knowledge.py` | Knowledge base extractor |
| `scripts/extract_rules.py` | Book-to-conversion-rules extractor |
| `scripts/analyze_image.py` | Vision analysis for book photo synthesis |
| `references/conversion-rules/` | Default and extracted conversion rules |
| `references/knowledge/` | Extracted baking knowledge and persona data |

## API

```
GET  /                        — Frontend SPA
GET  /docs                    — FastAPI Swagger UI
GET  /api/items               — Inventory tree
POST /api/items               — Create item/container
PUT  /api/items/{id}          — Update item
GET  /api/recipes             — List all recipes
POST /api/recipes             — Create recipe
GET  /api/recipes/{id}/match  — Per-recipe matching detail
GET  /api/containers          — List containers (for move dropdown)
PUT  /api/items/{id}/move     — Move item to container or root
POST /api/sections/{id}/synthesize — Synthesize book section from photos
POST /api/recipes/extract     — Extract recipe from photo
GET  /api/recipes/search      — Search recipes by query
GET  /api/search              — Global search (items + recipes)
```

Knowledge extraction runs automatically after recipe creation/updates and book section synthesis — no cron needed.

## External Dependencies

`analyze_image.py` and `llm_ingredient_matcher.py` import from the Hermes agent's `tools.vision_tools` module — these are for vision-bridge features only and are not required for core functionality.
