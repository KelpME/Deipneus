---
name: Deipneus-deipneus-recipe-standards
description: Universal quality standards for recipe instructions in Deipneus — applicable to any baking cookbook scan. Enforces absolute recipe variants, eliminates conditional language, and validates ingredient/method consistency.
category: edge-computing
---

# Deipneus Recipe Standards

Universal quality standards for any baking cookbook scanned into Deipneus.
Cookbook-specific patterns (xanthan amounts, method families, fat ratios) are
learned during book scanning and stored in `references/cookbook-patterns.json`.

Database: `~/Deipneus/deipneus.db` (recipes table, `instructions` column stores markdown).
Server: `~/Deipneus/server.py` on port 8686.

## Core Rule: Every Recipe Variant Must Be Absolute

No recipe should require the user to think about "which version." Each diet variant
(Regular, GF, DF, EF, Vegan, GF Vegan) is a complete, standalone recipe with:
- Correct ingredients for THAT diet only
- Correct method for THAT diet only
- No conditional language whatsoever

## What "Absolute" Means — Forbidden Phrases

Never use these in any recipe's instructions or method:
- `(if using)` — remove it; if the ingredient is listed, it IS used
- `depending on which version you're making` — state what THIS recipe uses
- `the egg or milk` / `eggs or milk` — state the one this recipe has
- `eggs (if using)` — if no eggs in ingredients, don't mention eggs at all
- `or the bowl of a stand mixer, if using` — just say "a large bowl"
- Footnotes about ingredients not in this variant (egg notes in EF, dairy notes in Vegan)

## Method Separation Per Diet Variant

Most cookbooks use different methods for different diet variants. Do NOT dump all
methods together into a single recipe entry.

**Common pattern — two method types:**
- Egg-containing (Regular, GF, DF): Method 1 (e.g., whipping, reverse creaming, heating with eggs)
- Eggless (EF, Vegan, GFV): Method 2 (e.g., wet+dry, sugar syrup, milk instead of eggs)

**Some recipes use a single universal method** — these are fine IF the method is
written for the specific variant (not conditional).

See `references/cookbook-patterns.json` for the scanned book's specific method family
map (which recipe families use which methods for which diets).

## Ingredient Amounts Must Match the Source

Every cookbook has its own DIET tables or conversion notes with exact amounts per variant.
Extract the EXACT amounts from the scanned book. Common cross-cookbook pitfalls:

- **GF recipes often reduce butter/flour** — because GF flours have lower fat tolerance
- **EF/Vegan cakes often INCREASE flour and milk** — to replace egg structure and moisture
- **Brownies need more flour when eggless** — eggs provide structure; extra flour compensates
- **Cookie fat amounts and states change** — melted vs softened affects spread

Refer to `references/cookbook-patterns.json` for the scanned book's specific amounts and ratio changes per variant family.

## Footnote Cleanup Per Variant

Remove notes that don't apply to the current variant. Generic rules:

| Note type | Keep for | Remove from |
|---|---|---|
| Flour type notes (GF blend info) | GF/GFV variants | Regular, DF, EF, Vegan |
| Butter type notes (dairy or vegan) | Already-set variants | Ones that already specify |
| Egg quantity notes | Egg-containing only | EF, Vegan, GF Vegan |
| Milk type notes (dairy or DF) | Already-set variants | Ones that already specify |
| Extract concentration notes | All variants | None (universally useful) |
| "Omit if blend contains binders" | GF variants | Non-GF |

## Notes Column Format

Store as markdown notes section at end of instructions:
```
## Notes

- [N] Note text here
```

Remove empty Notes sections entirely.

## Regex for Finding Issues

```sql
-- Find EF/Vegan recipes with eggs in method
SELECT id, name FROM recipes 
WHERE (name LIKE '%Egg-free%' OR name LIKE '%Vegan%') 
AND instructions LIKE '%egg%';
```

```python
# Find conditional language
import re
for pattern in [r'\(if using\)', r'depending on which', r'the egg[s]? or milk', r'egg, milk or yogurt']:
    matches = re.findall(pattern, instructions, re.IGNORECASE)
```

## Recipe Table Markdown Format

```markdown
## Ingredients

| Ingredient | Amount |
|---|---|
| plain flour | 200g / 1⅔ cups |
| caster or granulated sugar | 125g / ½ cup + 2 tbsp |

## Method

1. Step one.
2. Step two.
```

Tables must use `|---|---|` separator. Amounts use `g / cup measurement` format.

## Verification Checklist

