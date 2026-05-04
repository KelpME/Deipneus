#!/usr/bin/env python3
"""Extract recipes from book section markdown using simple text parsing.

No LLM, no API calls — just deterministic parsing of known markdown patterns.

Called by the Deipneus server as a subprocess.
Usage: python3 extract_recipes.py <markdown_file>
"""
import sys
import json
import re


def parse_recipes(markdown):
    """Parse recipes from markdown text. Returns list of recipe dicts."""
    text = markdown.strip()
    if not text:
        return []

    # Split into recipe blocks: ## headings that are NOT "Page X".
    # A block is kept only if it contains an INGREDIENTS section.
    lines = text.split('\n')
    blocks = []
    cur_lines = []
    has_ingredients = False

    recipe_heading_re = re.compile(r'^##\s+(?!Page\s+\d)(.+)', re.IGNORECASE)

    for line in lines:
        m = recipe_heading_re.match(line.strip())
        if m:
            if cur_lines and has_ingredients:
                blocks.append('\n'.join(cur_lines))
            cur_lines = [line]
            has_ingredients = False
        else:
            cur_lines.append(line)
            if re.search(r'INGREDIENTS', line, re.IGNORECASE):
                has_ingredients = True

    if cur_lines and has_ingredients:
        blocks.append('\n'.join(cur_lines))

    recipes = []
    for block in blocks:
        recipe = parse_single_recipe(block)
        if recipe and len(recipe.get('ingredients', [])) >= 2:
            recipes.append(recipe)

    return recipes


