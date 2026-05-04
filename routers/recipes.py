from ._db import get_db
from . import _db
from typing import Optional
from fastapi import APIRouter, HTTPException, Request, Query
from .models import IngredientIn, RecipeCreate, RecipeUpdate, VisionExtractRequest, VariantCreateRequest

import os
import sys, os
_scripts_dir = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "scripts"))
if _scripts_dir not in sys.path:
    sys.path.insert(0, _scripts_dir)
from match_ingredients import clean_ingredient_name, auto_match_for_recipe

import copy
import json
import re
import subprocess
router = APIRouter()

import re as _re

"""Recipe CRUD, matching, and diet conversion rules."""

# ── Recipe API Routes ────────────────────────────────────────────────────────

def _recipe_row_to_dict(row):
    d = {
        "id": row["id"], "name": row["name"], "category": row["category"],
        "prep_time": row["prep_time"], "cook_time": row["cook_time"],
        "cook_temp": row["cook_temp"], "servings": row["servings"],
        "instructions": row["instructions"], "notes": row["notes"],
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }
    # Include section_id and diet_tags if present
    try:
        d["section_id"] = row["section_id"]
    except (IndexError, KeyError):
        d["section_id"] = None
    try:
        d["diet_tags"] = row["diet_tags"] or ""
    except (IndexError, KeyError):
        d["diet_tags"] = ""
    return d

def _ingredient_row_to_dict(row):
    return {
        "id": row["id"], "recipe_id": row["recipe_id"], "name": row["name"],
        "quantity": row["quantity"], "unit": row["unit"],
        "optional": bool(row["optional"]), "item_id": row["item_id"],
    }

def _get_recipe_full(conn, recipe_id):
    """Return recipe dict with ingredients, section content, and photos."""
    row = conn.execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    if not row:
        return None
    d = _recipe_row_to_dict(row)
    ing_rows = conn.execute(
        "SELECT * FROM recipe_ingredients WHERE recipe_id = ? ORDER BY id",
        (recipe_id,)
    ).fetchall()
    d["ingredients"] = [_ingredient_row_to_dict(r) for r in ing_rows]
    # Include linked book section content and photos
    section_id = d.get("section_id")
    if section_id:
        section = conn.execute(
            "SELECT id, name, content FROM book_sections WHERE id = ?", (section_id,)
        ).fetchone()
        if section:
            d["section_name"] = section["name"]
            d["section_content"] = section["content"]
            photo_rows = conn.execute(
                "SELECT id, position FROM book_photos WHERE section_id = ? ORDER BY position, id",
                (section_id,)
            ).fetchall()
            d["section_photos"] = [{"id": p["id"], "position": p["position"]} for p in photo_rows]
        else:
            d["section_name"] = None
            d["section_content"] = None
            d["section_photos"] = []
    else:
        d["section_name"] = None
        d["section_content"] = None
        d["section_photos"] = []
    return d