After updating recipes, verify:
1. No `(if using)` anywhere in instructions
2. No `depending on which` anywhere
3. EF/Vegan recipes: zero mention of "egg" in method or notes
4. DF/Vegan recipes: say "vegan butter" not "butter"
5. GF recipes: xanthan gum is listed AND in method (no "(if using)")
6. GF Vegan: almond flour is listed AND in method (no "(if using)") — if the book uses it
7. Ingredient amounts match the book's conversion table for that variant

## Xanthan Gum in Gluten-Free Recipes

**Xanthan gum is mandatory in every gluten-free recipe variant** — Regular and DF recipes omit it.
The scanned book's specific amounts per recipe type are in `references/cookbook-patterns.json`.

General principles that apply to any baking book:
- **Cookies/pastry (GF Vegan)**: higher amounts (¼–1½ tsp) for structure
- **Thin batters (crêpes)**: lower amounts (¼ tsp) — too much makes batter gummy
- **Breads/scones/biscuits**: medium amounts (½–1 tsp) or psyllium husk for yeast breads
- Never conditional — xanthan gum is listed in ingredients AND mentioned in method

## Psyllium Husk for Gluten-Free Bread

When the source book covers yeast bread, psyllium husk (not xanthan gum) is the binder
of choice for GF bread dough. See `references/cookbook-patterns.json` for the scanned
book's specific psyllium ratios.

## Homemade GF Flour Blend Formula

Most baking books provide a general GF flour blend formula. The scanned book's specific
blend is stored in `references/cookbook-patterns.json` under `"gf_blend"`.

Common pattern across books: starchy flour + lighter protein flour + heavier protein flour.
Go-to blend and specific weights/percentages are book-dependent.

## Category = Food Type, NOT Diet Restriction

**Wrong:** `category = 'Gluten-free'`, `category = 'Dairy-free'`
**Right:** `category = 'Cookies'`, `category = 'Cake'`, `category = 'Bread'`

Use existing food-type categories. Add new ones only if genuinely needed.

## Diet Tags Schema

The `diet_tags` column (TEXT, comma-separated) stores diet restrictions for filtering.

```
diet_tags values: 'gluten-free', 'dairy-free', 'egg-free', 'vegan', 'vegan,gluten-free'
```

**Tag assignment rules:**
- Regular recipes: `diet_tags = ''` (empty)
- GF variants: `diet_tags = 'gluten-free'`
- DF variants: `diet_tags = 'dairy-free'`
- EF variants: `diet_tags = 'egg-free'`
- Vegan variants: `diet_tags = 'vegan'`
- GF Vegan: `diet_tags = 'vegan,gluten-free'`
- Combined DF/Vegan: `diet_tags = 'dairy-free,vegan'`

## Standalone Recipes from Book Sections

When a cookbook has dedicated sections for specific diets (e.g., "Gluten Free Recipes",
"Dairy Free Recipes"), those recipes are ALREADY in the target diet — they are NOT
variant families. They get their diet tag assigned based on the section's diet focus.

## Exceptions and Book-Specific Gaps

Some books don't cover all 6 diet variants for every recipe family. For example,
a cheesecake case study might only show Regular, DF, EF, Vegan — skipping GF entirely.
The book's coverage gaps are recorded in `references/cookbook-patterns.json` under
`"variant_gaps"`. Do not invent variants the book doesn't cover.

## Server Management

Deipneus runs as a systemd service (`deipneus.service`):
```bash
sudo systemctl start deipneus
sudo systemctl stop deipneus
sudo systemctl restart deipneus
sudo systemctl status deipneus
journalctl -u deipneus -f          # live logs
journalctl -u deipneus -n 20       # last 20 lines
```

Service file at `/etc/systemd/system/deipneus.service` runs `/usr/bin/python3 /home/mee/Deipneus/server.py` on port 8686.

**Install script**: `~/Deipneus/install-deipneus-service.sh` (creates + enables + starts the service).

**Stale processes on restart**: After stopping the service, old processes may linger
on port 8686 before the socket releases. Use `sudo kill -9 <pid>` for any `server.py`
process, verify port is free with `sudo fuser 8686/tcp`, then start the service.

**Backup system**: `~/Deipneus/install-deipneus-backup-timer.sh` installs a daily
systemd timer that backs up `deipneus.db` to `backups/deipneus.db.bak`.

**Database location**: `/home/mee/Deipneus/deipneus.db`. Backups in `~/Deipneus/backups/`.

## Frontend

The recipe list shows a sticky tag filter bar with colored pill buttons. Each recipe
card shows tag badges for its active variant.

State: `recipeState.activeTags = []` — toggled via `toggleTag(tag)`, cleared via `clearTags()`.
