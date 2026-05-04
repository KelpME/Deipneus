"""
Deipneus Knowledge Extractor & Composer
Extracts methodologies from book sections and recipes from the database,
then composes a structured knowledge base for the Deipneus AI persona.
"""

import sqlite3
import json
import re
from pathlib import Path
from datetime import datetime

DB_PATH = Path.home() / "Deipneus" / "deipneus.db"
DEIPNEUS_DIR = Path.home() / "Deipneus"
OUTPUT_DIR = DEIPNEUS_DIR / "references" / "knowledge"
METHODS_FILE = OUTPUT_DIR / "methodologies.json"
RECIPES_FILE = OUTPUT_DIR / "recipe_reference.json"
INVENTORY_FILE = OUTPUT_DIR / "inventory_reference.json"
KNOWLEDGE_FILE = OUTPUT_DIR / "persona_knowledge.md"


def ensure_dir():
    OUTPUT_DIR.mkdir(exist_ok=True)


def get_db():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def extract_methodologies(conn):
    """Extract qualitative methodologies, techniques, and principles from book sections."""
    cur = conn.cursor()
    cur.execute("SELECT id, name, content FROM book_sections ORDER BY id")
    sections = cur.fetchall()
    
    methodologies = {
        "book": "The Elements of Baking",
        "extracted_at": datetime.now().isoformat(),
        "total_sections": len(sections),
        "categories": {}
    }
    
    for section in sections:
        name = section["name"]
        content = section["content"]
        
        # Categorize section
        if "Basics" in name:
            category = "basics"
        elif "Science" in name:
            category = "ingredient_science"
        elif "Rules" == name.strip():
            category = "modification_rules"
        elif "Case Study" in name:
            category = "case_studies"
        elif "Gluten Free" in name:
            category = "gluten_free"
        elif "Dairy Free" in name:
            category = "dairy_free"
        elif "Egg Free" in name:
            category = "egg_free"
        elif "Vegan" in name:
            category = "vegan"
        else:
            category = "other"
        
        if category not in methodologies["categories"]:
            methodologies["categories"][category] = []
        
        # Extract key principles: numbered lists, bold concepts, rules
        principles = extract_principles(content, name)
        
        methodologies["categories"][category].append({
            "section_id": section["id"],
            "section_name": name,
            "principles": principles,
            "content_summary": summarize_content(content)
        })
    
    return methodologies


def extract_principles(content, section_name):
    """Extract structured principles from markdown content."""
    principles = []
    lines = content.split("\n")
    
    # Extract headers with their immediate content
    current_header = None
    header_content = []
    
    for line in lines:
        # Detect headers
        if line.startswith("## ") or line.startswith("# "):
            if current_header and header_content:
                text = "\n".join(header_content).strip()
                if text:
                    principles.append({
                        "heading": current_header,
                        "content": compress_text(text, 500)
                    })
            current_header = re.sub(r'^#+\s*', '', line).strip()
            header_content = []
        else:
            header_content.append(line)
    
    # Capture last section
    if current_header and header_content:
        text = "\n".join(header_content).strip()
        if text:
            principles.append({
                "heading": current_header,
                "content": compress_text(text, 500)
            })
    
    # Extract bold inline concepts (key definitions)
    bold_pattern = r'\*\*(.+?)\*\*\s*(.+?)(?=\*{2}|$)'
    for match in re.finditer(bold_pattern, content, re.DOTALL):
        term = match.group(1).strip()
        definition = match.group(2).strip()
        if len(definition) > 10 and len(term) < 60:
            principles.append({
                "type": "definition",
                "term": term,
                "content": compress_text(definition, 300)
            })
    
    # Extract numbered lists (step-by-step methods)
    list_pattern = r'(\d+)\.\s*(.*?)(?=\d+\.|\n\n|$)'
    for match in re.finditer(list_pattern, content, re.DOTALL):
        step_num = int(match.group(1))
        step_text = match.group(2).strip()
        if step_text:
            principles.append({
                "type": "numbered_step",
                "step": step_num,
                "content": compress_text(step_text, 300)
            })
    
    return principles


def compress_text(text, max_len):
    """Compress text to max length, preserving word boundaries."""
    text = re.sub(r'\s+', ' ', text).strip()
    if len(text) > max_len:
        text = text[:max_len].rsplit(' ', 1)[0] + "..."
    return text


def summarize_content(content):
    """Create a high-level summary of a section's content."""
    # Count pages, recipes, key stats
    page_count = content.count("## Page")
    recipe_count = content.count("# ") - content.count("## ")  # rough
    char_count = len(content)
    
    return {
        "char_count": char_count,
        "estimated_pages": page_count,
    }


