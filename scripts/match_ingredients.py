"""
Deipneus ingredient auto-matching engine.

Automatically links recipe ingredients to inventory items using:
- Noise stripping (quantities, prep states, parentheticals)
- Tool/item classification (excludes non-food items)
- Exclusion rules (e.g. baking powder ≠ baking soda)
- Synonym-aware fuzzy matching (vanilla paste ↔ vanilla extract)
- Key food word validation

Usage:
    from match_ingredients import auto_match_all, auto_match_new_ingredients
    auto_match_all(conn)                    # Full re-match
    auto_match_new_ingredients(conn)        # Match only unlinked ingredients
    auto_match_for_item(conn, item_id)      # Re-match after item added/edited

Or from CLI:
    python3 match_ingredients.py             # Full re-match
    python3 match_ingredients.py --new-only  # Match only unlinked
"""

import re
import sqlite3

# ── Ingredient name cleaning for DB storage ────────────────────────────────
def clean_ingredient_name(name):
    """Clean ingredient name for DB storage — replace prep-state commas with em dashes
    so they don't look like separate items in the UI."""
    # Replace comma then space then a prep-state word at the end with em dash
    result = re.sub(
        r',\s+(softened|melted|cooled|chopped|cubed|chilled|sifted|divided|lukewarm|warmed|diced|sliced|whisked|mashed)\b',
        r' — \1',
        name
    )
    # Handle "for greasing/flouring/dusting/to serve/to decorate" etc.
    result = re.sub(r',\s+(for\s+\w.*)$', r' — \1', result)
    # Also handle "plus extra..." variants
    result = re.sub(r',\s+(plus extra.*)$', r' — \1', result)
    return result

# ── Noise stripping ────────────────────────────────────────────────────────
def normalize(name):
    """Strip quantities, prep states, parentheticals from ingredient name."""
    s = name.lower() if name else ""
    s = re.sub(r'^\(?[\d⅛⅓⅔¼½¾⅜⅝⅞]+\s*[-–]?\s*[\d⅛⅓⅔¼½¾⅜⅝⅞]*\s*(cups?|tablespoons?|tbsp|teaspoons?|tsp|oz|lb|g|kg|ml|l|sticks?|pinches?|dashes?|cans?|bunches?|slices?|pieces?|whole|handfuls?|medium|large)\)?\s*,?\s*', '', s)
    s = re.sub(r'\([^)]*\)', '', s)
    s = re.sub(r',?\s*(chopped|diced|sliced|softened|melted|cooled|cubed|chilled|room temp(?:erature)?|lukewarm|warmed|sifted|roughly chopped|for greasing|for flouring|for dusting|to serve|to decorate|divided|plus extra.*)$', '', s)
    s = s.strip().strip(',').strip()
    s = re.sub(r'^#+\s*', '', s)
    s = re.sub(r'\*+', '', s)
    return s.strip()

def tokenize(text):
    """Split text into meaningful tokens, excluding stop words."""
    text = re.sub(r'[-–—/()]', ' ', text)
    text = re.sub(r'[\d.,]', '', text)
    stop = {'of', 'the', 'a', 'an', 'us', 'with', 'for', 'in', 'see', 'pages', 'page', 'or'}
    return [w for w in text.lower().split() if w not in stop and len(w) > 2]

# ── ITEM CLASSIFICATION ────────────────────────────────────────────────────
TOOL_ONLY_WORDS = {

    # Kitchen tools — general words that signal non-food equipment
    'spatula', 'whisk', 'ladle', 'tongs', 'zester', 'grater', 'peeler',
    'scraper', 'sifter', 'strainer', 'colander', 'sieve', 'masher',
    'turner', 'tweezers',
    'cutter', 'scissors', 'shears',
    'thermometer', 'timer', 'scale', 'ruler',
    'bowl', 'funnel', 'opener',
    'mixer', 'processor', 'blender', 'appliance',
    'pan', 'skillet', 'wok', 'griddle', 'grill',
    'rolling', 'pin',  # 'rolling pin' → tokenize splits to 'rolling' + 'pin'
    'mat', 'parchment', 'foil', 'wrap',
    'sponge', 'towel', 'cloth', 'mitt',
}

PHYSICAL_WORDS = {
    'black', 'red', 'orange', 'yellow', 'silver', 'plastic', 'metal',
    'stainless', 'steel', 'handled', 'long', 'short', 'large', 'small',
    'medium', 'heavy', 'light', 'curved', 'straight', 'round', 'center',
}