def parse_single_recipe(block):
    """Parse a single recipe block into structured data."""
    lines = [l.strip() for l in block.split('\n') if l.strip()]
    if not lines:
        return None

    # ── Name from first ## heading ──
    name = ''
    for line in lines:
        m = re.match(r'^##\s+(?:A RECIPE FOR\s+)?(.+)', line)
        if m:
            name = m.group(1).strip()
            name = re.sub(r'\[.*?\]', '', name).strip()
            break
    if not name:
        return None

    # ── Metadata from **LABEL:** patterns ──
    prep_time = cook_time = cook_temp = servings = ''
    bold_meta_re = re.compile(r'^\*\*(.+?)\*\*\s*(.*)')

    for line in lines:
        m = bold_meta_re.match(line)
        if not m:
            continue
        label = m.group(1).strip().lower().rstrip(':')
        value = m.group(2).strip().rstrip('*').strip()

        if 'preparation' in label or label == 'prep time':
            prep_time = value
        elif 'cooking' in label or label == 'cook time':
            if re.search(r'\d{2,3}\s*°', value):
                tm = re.search(r'(\d{2,3})\s*°\s*(F|C)?', value)
                if tm:
                    cook_temp = f"{tm.group(1)}°{tm.group(2) or 'F'}"
            else:
                cook_time = value
        elif 'servings' in label or 'makes' in label or label == 'yield':
            servings = value

    # ── Section markers ──
    ing_start = None
    dirs_start = None
    for i, line in enumerate(lines):
        stripped = re.sub(r'[#*]', '', line).lower().strip()
        if stripped.startswith('ingredient') and ing_start is None:
            ing_start = i
        elif (stripped.startswith('direc') or stripped.startswith('method') or
              stripped.startswith('instruction')) and dirs_start is None:
            dirs_start = i

    # ── Cook temp from directions if not found in metadata ──
    if not cook_temp and dirs_start is not None:
        for line in lines[dirs_start:]:
            tm = re.search(r'(?:pre-?heat\s+)?(\d{2,3})\s*°\s*(F|C)?', line, re.IGNORECASE)
            if tm:
                cook_temp = f"{tm.group(1)}°{tm.group(2) or 'F'}"
                break

    # ── Ingredients ──
    ingredients = []
    ing_end = dirs_start if dirs_start is not None else len(lines)

    if ing_start is not None:
        for i in range(ing_start + 1, ing_end):
            line = lines[i].strip()
            if not line:
                continue
            if line.startswith('##'):
                break
            if line.startswith('|'):
                continue
            lower = line.lower().strip()
            if lower in ('ingredient', 'ingredients', 'amount'):
                continue

            # Strip leading bullets
            clean = re.sub(r'^[-•*–►■]\s*', '', line).strip()
            if not clean:
                continue

            optional = 'optional' in clean.lower() or 'if desired' in clean.lower()
            clean_name = re.sub(r'\s*\(can reduce.*?\)', '', clean).strip()
            clean_name = re.sub(r'\s*\(if desired\)', '', clean_name, flags=re.IGNORECASE).strip()

            # ── Quantity parsing ──
            # Fractions for regex
            FRAC = r'[¼½¾⅓⅔⅜⅝⅞]'
            # Build patterns in order of specificity (longest match first):
            # 1. Mixed numbers with "or/and/to" ranges: "3 or 4 1/2", "1 1/2 to 2 1/3"
            # 2. Mixed numbers: "1 1/2", "2 ½"
            # 3. Ranges: "3 or 4", "1/2 to 3/4"
            # 4. Fractions: "1/2", "⅓"
            # 5. Integers: "3"
            MIXED = r'\d+\s+(?:\d+/\d+|' + FRAC + r')'
            FRACTION = r'(?:\d+/\d+|' + FRAC + r')'
            INTEGER = r'\d+'

            QTY_PART = r'(?:' + MIXED + r'|' + FRACTION + r'|' + INTEGER + r')'
            QTY_RANGE_OR = r'(?:' + QTY_PART + r'\s+(?:or|and|to)\s*' + QTY_PART + r')'
            QTY_RANGE_DASH = r'(?:' + QTY_PART + r'-\d+)'
            QTY_FULL = r'(?:' + QTY_RANGE_OR + r'|' + QTY_RANGE_DASH + r'|' + QTY_PART + r')'

            UNITS = r'(?:tsp|tbsp|tablespoons?|teaspoons?|teaspoon|cups?|cup|oz|ounces?|pound|lbs?|lb|g\b|grams?|kg|ml\b|liters?|clove|cloves|slice|slices|pinch|dash|can|cans|stick|sticks|large|medium|small|whole)\b'

            # Pattern A: "1 1/2 cups of all-purpose flour"
            m = re.match(r'^(' + QTY_FULL + r')\s+(' + UNITS + r')\s+of\s+(.+)', clean_name, re.IGNORECASE)
            if m:
                ingredients.append({
                    'name': m.group(3).rstrip(',.').strip(),
                    'quantity': m.group(1).strip(),
                    'unit': m.group(2).strip().rstrip('s').lower(),
                    'optional': optional,
                })
                continue

            # Pattern B: "1/3 cup melted butter"
            m = re.match(r'^(' + QTY_FULL + r')\s+(' + UNITS + r')\s+(.+)', clean_name, re.IGNORECASE)
            if m:
                ingredients.append({
                    'name': m.group(3).rstrip(',.').strip(),
                    'quantity': m.group(1).strip(),
                    'unit': m.group(2).strip().rstrip('s').lower(),
                    'optional': optional,
                })
                continue

            # Pattern C: "Pinch of salt"
            if re.match(r'^(pinch|dash)\s+of\s+(.+)', clean_name, re.IGNORECASE):
                ingredients.append({
                    'name': re.sub(r'^(pinch|dash)\s+of\s+', '', clean_name, flags=re.IGNORECASE).rstrip(',.').strip(),
                    'quantity': '1',
                    'unit': 'pinch',
                    'optional': optional,
                })
                continue

            # Pattern D: "3 or 4 ripe bananas, smashed"
            m = re.match(r'^(' + QTY_FULL + r')\s+(.+?)(?:,\s+.*)$', clean_name, re.IGNORECASE)
            if m:
                n_part = m.group(2).strip().rstrip(',.').strip()
                if n_part:
                    ingredients.append({
                        'name': n_part,
                        'quantity': m.group(1).strip(),
                        'unit': '',
                        'optional': optional,
                    })
                    continue

            # Pattern E: "1 egg, beaten" (single number + name)
            m = re.match(r'^(' + INTEGER + r'|\d+)\s+(.+?)(?:,\s+.*)$', clean_name, re.IGNORECASE)
            if m:
                n_part = m.group(2).strip().rstrip(',.').strip()
                if n_part:
                    ingredients.append({
                        'name': n_part,
                        'quantity': m.group(1).strip(),
                        'unit': '',
                        'optional': optional,
                    })
                    continue

            # Fallback
            if clean_name:
                ingredients.append({
                    'name': clean_name.rstrip(',.').strip(),
                    'quantity': '',
                    'unit': '',
                    'optional': optional,
                })

    # ── Instructions ──
    instructions_lines = []
    if dirs_start is not None:
        for line in lines[dirs_start:]:
            # Skip the section header itself
            stripped_hdr = re.sub(r'[#*\s]', '', line).lower()
            if stripped_hdr in ('direc', 'direction', 'directions', 'method', 'instruction', 'instructions'):
                continue
            if line.startswith('##'):
                break
            if re.match(r'\[Image', line, re.IGNORECASE):
                continue
            lower = re.sub(r'[#*]', '', line).lower().strip()
            if lower.startswith('ingredient') or lower.startswith('note') or lower.startswith('tip'):
                break
            clean_line = line.strip()
            if clean_line:
                instructions_lines.append(clean_line)

    instructions_text = '\n'.join(instructions_lines).strip()

    return {
        'name': name,
        'prep_time': prep_time,
        'cook_time': cook_time,
        'cook_temp': cook_temp,
        'servings': servings,
        'diet_tags': '',
        'ingredients': ingredients,
        'instructions': instructions_text,
    }


def main():
    if len(sys.argv) < 2:
        print(json.dumps({"error": "Usage: extract_recipes.py <markdown_file>"}), flush=True)
        sys.exit(1)

    with open(sys.argv[1]) as f:
        markdown = f.read()

    recipes = parse_recipes(markdown)
    print(json.dumps(recipes, indent=2), flush=True)


if __name__ == '__main__':
    main()