def extract_recipe_reference(conn):
    """Create concise recipe summaries for persona reference."""
    cur = conn.cursor()
    
    recipes = []
    cur.execute("""
        SELECT r.id, r.name, r.cook_time, r.cook_temp, r.servings, 
               r.prep_time, r.category, r.diet_tags
        FROM recipes r 
        ORDER BY r.name
    """)
    
    for r in cur.fetchall():
        # Get ingredients
        cur2 = conn.cursor()
        cur2.execute("""
            SELECT name, quantity, unit, optional
            FROM recipe_ingredients
            WHERE recipe_id = ?
            ORDER BY id
        """, (r["id"],))
        ingredients = cur2.fetchall()
        
        recipe_summary = {
            "id": r["id"],
            "name": r["name"],
            "prep_time": r["prep_time"],
            "cook_time": r["cook_time"],
            "cook_temp": r["cook_temp"],
            "servings": r["servings"],
            "category": r["category"],
            "diet_tags": r.get("diet_tags", "") if hasattr(r, "get") else (r["diet_tags"] if r["diet_tags"] else ""),
            "ingredient_count": len(ingredients),
            "key_ingredients": [ing["name"] for ing in ingredients[:8]],
        }
        recipes.append(recipe_summary)
    
    return {
        "total_recipes": len(recipes),
        "generated_at": datetime.now().isoformat(),
        "recipes": recipes
    }


def extract_inventory_reference(conn):
    """Extract food-relevant inventory items organized by location."""
    cur = conn.cursor()
    
    # Build parent lookup (tree structure)
    cur.execute("SELECT id, name, parent_id FROM items WHERE parent_id IS NULL")
    root_items = {r[0]: r[1] for r in cur.fetchall()}
    
    # Get all items with their parent chain
    cur.execute("SELECT id, name, parent_id, tags, quantity, scanned_name FROM items ORDER BY parent_id, name")
    all_items = cur.fetchall()
    
    # Group by top-level location (Freezer, Fridge, Pantry, etc.)
    locations = {}
    for item in all_items:
        item_id, name, parent_id, tags, quantity, scanned_name = item
        if item_id in root_items:
            # This is a root location like "Pantry", "Fridge", "Freezer"
            continue
        
        # Walk up to find the root location
        current_parent = parent_id
        root_name = None
        depth = 0
        path = [name]
        while current_parent and depth < 10:
            if current_parent in root_items:
                root_name = root_items[current_parent]
                break
            # Look up this parent's parent
            cur2 = conn.cursor()
            cur2.execute("SELECT parent_id, name FROM items WHERE id = ?", (current_parent,))
            row = cur2.fetchone()
            if row:
                path.append(row[1])
                current_parent = row[0]
            else:
                break
            depth += 1
        
        if not root_name:
            root_name = "Other"
        
        if root_name not in locations:
            locations[root_name] = []
        
        # Use scanned_name (vision output) if available, otherwise use normalized name
        display_name = scanned_name if scanned_name else name
        locations[root_name].append({
            "name": name,
            "display_name": display_name,
            "location_path": " > ".join(reversed(path)),
            "quantity": quantity,
            "tags": tags or "",
        })
    
    # Filter out non-food/tool items regardless of location
    tool_keywords = {
        "spatula", "whisk", "ladle", "tongs", "peeler", "zester", "grater",
        "scraper", "sifter", "strainer", "colander", "sieve", "masher",
        "cutter", "scissors", "shears", "thermometer", "timer",
        "scale", "ruler", "mat", "parchment", "foil", "wrap",
        "bowl", "whisk", "mixer", "processor", "blender", "opener",
        "pan", "skillet", "sheet", "tin", "mold", "mould",
        "brush", "sponge", "towel", "cloth", "oven mitt",
        "kitchenaid", "cuisinart", "oxo", "microplane",
    }

    # Filter to only food-related locations
    food_keywords = {"fridge", "freezer", "pantry", "kitchen", "shelf", "cabinet"}
    food_locations = {}
    for location, items in locations.items():
        if any(kw in location.lower() for kw in food_keywords):
            # Exclude tool/equipment items — Deipneus only needs food inventory
            food_items = [
                item for item in items
                if not any(kw in item["name"].lower() for kw in tool_keywords)
            ]
            if food_items:
                food_locations[location] = sorted(food_items, key=lambda x: x["name"])
    
    return {
        "generated_at": datetime.now().isoformat(),
        "total_food_locations": len(food_locations),
        "total_items": sum(len(v) for v in food_locations.values()),
        "locations": food_locations
    }



