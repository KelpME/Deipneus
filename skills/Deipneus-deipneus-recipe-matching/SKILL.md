---
name: Deipneus-deipneus-recipe-matching
description: Recipe-to-inventory matching system for Deipneus — exact matching with quantity awareness, ingredient linking, and alias support.
category: edge-computing
---

# Deipneus Recipe Matching

Server at `~/Deipneus/server.py` on port 8686. Matches recipe ingredients to user's inventory with 5-tier resolution, quantity awareness, and automatic alias caching.

## Database Schema

- `items(id, name, description, parent_id, tags, quantity, icon_data, serial_number, item_type, scanned_name, created_at, updated_at)`
- `recipes(id, name, category, prep_time, cook_time, cook_temp, servings, instructions, notes, created_at, updated_at, book_id, section_id, diet_tags)`
- `recipe_ingredients(id, recipe_id, name, quantity, unit, optional, item_id FK→items)`
- `ingredient_aliases(id, alias COLLATE NOCASE, item_id FK→items)`
- `book_sections(id, book_id, name, position, content, status)` — full scanned text
- `book_photos(id, section_id, image_data, position)` — photos linked to sections

## Book Scanning Workflow (book-specific — see deipneus-recipe-extraction for details)

When a cookbook is scanned, the system parses its recipe tables and method text into the database. Each scanned book has its own format (Diet tables, markdown lists, sub-recipes embedded in larger sections, etc.). The extraction process:

1. Detects table format in book_sections content
2. Extracts ingredients per diet variant
3. Assigns correct method per variant (egg-containing vs eggless methods)
4. Validates extracted amounts against the book's conversion notes
5. Formats as `## Ingredients` + `## Method` + `## Notes` markdown in `recipes.instructions`

**See `skills/deipneus-recipe-extraction/SKILL.md` for the full extraction pipeline.**

**Key pitfalls for any book scan:**
- Photos are per-section, not per-recipe — all diet variants share the same section/photos
- Sub-recipes may be embedded within larger sections (look for sub-headings with their own tables/methods)
- Case study sections contain science/theory AND recipes at the end — match by extracting base name from section header
- Never dump all methods into every variant — each recipe ID gets exactly ONE method
- `/` in a diet column means NOT APPLICABLE for that variant — skip entirely
- Some recipes have no matching section — standalone recipes have `section_id = null`

## Matching Logic (5 tiers)

No fuzzy string matching against arbitrary text. Ingredient names match via:

1. **Direct link**: `recipe_ingredients.item_id` is set → use that item
2. **Direct name**: ingredient name matches inventory item name (case-insensitive)
3. **Alias**: ingredient name matches an entry in `ingredient_aliases`
4. **Expanded candidates**: parenthetical options and "or" alternatives
5. **Hermes LLM**: batch-resolve unmatched ingredients → auto-saves as aliases

## Expanded Candidate Matching (Tier 4)

Implemented in `_expand_ingredient_candidates(name)`:

- **Parenthetical**: `"dairy-free milk (soy/almond/rice)"` → `"soy milk"`, `"almond milk"`, etc.
- **"or" alternatives**: `"caster or granulated sugar"` → tries `"caster"`, `"granulated sugar"`

Each candidate checked against inventory names and aliases. Reported as `matched_via: "expanded"`.

## Quantity Awareness

- `items.quantity` is INTEGER (count of owned items)
- `recipe_ingredients.quantity` is TEXT (parsed to float — supports fractions, ranges)
- Statuses: `enough` / `partial` / `missing` / `unclear`

## Two Percent Metrics

- `percent_complete` — ingredients matched by name/alias/link
- `percent_stocked` — ingredients where inventory qty >= recipe qty
- `can_make` requires `percent_stocked == 100`

## API Endpoints

### GET /api/recipes/what-can-i-make
All recipes ranked by `(percent_stocked, percent_complete)` descending.

### GET /api/recipes/{recipe_id}/match
Per-recipe detail with each ingredient's match status, `matched_via`, need/have quantities.

### PUT /api/recipes/{recipe_id}/ingredients/{ingredient_id}/link
Links a recipe ingredient to an inventory item. Body: `{"item_id": 123}`.

### PUT /api/recipes/{recipe_id}/ingredients/{ingredient_id}/unlink
Removes the item_id link.

## Key Functions (server.py)

- `_parse_qty(qty_str)` — parse "2", "1/2", "350" to float
- `_expand_ingredient_candidates(name)` — parenthetical/"or" expansion
- `_match_ingredient(conn, ing, inv_by_name, alias_map)` — 5-tier matching
- `_quantity_status(need, have)` — enough/partial/missing/unclear
- `_build_match_context(conn)` — builds inv_by_name and alias_map lookup dicts
- `_resolve_with_hermes(conn, unmatched, inventory_names)` — batch LLM resolution

## Route Order Pitfall

FastAPI matches `{recipe_id}` before literal paths. Always register literal routes first:
```
/api/recipes/what-can-i-make      ← first
/api/recipes/{recipe_id}/match    ← second
/api/recipes/{recipe_id}          ← last
```

## EXIF Orientation (Phone Photos)

Phone cameras store pixels in sensor-native orientation with EXIF rotation tags.
Apply `ImageOps.exif_transpose()` before creating thumbnails in all creation spots.

## Diet Tags Schema

The `diet_tags` column (TEXT, comma-separated) stores diet restrictions:
- Regular: `''` (empty)
- `gluten-free`, `dairy-free`, `egg-free`, `vegan`, `vegan,gluten-free`

Category column stores food type only (`Cake`, `Cookies`, `Bread`), NOT diet labels.

## Server Management

- Service: `sudo systemctl [start|stop|restart|status] deipneus`
- Logs: `journalctl -u deipneus -f`
- Makefile targets: `make start`, `make restart`, `make stop`, `make logs`
