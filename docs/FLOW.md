# Deipneus — User Flow Guide

## What Is Deipneus?

Deipneus is a self-hosted baking AI agent powered by Hermes. It tracks your pantry inventory, stores recipes, and helps you make ingredient substitutions based on what you actually have on hand and your dietary needs. It runs locally as a web app at `http://localhost:8686`.

The point is to give you a customizable baking expert that knows your inventory, understands your diet restrictions, and can tell you exactly what you can make — or how to adapt a recipe — using only what is already in your kitchen.

---

## Architecture

Deipneus is split into two halves:

**Frontend (web UI)** — A local FastAPI + SPA served on port 8686. Three tabs:
- **Inventory** — Hierarchical pantry (containers hold items). Add, edit, move, delete. Scan items from photos via Hermes vision.
- **Books** — Store synthesized sections from scanned baking books. Add photos, analyze, and build knowledge.
- **Recipes** — CRUD recipes with ingredients, instructions, and timing. Extract recipes from photos. The "What Can I Make" view matches recipes against your current inventory.

**Backend (Hermes skills)** — Deipneus skills live in `~/.hermes/skills/Deipneus-*`. They give Hermes agent the domain knowledge to:
- Convert recipes to gluten-free, dairy-free, egg-free, vegan, or any combination
- Extract quantitative rules from book scans and apply conversion science
- Match recipe ingredients to your inventory using the fuzzy matching engine
- Analyze photos of recipes or pantry items and turn them into structured data
- Manage recipe extraction and knowledge synthesis pipelines

The skills load automatically in Hermes — when you ask Deipneus about substitutions or what you can make, it pulls from both recipe science and your live inventory.

---

## User Flow: First-Time Setup

1. **Install**
   ```
   cd ~/Deipneus && make install
   ```
   This registers the Deipneus personality in Hermes, symlinks all skills into Hermes, installs the systemd service for auto-start, and sets up daily database backups.

2. **Open the UI** — Navigate to `http://localhost:8686` in your browser.

3. **Toggle the personality** — In chat, run:
   ```
   /personality deipneus
   ```
   Hermes now operates with the Deipneus baking expert persona.

---

## User Flow: Daily Workflow

### 1. Populate Your Inventory

Start by recording what is in your kitchen.

- Click **ADD CONTAINER** for each storage location (e.g. "Fridge", "Kitchen Pantry", "Freezer")
- Click **ADD ITEM** for individual ingredients (e.g. "Plain Flour", "Eggs", "Vanilla Extract")
- Set quantities for items you have multiples of
- Click **Edit** on any item or container to move it into a parent container using the "Move to…" dropdown
- **Scan from photo**: click SCAN on a container, take a photo of what is inside, and Hermes will analyze and add items automatically

### 2. Add Your Recipes

Build your recipe library.

- Click **ADD RECIPE** or use **FROM PHOTO** to scan a cookbook page
- Fill in name, category, prep/cook times, ingredients, and instructions
- Recipes are automatically matched against your inventory on save
- Add **optional** ingredients that are not counted toward inventory matching

### 3. Ask "What Can I Make?"

Switch to the **Recipes** tab and click **WHAT CAN I MAKE**.

Deipneus compares each recipe's required ingredients against your current inventory and splits results into:
- **Ready to Make** — all required ingredients are in stock
- **Missing Ingredients** — partial match showing exactly what you need

The filter bar above the recipe grid lets you also filter by category (cakes, cookies, pastry, etc.) or other tags.

### 4. Convert Recipes to Fit Your Diet

This is where the Deipneus baking science shines. Ask Hermes to convert any recipe to:
- Gluten-free
- Dairy-free
- Egg-free
- Vegan
- Any combination (e.g. gluten-free vegan)

Deipneus gives you exact ratios, not guesses. For every substitution it explains **why**:
- How gluten-free flour blends absorb moisture differently
- Why vegan butter melting points matter for laminated pastry
- How to multiply the amount of flour when removing eggs
- When to increase xanthan gum for structure

The conversion rules come from scanned baking books (The Elements of Baking) and are stored in `references/conversion-rules/`. Hermes pulls these rules from the Deipneus skills at query time.

### 5. Sync Books and Extract Rules

Use the **Books** tab to process recipe collections:

- **NEW BOOK** — Add a new book title
- **ADD SECTION** — Create a section (e.g. "Cookies", "Cakes", "Pastry")
- Upload photos of cookbook pages
- Click **ANALYZE** to have Hermes extract and organize the text
- Once a section is synthesized, knowledge extraction runs automatically — it extracts ingredient data, recipes, and quantitative conversion rules into `references/knowledge/`

The extracted conversion rules improve Hermes' substitution accuracy. After extracting from a new book section, ask Deipneus about conversions and it will use the new data.

---

## User Flow: Ask Deipneus (Chat)

With the Deipneus personality active (`/personality deipneus`), you can ask:

- **"I have eggs, flour, butter, and sugar — what can I make?"** — Hermes checks your inventory and suggests recipes
- **"Make this gluten-free"** — Gives you the precise substitution with quantities and technique adjustments
- **"I need a dairy-free version of this chocolate cake"** — Walks through each dairy ingredient and its free-from equivalent
- **"What does xanthan gum do in gluten-free cookies?"** — Explains the science behind ingredient roles
- **"Convert this to vegan"** — Combines dairy-free and egg-free rules with exact measurements
- **"Scan this recipe"** — Points Hermes to a photo for extraction

The Deipneus skills provide Hermes with structured baking knowledge so answers are quantitative, not hand-wavy. Every substitution comes with a reason.

---

## Maintenance

### Backup

A systemd backup timer runs daily at midnight (plus up to 1 hour random delay). It:
1. Checkpoints the SQLite WAL journal files
2. Hash-compares the live database against the previous backup
3. Only writes a new backup if the database has changed
4. Keeps a single rotating file at `~/Deipneus/references/backups/deipneus.db.bak`

Check status: `systemctl list-timers --all | grep deipneus`
Run manually: `sudo systemctl start deipneus-backup.service`
View logs: `journalctl -u deipneus-backup -f`

### Service Control

```
make start        # Start the server
make stop         # Stop the server
make restart      # Restart the server
make status       # Show service status
make logs         # Follow live logs
make run          # Run in foreground (dev)
make clean        # Remove compiled Python cache
```

### Reinstall

```
make install      # Full install (personality + skills + systemd + backup)
make install-skills  # Re-link skills into Hermes
make uninstall    # Remove everything (services, skills, personality, project dir)
```

---

## Key File Locations

| Path | Purpose |
|------|---------|
| `~/Deipneus/deipneus.db` | Main SQLite database (items + recipes) |
| `~/Deipneus/references/knowledge/` | Extracted baking knowledge and persona data |
| `~/Deipneus/references/conversion-rules/` | Default and extracted conversion rules |
| `~/Deipneus/references/backups/` | Daily database backups |
| `~/Deipneus/scripts/` | All server scripts and installers |
| `~/Deipneus/skills/Deipneus-*/` | Skill definitions (symlinked into Hermes) |
| `~/.hermes/skills/Deipneus-*/` | Hermes symlinks pointing to project skill dirs |