def compose_persona_knowledge(methodologies, recipe_ref, inventory_ref):
    """Compose a markdown knowledge file for the persona."""
    lines = []
    lines.append("# Deipneus — Baking Science Knowledge Base")
    lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"Source: The Elements of Baking ({methodologies['total_sections']} sections)")
    lines.append(f"Recipes: {recipe_ref['total_recipes']} total")
    lines.append(f"Inventory: {inventory_ref['total_items']} items across {inventory_ref['total_food_locations']} locations")
    lines.append("")
    
    # Methodology Summaries
    lines.append("## Core Methodologies")
    lines.append("")
    
    for category, sections in methodologies.get("categories", {}).items():
        lines.append(f"### {category.replace('_', ' ').title()}")
        lines.append("")
        for section in sections:
            lines.append(f"#### {section['section_name']}")
            lines.append("")
            for p in section["principles"][:20]:  # limit per section
                if p.get("type") == "definition":
                    lines.append(f"- **{p['term']}**: {p['content']}")
                elif p.get("type") == "numbered_step":
                    lines.append(f"  {p['step']}. {p['content']}")
                else:
                    heading = p.get("heading", "")
                    content = p.get("content", "")
                    if heading and not heading.startswith("Page"):
                        lines.append(f"**{heading}**: {content}")
                    elif content:
                        lines.append(f"- {content}")
            lines.append("")
    
    # Quick Reference: Modification Rules
    lines.append("## Quick Reference: Modification Rules Summary")
    lines.append("")
    lines.append("| Bake Type | Egg-Free Swap | Vegan Swap | Notes |")
    lines.append("|-----------|--------------|------------|--------|")
    
    # Load conversion_rules.json for quantitative data
    try:
        rules_path = DEIPNEUS_DIR / "references" / "conversion-rules" / "conversion_rules.json"
        with open(rules_path) as f:
            rules = json.load(f)
        for key, rule in rules.items():
            if not isinstance(rule, dict):
                continue  # skip metadata keys like _schema_version
            applies = ", ".join(rule.get("applies_to", [])[:3])
            egg_free = rule.get("egg_free_per_egg", {})
            vegan = rule.get("vegan_per_egg", {})
            egg_str = "; ".join([f"{v} {k}" for k, v in egg_free.items()]) if egg_free else "—"
            vegan_str = "; ".join([f"{v} {k}" for k, v in vegan.items()]) if vegan else "—"
            lines.append(f"| {applies} | {egg_str} | {vegan_str} | |")
    except FileNotFoundError:
        lines.append("*No quantitative rules loaded.*")
    
    lines.append("")
    lines.append("## Recipe Index")
    lines.append("")
    for recipe in recipe_ref["recipes"][:50]:  # limit for context
        lines.append(f"- **{recipe['name']}** — {recipe['cook_time'] or 'N/A'} | {recipe['cook_temp'] or 'N/A'} | {recipe['ingredient_count']} ingredients")
    lines.append("")
    lines.append("## Inventory — What's On Hand")
    lines.append("")
    locations = inventory_ref.get("locations", {})
    for loc_name in sorted(locations.keys()):
        items = locations[loc_name]
        lines.append(f"### {loc_name}")
        lines.append("")
        for item in items:
            qty_str = f" × {item['quantity']}" if item['quantity'] and item['quantity'] > 1 else ""
            lines.append(f"- {item['display_name']}{qty_str}")
        lines.append("")
    
    return "\n".join(lines)


def main():
    ensure_dir()
    conn = get_db()
    
    print("Extracting methodologies from book sections...")
    methodologies = extract_methodologies(conn)
    
    print(f"  Found {methodologies['total_sections']} sections")
    for cat, sections in methodologies["categories"].items():
        principle_count = sum(len(s["principles"]) for s in sections)
        print(f"  ├ {cat}: {len(sections)} sections, {principle_count} principles")
    
    with open(METHODS_FILE, "w") as f:
        json.dump(methodologies, f, indent=2, ensure_ascii=False)
    print(f"  Saved: {METHODS_FILE}")
    
    print("\nExtracting recipe reference...")
    recipe_ref = extract_recipe_reference(conn)
    print(f"  Found {recipe_ref['total_recipes']} recipes")
    
    with open(RECIPES_FILE, "w") as f:
        json.dump(recipe_ref, f, indent=2)
    print(f"  Saved: {RECIPES_FILE}")
    
    print("Extracting inventory reference...")
    inventory_ref = extract_inventory_reference(conn)
    print(f"  Found {inventory_ref['total_items']} items across {inventory_ref['total_food_locations']} locations")
    
    with open(INVENTORY_FILE, "w") as f:
        json.dump(inventory_ref, f, indent=2, ensure_ascii=False)
    print(f"  Saved: {INVENTORY_FILE}")
    
    print("\nComposing persona knowledge base...")
    knowledge_md = compose_persona_knowledge(methodologies, recipe_ref, inventory_ref)
    
    with open(KNOWLEDGE_FILE, "w") as f:
        f.write(knowledge_md)
    print(f"  Saved: {KNOWLEDGE_FILE} ({len(knowledge_md)} chars)")
    
    conn.close()
    print("\nDone!")


if __name__ == "__main__":
    main()