@router.get("/api/recipes")
def list_recipes(category: Optional[str] = None):
    """List all recipes, optionally filtered by category."""
    with get_db() as conn:
        if category:
            rows = conn.execute(
                "SELECT * FROM recipes WHERE category = ? ORDER BY name COLLATE NOCASE",
                (category,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM recipes ORDER BY name COLLATE NOCASE").fetchall()
        recipes = []
        for r in rows:
            d = _recipe_row_to_dict(r)
            # include ingredient count
            count = conn.execute(
                "SELECT COUNT(*) as c FROM recipe_ingredients WHERE recipe_id = ?",
                (r["id"],)
            ).fetchone()["c"]
            d["ingredient_count"] = count
            recipes.append(d)
    return {"recipes": recipes, "count": len(recipes)}


@router.get("/api/recipes/categories")
def list_categories():
    """List all distinct recipe categories."""
    with get_db() as conn:
        rows = conn.execute(
            "SELECT DISTINCT category FROM recipes WHERE category != '' ORDER BY category"
        ).fetchall()
    return {"categories": [r["category"] for r in rows]}


@router.get("/api/recipes/grouped")
def list_recipes_grouped(tags: Optional[str] = None):
    """List recipes grouped by category and base recipe name. Optional ?tags=gluten-free,dairy-free filter."""
    import re as _re
    DIET_PATTERN = _re.compile(r'\s*\((Gluten-free|Dairy-free|Egg-free|Vegan|GF Vegan|Dairy-free/Vegan)\)\s*')
    # Parse filter tags
    filter_tags = set()
    if tags:
        filter_tags = set(t.strip().lower() for t in tags.split(",") if t.strip())
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM recipes ORDER BY category COLLATE NOCASE, name COLLATE NOCASE").fetchall()
        categories = {}
        for r in rows:
            # Tag filtering
            recipe_tags = set(t.strip().lower() for t in (r["diet_tags"] or "").split(",") if t.strip())
            if filter_tags and not filter_tags.issubset(recipe_tags):
                continue
            cat = r["category"] or "Uncategorized"
            name = r["name"]
            m = DIET_PATTERN.search(name)
            base_name = DIET_PATTERN.sub('', name).strip()
            diet = m.group(1) if m else "Regular"
            diet_tags = r["diet_tags"] or ""
            ing_count = conn.execute("SELECT COUNT(*) FROM recipe_ingredients WHERE recipe_id=?", (r["id"],)).fetchone()[0]
            variant = {"id": r["id"], "diet": diet, "diet_tags": diet_tags, "ingredient_count": ing_count}
            if cat not in categories:
                categories[cat] = {}
            if base_name not in categories[cat]:
                categories[cat][base_name] = {"base_name": base_name, "category": cat, "cook_time": r["cook_time"], "cook_temp": r["cook_temp"], "servings": r["servings"], "variants": []}
            categories[cat][base_name]["variants"].append(variant)
        # Sort variants: Regular first, then alphabetically
        diet_order = {"Regular": 0, "Gluten-free": 1, "Dairy-free": 2, "Dairy-free/Vegan": 2, "Egg-free": 3, "Vegan": 4, "GF Vegan": 5}
        result = []
        for cat in sorted(categories.keys()):
            groups = []
            for base_name in sorted(categories[cat].keys()):
                g = categories[cat][base_name]
                g["variants"].sort(key=lambda v: diet_order.get(v["diet"], 99))
                g["variant_count"] = len(g["variants"])
                groups.append(g)
            result.append({"category": cat, "groups": groups, "total": len(groups)})
    return {"categories": result, "total_recipes": len(rows) if not filter_tags else sum(len(c["groups"]) for c in result)}


# ── Recipe Matching ──────────────────────────────────────────────────────────


def _parse_qty(qty_str):
    """Parse a quantity string like '2', '1/2', '350' into a float. Returns None if unparseable."""
    if not qty_str or not qty_str.strip():
        return None
    s = qty_str.strip()
    # Handle fractions like "1/2"
    if "/" in s:
        parts = s.split("/")
        try:
            return float(parts[0]) / float(parts[1])
        except (ValueError, ZeroDivisionError):
            return None
    # Handle ranges like "1-2" — take the lower bound
    if "-" in s and not s.startswith("-"):
        parts = s.split("-", 1)
        try:
            return float(parts[0])
        except ValueError:
            pass
    try:
        return float(s)
    except ValueError:
        return None




def _expand_ingredient_candidates(name):
    """Expand ingredient name into candidate names for matching.

    Handles two common recipe patterns:
    1. Parenthetical options: "dairy-free milk (soy/almond/rice/oat)"
       → ["almond milk", "oat milk", "soy milk", "rice milk", ...]
       Strategy: option + last word of base (e.g. "almond" + "milk")
                 also each option standalone
    2. "or" alternatives: "caster or granulated sugar"
       → ["caster", "granulated sugar"]

    Returns a list of lowercase candidate names to try matching.
    """
    candidates = []
    lower = name.lower()

    # Pattern 1: "base (opt1/opt2/opt3)" — parenthetical slash-separated options
    paren_match = _re.match(r'^(.+?)\s*\(([^)]+)\)\s*$', lower)
    if paren_match:
        base = paren_match.group(1).strip()
        options_str = paren_match.group(2)
        # Could be slash-separated or comma-separated
        options = _re.split(r'[/|,]', options_str)
        options = [o.strip() for o in options if o.strip()]

        # Last word of base is the category noun (e.g. "milk" from "dairy-free milk")
        base_words = base.split()
        last_noun = base_words[-1] if base_words else ""

        for opt in options:
            # "almond milk" — option + last noun of base
            if last_noun and opt != last_noun:
                candidates.append(f"{opt} {last_noun}")
            # Also try just the option (handles "soy" as an item name)
            candidates.append(opt)
        # Try base without parens (e.g. "dairy-free milk")
        if base:
            candidates.append(base)

    # Pattern 2: "thing or other thing" — "or" separated alternatives
    if " or " in lower:
        parts = lower.split(" or ")
        for part in parts:
            part = part.strip()
            if part:
                candidates.append(part)

    # Deduplicate while preserving order
    seen = set()
    unique = []
    for c in candidates:
        if c not in seen:
            seen.add(c)
            unique.append(c)
    return unique


def _match_ingredient(conn, ing, inv_by_name, alias_map):
    """Match a single recipe ingredient to inventory. Returns (match_dict or None).

    Matching tiers (in order):
    1. Direct link: recipe_ingredients.item_id is set
    2. Direct name: ingredient name matches inventory item name (case-insensitive)
    3. Alias: ingredient name matches ingredient_aliases entry
    4. Expanded candidates: parenthetical options and "or" alternatives

    No tag matching, no fuzzy matching.
    """
    ing_lower = ing["name"].lower()

    # Tier 1: Direct item_id link
    if ing["item_id"]:
        item = conn.execute("SELECT id, name, quantity FROM items WHERE id = ?",
                            (ing["item_id"],)).fetchone()
        if item:
            need = _parse_qty(ing["quantity"])
            have = item["quantity"] if item["quantity"] else 0
            return {
                "item_id": item["id"],
                "item_name": item["name"],
                "matched_via": "linked",
                "need": need,
                "have": have,
                "quantity_status": _quantity_status(need, have),
            }

    # Tier 2: Direct name match
    if ing_lower in inv_by_name:
        item = inv_by_name[ing_lower]
        need = _parse_qty(ing["quantity"])
        have = item["quantity"] if item["quantity"] else 0
        return {
            "item_id": item["id"],
            "item_name": item["name"],
            "matched_via": "name",
            "need": need,
            "have": have,
            "quantity_status": _quantity_status(need, have),
        }

    # Tier 3: Alias match
    if ing_lower in alias_map:
        item_id = alias_map[ing_lower]
        item = conn.execute("SELECT id, name, quantity FROM items WHERE id = ?",
                            (item_id,)).fetchone()
        if item:
            need = _parse_qty(ing["quantity"])
            have = item["quantity"] if item["quantity"] else 0
            return {
                "item_id": item["id"],
                "item_name": item["name"],
                "matched_via": "alias",
                "need": need,
                "have": have,
                "quantity_status": _quantity_status(need, have),
            }

    # Tier 4: Expanded candidates from parenthetical options / "or" alternatives
    candidates = _expand_ingredient_candidates(ing["name"])
    for candidate in candidates:
        # Try direct name match
        if candidate in inv_by_name:
            item = inv_by_name[candidate]
            need = _parse_qty(ing["quantity"])
            have = item["quantity"] if item["quantity"] else 0
            return {
                "item_id": item["id"],
                "item_name": item["name"],
                "matched_via": "expanded",
                "need": need,
                "have": have,
                "quantity_status": _quantity_status(need, have),
            }
        # Try alias match
        if candidate in alias_map:
            item_id = alias_map[candidate]
            item = conn.execute("SELECT id, name, quantity FROM items WHERE id = ?",
                                (item_id,)).fetchone()
            if item:
                need = _parse_qty(ing["quantity"])
                have = item["quantity"] if item["quantity"] else 0
                return {
                    "item_id": item["id"],
                    "item_name": item["name"],
                    "matched_via": "expanded",
                    "need": need,
                    "have": have,
                    "quantity_status": _quantity_status(need, have),
                }

    return None


def _quantity_status(need, have):
    """Compare needed vs available quantity. Returns status string."""
    if need is None:
        return "unclear"
    if have >= need:
        return "enough"
    if have > 0:
        return "partial"
    return "missing"


def _build_match_context(conn):
    """Build lookup dicts for matching. Returns (inv_by_name, alias_map)."""
    inv_rows = conn.execute("SELECT id, name, quantity FROM items").fetchall()
    inv_by_name = {}
    for item in inv_rows:
        inv_by_name[item["name"].lower()] = item
    alias_rows = conn.execute("SELECT alias, item_id FROM ingredient_aliases").fetchall()
    alias_map = {}
    for a in alias_rows:
        alias_map[a["alias"].lower()] = a["item_id"]
    return inv_by_name, alias_map


import json as _json
import subprocess as _subprocess
import asyncio as _asyncio

VENV_PYTHON = "/home/mee/.hermes/hermes-agent/venv/bin/python"
MATCH_SCRIPT = os.path.join(_db.BASE_DIR, "scripts", "llm_ingredient_matcher.py")


def _resolve_with_hermes(conn, unmatched_ingredients, inventory_names):
    """Batch-call Hermes to resolve unmatched ingredients. Saves results as aliases."""
    if not unmatched_ingredients:
        return {}

    payload = _json.dumps({
        "ingredients": unmatched_ingredients,
        "inventory": inventory_names,
    })

    try:
        proc = _subprocess.run(
            [VENV_PYTHON, MATCH_SCRIPT],
            input=payload,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if proc.returncode != 0:
            print(f"[HERMES MATCH] Error: {proc.stderr.strip()}", flush=True)
            return {}

        result = _json.loads(proc.stdout.strip())
        matches = result.get("matches", [])

        # Build lookup: inventory name (lowercase) -> item id
        inv_lookup = {}
        for row in conn.execute("SELECT id, name FROM items").fetchall():
            inv_lookup[row["name"].lower()] = row["id"]

        resolved = {}
        for m in matches:
            ingredient = m.get("ingredient")
            item_name = m.get("item_name")
            if not ingredient or not item_name:
                continue
            item_name_lower = item_name.lower()
            if item_name_lower not in inv_lookup:
                continue
            item_id = inv_lookup[item_name_lower]

            # Save as alias automatically
            existing = conn.execute(
                "SELECT id FROM ingredient_aliases WHERE alias = ? COLLATE NOCASE",
                (ingredient.lower(),)
            ).fetchone()
            if not existing:
                conn.execute(
                    "INSERT INTO ingredient_aliases (alias, item_id) VALUES (?, ?)",
                    (ingredient.lower(), item_id)
                )
                print(f"[HERMES MATCH] Auto-aliased: '{ingredient}' → '{item_name}'", flush=True)

            resolved[ingredient.lower()] = {
                "item_id": item_id,
                "item_name": item_name,
                "reasoning": m.get("reasoning", ""),
            }

        conn.commit()
        return resolved

    except Exception as e:
        print(f"[HERMES MATCH] Exception: {e}", flush=True)
        return {}


@router.get("/api/recipes/what-can-i-make")
def what_can_i_make():
    """Find recipes ranked by how many ingredients you have in stock.

    Exact matching only:
    1. Direct: recipe ingredient name matches inventory item name (case-insensitive)
    2. Alias: recipe ingredient name matches an entry in ingredient_aliases
    3. Link: recipe_ingredients.item_id points to an inventory item

    No tag matching, no fuzzy matching. Quantity-aware.
    """
    with get_db() as conn:
        recipes = conn.execute("SELECT * FROM recipes ORDER BY name COLLATE NOCASE").fetchall()
        inv_by_name, alias_map = _build_match_context(conn)

        results = []
        for recipe in recipes:
            ing_rows = conn.execute(
                "SELECT * FROM recipe_ingredients WHERE recipe_id = ?",
                (recipe["id"],)
            ).fetchall()
            required = [i for i in ing_rows if not i["optional"]]
            optional = [i for i in ing_rows if i["optional"]]
            total_required = len(required)
            matched = 0
            have_enough = 0
            missing = []
            matched_detail = []

            for ing in required:
                m = _match_ingredient(conn, ing, inv_by_name, alias_map)
                if m:
                    matched += 1
                    if m["quantity_status"] == "enough":
                        have_enough += 1
                    matched_detail.append({
                        "ingredient": ing["name"],
                        "matched_via": m["matched_via"],
                        "item": m["item_name"],
                        "item_id": m["item_id"],
                        "quantity_status": m["quantity_status"],
                        "need": m["need"],
                        "have": m["have"],
                    })
                else:
                    # Clean ingredient name for display in missing list
                    clean_name = ing["name"].lower()
                    # Strip section markers (### ...)
                    import re
                    clean_name = re.sub(r'^#+\s*', '', clean_name)
                    # Strip quantities at start: (1 cup), 2½ tablespoons, etc.
                    clean_name = re.sub(r'^\(?[\d⅛⅓⅔¼½¾⅜⅝⅞]+\s*[-–]?\s*[\d⅛⅓⅔¼½¾⅜⅝⅞]*\s*(cups?|tablespoons?|tbsp|teaspoons?|tsp|oz|lb|g|kg|ml|l|sticks?|pinches?|dashes?|cans?|bunches?|slices?|pieces?|whole|handfuls?|medium|large)\)?\s*,?\s*', '', clean_name)
                    # Strip parenthetical notes
                    clean_name = re.sub(r'\([^)]*\)', '', clean_name)
                    # Replace comma-space prep states with em dash
                    clean_name = clean_name.replace(', ', ' — ')
                    # Strip trailing punctuation
                    clean_name = clean_name.strip().strip(',').strip()
                    missing.append(clean_name)

            pct = round(matched / total_required * 100) if total_required else 100
            qty_pct = round(have_enough / total_required * 100) if total_required else 100
            results.append({
                "recipe_id": recipe["id"],
                "name": recipe["name"],
                "category": recipe["category"],
                "total_required": total_required,
                "matched": matched,
                "have_enough": have_enough,
                "optional_count": len(optional),
                "percent_complete": pct,
                "percent_stocked": qty_pct,
                "can_make": matched == total_required,
                "missing": missing,
                "matched_detail": matched_detail,
            })

    results.sort(key=lambda r: (r["percent_stocked"], r["percent_complete"]), reverse=True)
    return {"results": results, "can_make_count": sum(1 for r in results if r["can_make"])}


@router.get("/api/recipes/{recipe_id}/match")
def recipe_match(recipe_id: int):
    """Per-recipe matching detail. Shows each ingredient's match status and quantity.

    On first view, batch-resolves unmatched ingredients via Hermes and caches
    results as aliases. Subsequent views use cached aliases (instant).
    """
    with get_db() as conn:
        recipe = conn.execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
        if not recipe:
            raise HTTPException(404, "Recipe not found")

        ing_rows = conn.execute(
            "SELECT * FROM recipe_ingredients WHERE recipe_id = ? ORDER BY id",
            (recipe_id,)
        ).fetchall()

        # Phase 1: Local matching (tiers 1-3)
        inv_by_name, alias_map = _build_match_context(conn)
        ingredients = []
        unmatched_names = []

        for ing in ing_rows:
            m = _match_ingredient(conn, ing, inv_by_name, alias_map)
            ingredients.append({
                "id": ing["id"],
                "name": ing["name"],
                "quantity": ing["quantity"],
                "unit": ing["unit"],
                "optional": bool(ing["optional"]),
                "item_id": ing["item_id"],
                "matched": m is not None,
                "match_detail": m,
                "resolved_by_hermes": False,
            })
            if not m and not ing["optional"]:
                unmatched_names.append(ing["name"])

        # Phase 2: Resolve unmatched via Hermes (batch, cached as aliases)
        if unmatched_names:
            inventory_names = list(inv_by_name.keys())
            hermes_results = _resolve_with_hermes(conn, unmatched_names, inventory_names)

            if hermes_results:
                # Re-match with new aliases
                inv_by_name, alias_map = _build_match_context(conn)
                for ing_dict in ingredients:
                    if not ing_dict["matched"]:
                        ing_row = conn.execute(
                            "SELECT * FROM recipe_ingredients WHERE id = ?",
                            (ing_dict["id"],)
                        ).fetchone()
                        m = _match_ingredient(conn, ing_row, inv_by_name, alias_map)
                        if m:
                            ing_dict["matched"] = True
                            ing_dict["match_detail"] = m
                            ing_dict["resolved_by_hermes"] = True

        required = [i for i in ingredients if not i["optional"]]
        matched_count = sum(1 for i in required if i["matched"])
        enough_count = sum(1 for i in required if (i.get("match_detail") or {}).get("quantity_status") == "enough")
        total = len(required)

        return {
            "recipe_id": recipe["id"],
            "name": recipe["name"],
            "category": recipe["category"],
            "ingredients": ingredients,
            "summary": {
                "total_required": total,
                "matched": matched_count,
                "have_enough": enough_count,
                "percent_complete": round(matched_count / total * 100) if total else 100,
                "percent_stocked": round(enough_count / total * 100) if total else 100,
                "can_make": enough_count == total,
                "missing": [i["name"] for i in required if not i["matched"]],
            },
        }


@router.put("/api/recipes/{recipe_id}/ingredients/{ingredient_id}/link")
async def link_ingredient(recipe_id: int, ingredient_id: int, request: Request):
    """Link a recipe ingredient to an inventory item."""
    body = await request.json()
    item_id = body.get("item_id")
    if not item_id:
        raise HTTPException(400, "item_id required")
    with get_db() as conn:
        ing = conn.execute("SELECT id FROM recipe_ingredients WHERE id = ? AND recipe_id = ?",
                           (ingredient_id, recipe_id)).fetchone()
        if not ing:
            raise HTTPException(404, "Ingredient not found")
        item = conn.execute("SELECT id FROM items WHERE id = ?", (item_id,)).fetchone()
        if not item:
            raise HTTPException(404, "Inventory item not found")
        conn.execute("UPDATE recipe_ingredients SET item_id = ? WHERE id = ?",
                     (item_id, ingredient_id))
        conn.commit()
    return {"message": "Linked", "ingredient_id": ingredient_id, "item_id": item_id}


@router.put("/api/recipes/{recipe_id}/ingredients/{ingredient_id}/unlink")
def unlink_ingredient(recipe_id: int, ingredient_id: int):
    """Unlink a recipe ingredient from its inventory item."""
    with get_db() as conn:
        ing = conn.execute("SELECT id FROM recipe_ingredients WHERE id = ? AND recipe_id = ?",
                           (ingredient_id, recipe_id)).fetchone()
        if not ing:
            raise HTTPException(404, "Ingredient not found")
        conn.execute("UPDATE recipe_ingredients SET item_id = NULL WHERE id = ?",
                     (ingredient_id,))
        conn.commit()
    return {"message": "Unlinked", "ingredient_id": ingredient_id}


@router.get("/api/recipes/{recipe_id}")
def get_recipe(recipe_id: int):
    """Get a single recipe with all ingredients."""
    with get_db() as conn:
        d = _get_recipe_full(conn, recipe_id)
        if not d:
            raise HTTPException(404, "Recipe not found")
    return d


@router.get("/api/recipes/{recipe_id}/variants")
def get_recipe_variants(recipe_id: int):
    """Get sibling recipe variants sharing the same base recipe name."""
    _DIET_PATTERN = _re.compile(r'\s*\((Gluten-free|Dairy-free|Egg-free|Vegan|GF Vegan|Dairy-free/Vegan)\)\s*')
    with get_db() as conn:
        d = _get_recipe_full(conn, recipe_id)
        if not d:
            raise HTTPException(404, "Recipe not found")
        name = d["name"]
        m = _DIET_PATTERN.search(name)
        base_name = _DIET_PATTERN.sub('', name).strip()
        # Find all recipes whose name matches this base_name pattern
        rows = conn.execute("SELECT * FROM recipes ORDER BY name COLLATE NOCASE").fetchall()
        variants = []
        for r in rows:
            rname = r["name"]
            rm = _DIET_PATTERN.search(rname)
            rbase = _DIET_PATTERN.sub('', rname).strip()
            if rbase == base_name:
                diet = rm.group(1) if rm else "Regular"
                variants.append({
                    "id": r["id"],
                    "name": rname,
                    "diet": diet,
                    "variant_tags": r["diet_tags"] or "",
                })
        # Sort: Regular first, then alphabetically by diet
        _diet_order = {"Regular": 0, "Gluten-free": 1, "Dairy-free": 2, "Dairy-free/Vegan": 2, "Egg-free": 3, "Vegan": 4, "GF Vegan": 5}
        variants.sort(key=lambda v: _diet_order.get(v["diet"], 99))
    return {"variants": variants}


# ── Diet Conversion Engine (rules-driven, JSON-backed) ──────────────────────

def _load_conversion_rules():
    """Load conversion rules: open-source defaults from conversion_rules.json
    (committed to repo), then overlay knowledge-extracted overrides from
    conversion_rules_overrides.json (gitignored, created by extract_knowledge.py).

    Deep-merge: overrides replace/add keys at each level without clobbering
    sibling keys that weren't mentioned. This lets books refine specific values
    (e.g. xanthan_gum_per_120g_flour_tsp.cake) without replacing everything.
    """
    import copy as _copy

    defaults_path = os.path.join(_db.BASE_DIR, "references", "conversion-rules", "conversion_rules.json")
    overrides_path = os.path.join(_db.BASE_DIR, "references", "conversion-rules", "conversion_rules_overrides.json")

    fallback = {
        "gluten_free": {
            "xanthan_gum_per_120g_flour_tsp": {"default": 0.25, "bread": 0.5},
            "xanthan_gum_categories": {"bread": 0.5, "default": 0.25},
        },
        "dairy_free": {"sources": {}},
        "egg_free": {"replacements_per_egg": [], "sources": {}},
        "_schema_version": 0,
        "_source": "in-memory fallback (no conversion_rules.json found)",
    }

    # Load defaults
    try:
        with open(defaults_path) as f:
            rules = json.load(f)
        loaded_from = defaults_path
    except (FileNotFoundError, json.JSONDecodeError) as e:
        print(f"[CONVERSION RULES] Could not load defaults {defaults_path}: {e}")
        return _copy.deepcopy(fallback)

    # Load and deep-merge overrides (if any)
    try:
        with open(overrides_path) as f:
            overrides = json.load(f)
        _deep_merge(rules, overrides)
        print(f"[CONVERSION RULES] Loaded defaults from {defaults_path}, "
              f"merged overrides from {overrides_path}")
    except FileNotFoundError:
        print(f"[CONVERSION RULES] Loaded defaults from {defaults_path} "
              f"(no overrides file found)")
    except json.JSONDecodeError as e:
        print(f"[CONVERSION RULES] Ignoring malformed overrides {overrides_path}: {e}")

    return rules


def _deep_merge(base: dict, override: dict) -> None:
    """Recursively merge override into base in-place. Lists are replaced,
    not merged — for lists the book extractor should provide a complete
    replacement list."""
    for key, val in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(val, dict):
            _deep_merge(base[key], val)
        else:
            base[key] = val

_CONVERSION_RULES = _load_conversion_rules()


_DIET_PATTERN = _re.compile(r'\s*\((Gluten-free|Dairy-free|Egg-free|Vegan|GF Vegan|Dairy-free/Vegan)\)\s*')

_valid_target_diets = {"Regular", "Gluten-free", "Dairy-free", "Egg-free", "GF+DF", "Vegan", "GF Vegan"}

_diet_to_tags = {
    "Regular": "",
    "Gluten-free": "gluten-free",
    "Dairy-free": "dairy-free",
    "Egg-free": "egg-free",
    "GF+DF": "gluten-free,dairy-free",
    "Vegan": "vegan,dairy-free,egg-free",
    "GF Vegan": "gluten-free,vegan,dairy-free,egg-free",
}

_DIET_PATTERNS = {
    "Gluten-free": r'\(Gluten-free\)',
    "Dairy-free": r'\(Dairy-free\)',
    "Egg-free": r'\(Egg-free\)',
    "GF+DF": r'\(GF\+DF\)',
    "Vegan": r'\(Vegan\)',
    "GF Vegan": r'\(GF Vegan\)',
    "Dairy-free/Vegan": r'\(Dairy-free/Vegan\)',
}
_DIET_PATTERN = _re.compile(r'\s*\((Gluten-free|Dairy-free|Egg-free|GF\+DF|Vegan|GF Vegan|Dairy-free/Vegan)\)\s*')


def _detect_diet_from_name(name: str) -> str:
    """Detect diet from recipe name using the same pattern as get_recipe_variants."""
    m = _DIET_PATTERN.search(name)
    return m.group(1) if m else "Regular"


def _strip_diet_from_name(name: str) -> str:
    """Remove diet suffix from recipe name."""
    return _DIET_PATTERN.sub('', name).strip()


def _is_dairy_ingredient(name: str) -> bool:
    """Check if an ingredient name refers to a dairy product."""
    n = name.lower()
    dairy_keywords = [
        "butter", "milk", "yogurt", "cream cheese", "heavy cream",
        "whole milk", "skim milk", "2% milk", "buttermilk", "sour cream",
        "cream", "ricotta", "mascarpone",
    ]
    for kw in dairy_keywords:
        if n == kw or n.startswith(kw + " ") or n.startswith(kw + "\t"):
            return True
    return False


def _is_egg_ingredient(name: str) -> bool:
    """Check if an ingredient name refers to eggs."""
    n = name.lower()
    return n in ("egg", "eggs") or n.startswith("egg ") or n.startswith("eggs ")


def _parse_qty_float(qty_str) -> float:
    """Parse quantity to float, returns 0.0 if unparseable."""
    if not qty_str or not str(qty_str).strip():
        return 0.0
    s = str(qty_str).strip()
    if "/" in s:
        parts = s.split("/")
        try:
            return float(parts[0]) / float(parts[1])
        except (ValueError, ZeroDivisionError):
            return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def _convert_ingredients(ingredients: list, source_diet: str, target_diet: str, category: str) -> tuple:
    """Convert ingredients from source diet to target diet.
    Rules come from conversion_rules.json — no hardcoded constants.
    Returns (new_ingredients, changes)."""

    rules = _CONVERSION_RULES
    gf_rules = rules.get("gluten_free", {})
    df_rules = rules.get("dairy_free", {})
    ef_rules = rules.get("egg_free", {})

    changes = []
    new_ings = []
    extra_ingredients = []

    # ── Determine which conversions to apply ──
    target_d = target_diet.lower()
    source_d = source_diet.lower()

    apply_gf = ("gluten-free" in target_d) or ("gf " in target_d and "gluten-free" not in source_d) or target_d == "gf+df"
    apply_df = ("dairy-free" in target_d) or (target_d in ("gf+df", "vegan", "gf vegan", "dairy-free/vegan") and "dairy-free" not in source_d)
    apply_ef = ("egg-free" in target_d) or (target_d in ("vegan", "gf vegan", "dairy-free/vegan") and "egg-free" not in source_d)

    # ── Helper: is an ingredient dairy? ──
    def _dairy_swap(name):
        n = name.lower()
        for subs in df_rules.get("butter_substitutes", []):
            kw = subs["match"]
            if kw in n and not any(x in n for x in subs.get("exclude_contains", [])):
                new = name.replace(kw, subs["replace_with"])
                new = new[0].upper() + new[1:] if new else new
                return new, f"Dairy-free: '{name}' -> '{new}'"
        for subs in df_rules.get("milk_substitutes", []):
            kw = subs["match"]
            if kw in n and not any(x in n for x in subs.get("exclude_contains", [])):
                prefix = name.split()[0] if name.split() else ""
                if prefix.lower() in ("whole", "skim", "2%", "low-fat", "non-fat", "reduced-fat", "evaporated"):
                    new = prefix + " dairy-free milk"
                else:
                    new = subs["replace_with"]
                return new, f"Dairy-free: '{n}' -> '{new}'"
        for subs in df_rules.get("yogurt_substitutes", []):
            kw = subs["match"]
            if kw in n and not any(x in n for x in subs.get("exclude_contains", [])):
                return subs["replace_with"], f"Dairy-free: '{name}' -> '{subs['replace_with']}'"
        for subs in df_rules.get("cream_cheese_substitutes", []):
            kw = subs["match"]
            if kw in n and not any(x in n for x in subs.get("exclude_contains", [])):
                # handle cornstarch addition
                qty_val = _parse_qty_float(qty)
                cs_per = subs.get("add_cornstarch_per_225g")
                if cs_per and qty_val > 200:
                    cs_amt = round(max(qty_val / 225 * cs_per, cs_per), 1)
                    extra_ingredients.append({
                        "name": "Cornstarch", "quantity": str(cs_amt), "unit": "g",
                        "optional": False, "item_id": None,
                        "change": f"Dairy-free: added {cs_amt}g cornstarch for cream cheese moisture",
                    })
                return subs["replace_with"], f"Dairy-free: '{name}' -> '{subs['replace_with']}'"
        return name, None

    # ── Phase 1: Transform existing ingredients ──
    for ing in ingredients:
        name = ing.get("name", "")
        qty = ing.get("quantity", "")
        unit = ing.get("unit", "")
        is_optional = ing.get("optional", False)
        item_id = ing.get("item_id")

        # Dairy-free swaps
        if apply_df:
            new_name, note = _dairy_swap(name)
            if note:
                name = new_name
                changes.append(note)

        # Gluten-free flour swap
        if apply_gf:
            n_lower = name.lower()
            patterns = gf_rules.get("flour_rename_patterns", [])
            suffix = gf_rules.get("flour_rename_suffix_match", " flour")
            exclude = gf_rules.get("flour_rename_exclude_contains", ["gf", "gluten-free", "almond", "coconut"])
            is_flour = n_lower in patterns or n_lower.endswith(suffix) or "all-purpose" in n_lower
            if is_flour and not any(x in n_lower for x in exclude):
                name = gf_rules.get("flour_new_name", "Gluten-free flour blend")

        # Egg-free substitutions
        if apply_ef:
            n_lower = name.lower()
            egg_patterns = ef_rules.get("egg_match_patterns", ["egg", "eggs"])
            egg_excludes = ef_rules.get("egg_exclude_contains", ["flax", "chia"])
            if n_lower in egg_patterns and not any(x in n_lower for x in egg_excludes):
                qty_val = _parse_qty_float(qty)
                num_eggs = max(int(qty_val), 1) if qty_val > 0 else 1
                name = None  # remove egg

                milk_name = "Dairy-free milk" if apply_df else "Milk"
                for sub in ef_rules.get("replacements_per_egg", []):
                    s_name = sub["name"]
                    s_role = sub.get("role", "")
                    if s_role == "aeration":
                        s_qty = sub.get("quantity_tsp", sub.get("quantity", 0))
                        total = s_qty * num_eggs
                        unit_str = sub.get("unit", "tsp")
                        xtra = {"name": s_name, "quantity": str(total), "unit": unit_str,
                                "optional": False, "item_id": None,
                                "change": f"Egg-free: added {total}{unit_str} {s_name} for aeration ({num_eggs} egg(s) removed)"}
                    elif s_role == "aeration-activator":
                        s_qty = sub.get("quantity_tsp", sub.get("quantity", 0))
                        total = s_qty * num_eggs
                        unit_str = sub.get("unit", "tsp")
                        xtra = {"name": s_name, "quantity": str(total), "unit": unit_str,
                                "optional": False, "item_id": None,
                                "change": f"Egg-free: added {total}{unit_str} {s_name} to activate leavening"}
                    elif s_role == "moisture":
                        s_qty = sub.get("quantity_tbsp", sub.get("quantity", 0))
                        total = s_qty * num_eggs
                        xtra = {"name": milk_name, "quantity": str(total), "unit": "tbsp",
                                "optional": False, "item_id": None,
                                "change": f"Egg-free: added {total} tbsp {milk_name.lower()} for moisture"}
                    elif s_role == "bulk":
                        s_qty = sub.get("quantity_tbsp", sub.get("quantity", 0))
                        total = s_qty * num_eggs
                        starch_name = sub.get("name", "cornstarch")
                        xtra = {"name": starch_name, "quantity": str(total), "unit": "tbsp",
                                "optional": False, "item_id": None,
                                "change": f"Egg-free: added {total} tbsp {starch_name} for bulk replacing {num_eggs} egg(s)"}
                    else:
                        continue
                    extra_ingredients.append(xtra)

        if name is None:
            continue

        new_ings.append({
            "name": name, "quantity": qty, "unit": unit,
            "optional": is_optional, "item_id": item_id,
        })

    # ── Phase 2: Calculate xanthan gum for gluten-free ──
    if apply_gf:
        total_flour_g = 0
        for ing in ingredients:
            n_lower = ing.get("name", "").lower()
            patterns = gf_rules.get("flour_rename_patterns", [])
            suffix = gf_rules.get("flour_rename_suffix_match", " flour")
            is_flour = n_lower in patterns or n_lower.endswith(suffix) or "all-purpose" in n_lower
            if is_flour:
                qty_v = _parse_qty_float(ing.get("quantity", ""))
                unit_v = ing.get("unit", "").lower()
                if qty_v > 0:
                    if unit_v in ("g", "gram", "grams"):
                        total_flour_g += qty_v
                    elif unit_v in ("cup", "cups", "c"):
                        total_flour_g += qty_v * 120

        if total_flour_g > 0:
            cat_lower = category.lower()
            xcats = gf_rules.get("xanthan_gum_categories", {})
            xanthan_rate = xcats.get("default", 0.25)
            for kw in ("bread", "bun", "roll", "cookie", "cake", "muffin",
                       "cupcake", "brownie", "pastry", "pie", "scone", "pizza"):
                if kw in cat_lower and kw in xcats:
                    xanthan_rate = xcats[kw]
                    break

            xanthan_per = gf_rules.get("xanthan_gum_per_120g_flour_tsp", {})
            if isinstance(xanthan_per, dict):
                xanthan_rate = xanthan_per.get("default", xanthan_rate)

            spans = total_flour_g / 120
            amt = spans * xanthan_rate
            rounded = max(round(amt * 4) / 4, 0.25)
            s = str(int(rounded)) if rounded == int(rounded) else str(rounded)
            extra_ingredients.append({
                "name": "Xanthan gum", "quantity": s, "unit": "tsp",
                "optional": False, "item_id": None,
                "change": f"Gluten-free: added {s} tsp xanthan gum for {round(total_flour_g)}g GF flour",
            })
            changes.append(f"Gluten-free: added {s} tsp xanthan gum")

    # ── Phase 3: Add extras ──
    for extra in extra_ingredients:
        note = extra.pop("change", None)
        new_ings.append(extra)
        if note:
            changes.append(note)

    return new_ings, changes


@router.post("/api/recipes/{recipe_id}/create-variant", status_code=201)
def create_recipe_variant(recipe_id: int, req: VariantCreateRequest):
    """
    Create a diet-converted variant of a recipe.
    Body: {"target_diet": "Gluten-free"} or {"target_diet": "Vegan"}, etc.
    Target diets: Regular, Gluten-free, Dairy-free, Egg-free, Vegan, GF Vegan
    """
    if req.target_diet not in _valid_target_diets:
        raise HTTPException(400, f"Invalid target diet: '{req.target_diet}'. Must be one of: {', '.join(sorted(_valid_target_diets))}")

    with get_db() as conn:
        # Get source recipe with ingredients
        d = _get_recipe_full(conn, recipe_id)
        if not d:
            raise HTTPException(404, "Recipe not found")

        # Detect source diet from recipe name
        source_diet = _detect_diet_from_name(d["name"])
        base_name = _strip_diet_from_name(d["name"])
        target_diet = req.target_diet
        new_name = f"{base_name} ({target_diet})"

        # Check if a variant with this exact name already exists
        existing = conn.execute("SELECT id FROM recipes WHERE name = ?", (new_name,)).fetchone()
        if existing:
            return {
                "id": existing["id"],
                "message": "Variant already exists",
                "name": new_name,

                "changes": [],
            }

        # Apply ingredient conversions
        converted_ings, changes = _convert_ingredients(
            d["ingredients"], source_diet, target_diet, d.get("category", "")
        )

        # Determine diet_tags
        diet_tags = _diet_to_tags.get(target_diet, "")

        # Insert new recipe
        cur = conn.execute(
            "INSERT INTO recipes (name, category, prep_time, cook_time, cook_temp, servings, instructions, notes, diet_tags) VALUES (?,?,?,?,?,?,?,?,?)",
            (new_name, d["category"], d["prep_time"], d["cook_time"],
             d["cook_temp"], d["servings"], d["instructions"], d["notes"], diet_tags)
        )
        new_recipe_id = cur.lastrowid

        # Insert converted ingredients
        for ing in converted_ings:
            conn.execute(
                "INSERT INTO recipe_ingredients (recipe_id, name, quantity, unit, optional, item_id) VALUES (?,?,?,?,?,?)",
                (new_recipe_id, clean_ingredient_name(ing["name"]), ing["quantity"], ing["unit"],
                 int(ing.get("optional", False)), ing.get("item_id"))
            )

        # Auto-match ingredients against inventory
        newly_matched = auto_match_for_recipe(conn, new_recipe_id)
        if newly_matched > 0:
            print(f"[auto-match] Variant '{new_name}': {newly_matched} ingredients auto-matched")

        conn.commit()

    return {
        "id": new_recipe_id,
        "message": "Variant created",
        "name": new_name,
        "changes": changes,
    }



@router.post("/api/recipes", status_code=201)
def create_recipe(recipe: RecipeCreate):
    """Create a new recipe with ingredients."""
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO recipes (name, category, prep_time, cook_time, cook_temp, servings, instructions, notes) VALUES (?,?,?,?,?,?,?,?)",
            (recipe.name, recipe.category, recipe.prep_time, recipe.cook_time,
             recipe.cook_temp, recipe.servings, recipe.instructions, recipe.notes)
        )
        recipe_id = cur.lastrowid
        for ing in recipe.ingredients:
            conn.execute(
                "INSERT INTO recipe_ingredients (recipe_id, name, quantity, unit, optional, item_id) VALUES (?,?,?,?,?,?)",
                (recipe_id, clean_ingredient_name(ing.name), ing.quantity, ing.unit, int(ing.optional), None)
            )
        # Auto-match any unlinked ingredients for this new recipe
        newly_matched = auto_match_for_recipe(conn, recipe_id)
        if newly_matched > 0:
            print(f"[auto-match] New recipe '{recipe.name}': {newly_matched} ingredients auto-matched")
    # run_knowledge_extraction()
    return {"id": recipe_id, "message": "Recipe created"}


@router.put("/api/recipes/{recipe_id}")
def update_recipe(recipe_id: int, update: RecipeUpdate):
    """Update recipe fields. Replaces ingredients if provided."""
    with get_db() as conn:
        existing = conn.execute("SELECT id FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
        if not existing:
            raise HTTPException(404, "Recipe not found")
        fields = []
        values = []
        for field in ("name", "category", "prep_time", "cook_time", "cook_temp", "servings", "instructions", "notes"):
            val = getattr(update, field)
            if val is not None:
                fields.append(f"{field} = ?")
                values.append(val)
        if fields:
            fields.append("updated_at = CURRENT_TIMESTAMP")
            values.append(recipe_id)
            conn.execute(f"UPDATE recipes SET {', '.join(fields)} WHERE id = ?", values)
        if update.ingredients is not None:
            conn.execute("DELETE FROM recipe_ingredients WHERE recipe_id = ?", (recipe_id,))
            for ing in update.ingredients:
                conn.execute(
                    "INSERT INTO recipe_ingredients (recipe_id, name, quantity, unit, optional, item_id) VALUES (?,?,?,?,?,?)",
                (recipe_id, clean_ingredient_name(ing.name), ing.quantity, ing.unit, int(ing.optional), None)
            )
    # run_knowledge_extraction()
    return {"message": "Recipe updated"}


@router.delete("/api/recipes/{recipe_id}")
def delete_recipe(recipe_id: int):
    """Delete a recipe and all its ingredients."""
    with get_db() as conn:
        existing = conn.execute("SELECT id FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
        if not existing:
            raise HTTPException(404, "Recipe not found")
        conn.execute("DELETE FROM recipe_ingredients WHERE recipe_id = ?", (recipe_id,))
        conn.execute("DELETE FROM recipes WHERE id = ?", (recipe_id,))
    return {"message": "Recipe deleted"}


@router.get("/api/recipes/search")
def search_recipes(q: str = Query(..., min_length=1)):
    """Search recipes by name, category, or instructions."""
    pattern = f"%{q}%"
    with get_db() as conn:
        rows = conn.execute(
            """SELECT * FROM recipes
               WHERE name LIKE ? OR category LIKE ? OR instructions LIKE ? OR notes LIKE ?
               ORDER BY name COLLATE NOCASE""",
            (pattern, pattern, pattern, pattern)
        ).fetchall()
        recipes = []
        for r in rows:
            d = _recipe_row_to_dict(r)
            count = conn.execute(
                "SELECT COUNT(*) as c FROM recipe_ingredients WHERE recipe_id = ?",
                (r["id"],)
            ).fetchone()["c"]
            d["ingredient_count"] = count
            recipes.append(d)
    return {"query": q, "count": len(recipes), "recipes": recipes}


