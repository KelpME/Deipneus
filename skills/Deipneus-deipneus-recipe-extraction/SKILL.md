---
name: Deipneus-deipneus-recipe-extraction
description: Pipeline for extracting recipe ingredients and methods from scanned book sections into the Deipneus database. Handles diet tables, markdown lists, multi-section recipes, and methodology-based validation. Adaptable to any baking cookbook.
category: edge-computing
---

# Deipneus Recipe Extraction Pipeline

Extracts recipe data from scanned book pages (stored as markdown in `book_sections.content`) into the Deipneus database. The exact table formats, column headers, and section structures vary by book — this pipeline adapts to the scanned book detected in the database.

Database: `~/Deipneus/deipneus.db`
Book content: `book_sections` table (markdown text from OCR/scanning)

## Extraction Pipeline (5 Phases)

### Phase 1: Detect Book Format

Analyze the scanned book_sections to determine:
- Which sections contain recipes vs. methodology text
- What table format is used (diet variant columns, simple lists, etc.)
- How many diet variants the book defines (commonly 6: Regular, GF, DF, EF, Vegan, GF Vegan)
- Whether methods differ between diet groups (egg-containing vs. eggless methods)

**Key indicators:** Look for columns/headers indicating diet variants, footnotes, method sections, sub-recipe headings.

### Phase 2: Format-Specific Extraction

Different books use different formats. Handle all patterns:

#### A) Multi-column Diet Tables
```
| Ingredient | Regular | Gluten-free | Dairy-free | ... |
```
- Column 0 = ingredient name (may have footnote refs, bold)
- Remaining columns = diet variants
- Extract the correct column by matching recipe's `diet_tags`
- Cells may contain `<br>` between metric and volume — use the first (metric) value
- Skip separator rows, method rows, non-ingredient rows

#### B) Two-Column Layout Tables
```
| 200g unsalted butter | 200g plain flour |
```
Parse both columns as ingredients.

#### C) Named Sub-Sections (Markdown Lists)
```
## Caramel layer
* 100g caster sugar
* 40g cream

## Cake layer  
* 1 banana, mashed
```
Algorithm:
1. Find recipe heading position in content
2. Get block until next section marker or `## Page` boundary
3. Split by `## Subsection` headings
4. For each sub-section, skip: Method, Storage, Notes, Tips, Assembly, Baking, Shaping
5. Parse `* ` or `- ` markdown list items

### Phase 3: Validation (against book methodology)

Each recipe belongs to a bake type with specific conversion rules. Map recipe categories to rule sets:

| Categories | Bake Type Rule |
|---|---|
| cake, buttery cake, loaf, pound cake | `buttery_cake` |
| swiss roll, sponge cake, jelly roll | `swiss_roll_sponge` |
| brownie | `brownies_cocoa` |
| chocolate chip cookie | `cookies_spread` |
| sugar cookie, cut-out cookie, shortbread | `cookies_hold_shape` |
| muffin top cookie, cakey cookie, biscotti | `cookies_cakey` |
| tart, galette, shortcrust | `shortcrust_pastry` |
| pie, flaky pastry | `flaky_pastry` |
| british scone | `british_scones` |
| american biscuit, buttermilk biscuit | `american_biscuits` |
| crepe, french crepe | `thin_pancakes` |
| fluffy pancake, american pancake, waffle | `fluffy_pancakes` |
| cheesecake | `cheesecake` |
| bread, brioche, yeasted dough | `bread_yeasted_regular` |

**Key validation checks per diet type:**

