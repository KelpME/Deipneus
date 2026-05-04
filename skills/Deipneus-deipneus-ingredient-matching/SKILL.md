---
name: Deipneus-deipneus-ingredient-matching
description: Automatically matches recipe ingredients to inventory items using noise-stripping, tool-exclusion, synonym-aware fuzzy scoring. Hooks into server for automatic matching on new items and recipes.
---

# Deipneus Ingredient Auto-Matching

Automatically links recipe ingredient names to inventory items without manual alias upkeep.

## How It Works

1. **Noise stripping** — removes quantities `(1½ cups)`, prep states `softened, chopped`, parentheticals from ingredient names
2. **Tool exclusion** — items with tool words (ratchet, pliers, pry) and no food words are excluded from matching
3. **Exclusion rules** — baking powder ≠ baking soda, unsalted ≠ salted butter, etc.
4. **Synonym groups** — vanilla paste ↔ vanilla extract is a match; caster sugar ↔ granulated sugar is a match
5. **Key food word validation** — if recipe says "chocolate", the item must contain a chocolate-family word

## Files

- `scripts/match_ingredients.py` — main auto-matching engine (fuzzy algorithm, called directly by server)
- `llm_ingredient_matcher.py` — LLM fallback via Hermes subprocess (called when algorithm can't resolve a match; stdin/stdout JSON protocol, runs in Hermes venv)

## API

```python
from match_ingredients import (
    auto_match_all,            # Full re-match (resets all linkages)
    auto_match_new_ingredients, # Match only unlinked ingredients
    auto_match_for_item,       # After adding/editing an inventory item
    auto_match_for_recipe,     # After adding a recipe
)
```

Each takes a `sqlite3.Connection` object and returns the number of ingredients matched.

## CLI

```bash
cd ~/Deipneus && python3 scripts/match_ingredients.py          # Full re-match
cd ~/Deipneus && python3 scripts/match_ingredients.py --new-only  # Match only unlinked
```

## Server Integration

Auto-matching is baked into `~/Deipneus/server.py`:

- **On startup**: runs `auto_match_new_ingredients(db_path)` to catch any unlinked ingredients
- **POST /api/items**: after creating or renaming an item, runs `auto_match_for_item(conn, item_id)` — all recipe ingredients that could benefit from the new/renamed item are auto-linked
- **POST /api/recipes**: after creating a recipe, auto-matches its ingredients via `auto_match_for_recipe(conn, recipe_id)`

No manual configuration needed. Every new item or recipe gets matched in the flow.

## Score Threshold

- **0.4+** tested across 1269 ingredients
- **0.0 = blocked** — exclusion rules, tool items, key word mismatches

## Adding Exclusions/Synonyms

Edit `EXCLUSIONS` and `SYNONYM_GROUPS` in `scripts/match_ingredients.py`:

```python
EXCLUSIONS = [
    ({'word_a'}, {'word_b'}),  # items with word_a can't match recipes with word_b
]

SYNONYM_GROUPS = [
    {'word1', 'word2'},  # these words are interchangeable
]
```

## Ingredient Name Cleaning

Ingredient names stored in the database should **never** have prep-state commas that look like separate items. All commas separating an ingredient from its prep state are replaced with em dashes at INSERT time.

### When it happens

- **At storage**: `clean_ingredient_name()` in `scripts/match_ingredients.py` wraps every `INSERT INTO recipe_ingredients` in server.py (both create and update recipe endpoints)
- **In the API**: The `/api/recipes/match` (What Can I Make) endpoint also cleans names before sending to the frontend, as a safety net for pre-existing dirty data
- **In the frontend**: `app.js` replaces commas with em dashes when rendering ingredient lists, as a final display-layer safety net

### What gets cleaned

```
"unsalted butter, softened" → "unsalted butter — softened"
"dark chocolate, chopped" → "dark chocolate — chopped"
"olive oil, for greasing" → "olive oil — for greasing"
"milk, room temp" → "milk — room temp"
"plus extra for the topping" → "plus extra for the topping" (no comma)
```

Handles: softened, melted, cooled, chopped, cubed, chilled, sifted, divided, lukewarm, warmed, diced, sliced, whisked, mashed, roasted, toasted, room temp, room temperature, for greasing/flouring/dusting/to serve, plus extra, freshly squeezed, or neutral alternatives.

### DB migration for existing data

If you need to clean existing dirty data:
```python
import sqlite3
from match_ingredients import clean_ingredient_name
conn = sqlite3.connect('deipneus.db')
for rid, name in conn.execute('SELECT id, name FROM recipe_ingredients').fetchall():
    cleaned = clean_ingredient_name(name)
    if cleaned != name:
        conn.execute('UPDATE recipe_ingredients SET name = ? WHERE id = ?', (cleaned, rid))
conn.commit()
```

## Pitfalls

- Don't set threshold below 0.4 — will match tools to food items
- **Don't add generic words to SYNONYM_GROUPS** — 'bar' was added to the chocolate group (for "chocolate bar") and caused "orange plastic pry bar" matching chocolate. If a word appears in both food and tool contexts (like "bar", "orange", "cream"), keep it out of synonym groups and rely on key word validation instead
- Tool words in `TOOL_ONLY_WORDS` prevent an item from matching ANY food ingredient
- `FOOD_WORDS` determines which items are valid food targets — add missing food words here
- Server.py imports match_ingredients at startup — if the module has syntax errors, server won't start
- After editing scripts/match_ingredients.py, restart the server
- Exclusion rules work both directions — `({'a'}, {'b'})` blocks a→b but NOT b→a; add reverse if needed

## Known Issues (Not Yet Fixed)

- Ingredient names in DB store full book descriptions with quantities `(1½ cups)` and prep states `, softened`. These leak into the "What Can I Make" missing items list, making it look messy. The frontend em-dash rendering fix only applies to the recipe detail view, not the WCM view. The proper fix is in `server.py`'s match endpoint — it should normalize ingredient names before sending to the "missing" list.

### Debugging bad matches

To check for problematic matches in the database:
```python
import sqlite3
conn = sqlite3.connect('/home/mee/Deipneus/deipneus.db')
# Find any recipe ingredients matched to unexpected items
conn.execute("""
    SELECT ri.name, i.name FROM recipe_ingredients ri 
    JOIN items i ON ri.item_id = i.id 
    WHERE LOWER(ri.name) LIKE '%chocolate%' AND LOWER(i.name) LIKE '%pry%'
""").fetchall()  # Should be empty
conn.close()
```

Run `python3 match_ingredients.py` periodically to re-match after inventory changes, or restart the server to trigger startup auto-match.