FOOD_WORDS = {
    'butter', 'flour', 'milk', 'cream', 'sugar', 'chocolate', 'cocoa',
    'egg', 'eggs', 'salt', 'vanilla', 'oil', 'water', 'yeast',
    'vinegar', 'lemon', 'lime', 'honey', 'baking', 'soda',
    'cornflour', 'cornstarch', 'xanthan', 'psyllium', 'almond',
    'coconut', 'rice', 'oat', 'millet', 'tapioca', 'sorghum', 'potato',
    'condensed', 'evaporated', 'yogurt', 'cheese', 'biscuit',
    'aquafaba', 'cinnamon', 'ginger', 'nutmeg', 'caramel',
    'coffee', 'espresso', 'cappuccino', 'mascarpone',
    'peanut', 'walnut', 'hazelnut', 'pistachio',
    'blueberry', 'raspberry', 'strawberry', 'apple', 'banana',
    'cherry', 'chicken', 'soup', 'tuna', 'beans', 'bean',
    'bread', 'muffin', 'cake', 'mix', 'sauce', 'simmer',
    'broth', 'bouillon', 'pepper', 'onion', 'garlic', 'herb',
    'jalapeño', 'jalapeno', 'chipotle', 'ranch', 'italian',
    'seasoning', 'rub', 'spread', 'pesto', 'ketchup',
    'jelly', 'jam', 'pie', 'potatoes', 'tomato', 'peach',
}

# ── EXCLUSION RULES ────────────────────────────────────────────────────────
EXCLUSIONS = [
    ({'baking', 'powder'}, {'baking', 'soda'}),
    ({'powder'}, {'soda', 'bicarbonate'}),
    ({'soda', 'bicarbonate'}, {'powder'}),
    ({'salted'}, {'unsalted'}),
    ({'unsalted'}, {'salted'}),
]

# ── SYNONYM GROUPS ─────────────────────────────────────────────────────────
SYNONYM_GROUPS = [
    {'vanilla', 'paste', 'extract', 'essence'},
    {'sugar', 'caster', 'superfine', 'granulated', 'brown', 'white'},
    {'powdered', 'icing', 'confectioners'},
    {'chocolate', 'cocoa', 'chips', 'chip'},
    {'biscuit', 'graham', 'cracker', 'digestive'},
    {'yogurt', 'yoghurt'},
    {'gluten', 'free'},
    {'dairy', 'free'},
    {'salt'},
]

# ── Helper functions ───────────────────────────────────────────────────────
def _is_non_food(item_name):
    tokens = tokenize(normalize(item_name))
    tokens_set = set(tokens)
    if not tokens_set:
        return False
    tool_words = tokens_set & TOOL_ONLY_WORDS
    food_words = tokens_set & FOOD_WORDS
    if tool_words and not food_words:
        return True
    if not food_words and not tool_words:
        phys = tokens_set & PHYSICAL_WORDS
        if phys and len(phys) == len(tokens_set):
            return True
    return False

def _find_family(word):
    for g in SYNONYM_GROUPS:
        if word in g:
            return g
    return {word}

def _tokens_cover(recipe_tokens, item_tokens):
    if not item_tokens:
        return 0.0
    covered = sum(1 for it in item_tokens if _find_family(it) & set(recipe_tokens))
    return covered / len(item_tokens)

def _has_exclusion(r_set, i_set):
    for set_a, set_b in EXCLUSIONS:
        if (set_a & r_set) and (set_b & i_set):
            return True
    return False

def _has_key_match(r_tokens, i_tokens):
    r_keys = set(r_tokens) & FOOD_WORDS
    i_keys = set(i_tokens) & FOOD_WORDS
    if not r_keys and not i_keys:
        return True
    if not i_keys:
        return False
    if not r_keys:
        return True
    for rk in r_keys:
        family = _find_family(rk)
        if family & set(i_tokens):
            continue
        return False
    return True

def _score_match(recipe_name, item_name):
    r_tokens = tokenize(normalize(recipe_name))
    i_tokens = tokenize(normalize(item_name))

    if _is_non_food(item_name):
        return 0

    r_set = set(r_tokens)
    i_set = set(i_tokens)

    if _has_exclusion(r_set, i_set):
        return 0

    if not _has_key_match(r_tokens, i_tokens):
        return 0

    precision = _tokens_cover(r_tokens, i_tokens)
    recall = _tokens_cover(i_tokens, r_tokens)

    if precision == 0 or recall == 0:
        return 0

    f1 = 2 * precision * recall / (precision + recall)
    return round(f1, 3)

# ── Matching against a pool of items ──────────────────────────────────────
def _build_item_cache(conn):
    """Cache of (id, name) for all food items."""
    rows = conn.execute("SELECT id, name FROM items WHERE name IS NOT NULL").fetchall()
    return [(r[0], r[1]) for r in rows]