#### Egg-Free replacements (per egg removed):
The exact amounts vary by bake type. Common pattern:
- **Bakey items (cakes, cookies, pancakes):** +10–20g flour + 20–40g milk + ¼ tsp baking powder + ½ tsp acid
- **Brownies:** +20g flour (or cornstarch), +40g water/milk — no extra leavening (chocolate is acidic)
- **Swiss rolls:** +10g flour + ½ tsp xanthan/120g flour, +⅛ tsp BP + ¼ tsp acid, +40g milk + 15g condensed milk
- **Cookies (shape-holding):** +25g starch, +40g milk/water
- **Cookies (spread):** +40g yogurt or milk
- **Crêpes/thin pancakes:** +10g flour, +30g milk — no leavening
- **Pastry:** eggs are moisture only → 50g milk per egg
- **Cheesecake:** +5g cornflour per 225g cream cheese, +20°C bake temp

#### Gluten-Free adjustments:
- Flour × 0.9 (reduce by 10% — GF flours absorb more moisture)
- +xanthan gum (¼–½ tsp per 120g flour, varies by bake type)
- Cookies that spread: reduce butter by 30% (lower fat tolerance)

#### Vegan = egg-free + dairy swaps:
- Butter → vegan butter block OR 80% oil + 15% DF milk
- Milk → dairy-free milk (1:1)
- Yogurt → vegan yogurt (1:1)
- GF Vegan: may need almond flour for browning/texture

### Phase 4: Method Separation

**CRITICAL:** Each recipe variant gets ONLY its assigned method steps.

**Common patterns across books:**
1. **Separate methods** — Method 1 for egg-containing variants, Method 2 for eggless
   - Regular, GF, DF → Method 1 (whisking eggs into batter)
   - EF, Vegan, GF Vegan → Method 2 (wet+dry mixing, no eggs)
2. **Single universal method** — same steps for all variants (often uses conditional language)
3. **Alternative methods** — by hand / stand mixer / food processor (user choice, same result)

**Assignment rule:** Map method to diet tag. Never concatenate multiple methods into one recipe.

### Phase 5: Post-Extraction Audit

```sql
-- Find recipes with 0 ingredients
SELECT r.id, r.name FROM recipes r LEFT JOIN recipe_ingredients ri ON r.id = ri.recipe_id WHERE ri.recipe_id IS NULL;

-- Find table fragment artifacts in ingredient names
SELECT id, name FROM recipe_ingredients WHERE name LIKE '%|%' OR name LIKE '%---%';

-- Find conditional language in instructions
SELECT id, name FROM recipes WHERE instructions LIKE '%(if using)%' OR instructions LIKE '%depending on which%';

-- Find egg mentions in egg-free/vegan recipes
SELECT r.id, r.name FROM recipes r WHERE (r.diet_tags LIKE '%egg-free%' OR r.diet_tags LIKE '%vegan%') AND r.instructions LIKE '%egg%';
```

## Common Pitfalls

1. **Multi-section recipes** — A single recipe may span multiple `## Subsection` blocks. Combine ingredients from all relevant sub-sections.
2. **Different table formats** — Case studies may use multi-column tables, standalone recipes use simple lists. Parser must handle both.
3. **Cross-reference sections** — A "Gluten Free Recipes" section may reference recipes that live in other sections.
4. **Method rows in tables** — Tables include "Preparation method" rows — skip these.
5. **Non-quantity ingredients** — "salt and pepper, to taste" or "icing sugar, for dusting" have no metric.
6. **Section naming variations** — "Cast Study" vs "Case Study", hyphen vs space, plural vs singular. Normalize for matching.
7. **Footnotes contain book-specific substitutions** — Read them before extracting. DO NOT copy raw table ingredient names to all variants.

## Recipe Markdown Format (DB instructions field)

```markdown
## Ingredients

| Ingredient | Amount |
|---|---|
| plain flour | 160g / 1⅓ cups |

## Method

1. Adjust the oven rack and pre-heat oven to 180°C/350°F.
2. In a large bowl, sift together dry ingredients.

## Notes

Footnotes and tips.
```

## Quantitative Rules (conversion_rules.json)

Per-bake-type modification rules are stored in `~/Deipneus/conversion_rules.json` and loaded at runtime. These provide the validation logic for Phase 3. Override book-specific rules exist in `conversion_rules_overrides.json`.