def _find_best_match(recipe_ingredient_name, item_cache):
    """Find the best matching item for an ingredient name.
    Returns (item_id, item_name, score) or (None, None, 0)."""
    best_score = 0
    best_item_id = None
    best_item_name = None
    
    for iid, iname in item_cache:
        s = _score_match(recipe_ingredient_name, iname)
        if s > best_score:
            best_score = s
            best_item_id = iid
            best_item_name = iname

    if best_score >= 0.4:
        return (best_item_id, best_item_name, best_score)
    return (None, None, 0)

# ── Public API ─────────────────────────────────────────────────────────────

def auto_match_all(conn):
    """Full re-match: reset all linkages and re-match everything.
    Returns (matched_count, total_count)."""
    item_cache = _build_item_cache(conn)
    ingredients = conn.execute("SELECT id, name FROM recipe_ingredients").fetchall()
    
    conn.execute("UPDATE recipe_ingredients SET item_id = NULL")
    
    matched = 0
    for ing_id, ing_name in ingredients:
        item_id, _, score = _find_best_match(ing_name, item_cache)
        if item_id is not None:
            conn.execute("UPDATE recipe_ingredients SET item_id = ? WHERE id = ?", (item_id, ing_id))
            matched += 1
    
    conn.commit()
    return matched, len(ingredients)


def auto_match_new_ingredients(conn):
    """Match only ingredients that aren't linked yet.
    Returns number of newly matched ingredients."""
    item_cache = _build_item_cache(conn)
    ingredients = conn.execute("SELECT id, name FROM recipe_ingredients WHERE item_id IS NULL").fetchall()
    
    matched = 0
    for ing_id, ing_name in ingredients:
        item_id, _, score = _find_best_match(ing_name, item_cache)
        if item_id is not None:
            conn.execute("UPDATE recipe_ingredients SET item_id = ? WHERE id = ?", (item_id, ing_id))
            matched += 1
    
    conn.commit()
    return matched


def auto_match_for_item(conn, item_id):
    """After adding/editing an inventory item, re-match all recipe ingredients
    that might benefit from this item.
    Returns number of recipes affected."""
    item_row = conn.execute("SELECT id, name FROM items WHERE id = ?", (item_id,)).fetchone()
    if not item_row:
        return 0
    
    # Find all unmatched ingredients and check if this new item is a better match
    ingredients = conn.execute("SELECT id, name, item_id FROM recipe_ingredients").fetchall()
    
    updated = 0
    for ing_id, ing_name, existing_item_id in ingredients:
        # Check if this new item is a good match
        new_score = _score_match(ing_name, item_row[1])
        
        if new_score >= 0.4:
            # Check if it's better than current match
            if existing_item_id:
                current_item = conn.execute("SELECT name FROM items WHERE id = ?", (existing_item_id,)).fetchone()
                current_score = _score_match(ing_name, current_item[0]) if current_item else 0
                
                if new_score > current_score:
                    conn.execute("UPDATE recipe_ingredients SET item_id = ? WHERE id = ?", 
                               (item_row[0], ing_id))
                    updated += 1
            else:
                conn.execute("UPDATE recipe_ingredients SET item_id = ? WHERE id = ?", 
                           (item_row[0], ing_id))
                updated += 1
    
    conn.commit()
    return updated


def auto_match_for_recipe(conn, recipe_id):
    """After adding/editing a recipe, auto-match its ingredients.
    Returns number of ingredients matched."""
    item_cache = _build_item_cache(conn)
    ingredients = conn.execute(
        "SELECT id, name FROM recipe_ingredients WHERE recipe_id = ?",
        (recipe_id,)
    ).fetchall()
    
    matched = 0
    for ing_id, ing_name in ingredients:
        item_id, _, score = _find_best_match(ing_name, item_cache)
        if item_id is not None:
            conn.execute("UPDATE recipe_ingredients SET item_id = ? WHERE id = ?", (item_id, ing_id))
            matched += 1
    
    conn.commit()
    return matched


if __name__ == "__main__":
    import sys
    db_path = str(Path(__file__).parent.parent / "deipneus.db")
    
    conn = sqlite3.connect(db_path)
    
    if "--new-only" in sys.argv:
        n = auto_match_new_ingredients(conn)
        print(f"Matched {n} new ingredients")
    else:
        matched, total = auto_match_all(conn)
        print(f"Total: {total} | Auto-matched: {matched} | Unmatched: {total - matched}")
        print(f"Saved {matched} matches to DB")
    
    conn.close()
