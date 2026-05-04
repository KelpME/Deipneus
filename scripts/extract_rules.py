"""
Rule Extractor — LLM-driven extraction of quantitative diet conversion rules
from synthesized book sections. Writes conversion_rules_overrides.json which
deep-merges with conversion_rules.json at runtime.

Called automatically by run_knowledge_extraction() in server.py after
book section synthesis or recipe updates.
"""

import sqlite3
import json
import sys
from pathlib import Path
from datetime import datetime

DB_PATH = Path.home() / "Deipneus" / "deipneus.db"
DEIPNEUS_DIR = Path.home() / "Deipneus"
RULES_DIR = DEIPNEUS_DIR / "references" / "conversion-rules"
RULES_FILE = RULES_DIR / "conversion_rules_overrides.json"
LLM_URL = None  # Deprecated — extraction done by Hermes agent

# System prompt preserved for reference — actual extraction done by Hermes agent
# See ~/Deipneus/README.md and skill deipneus-rule-extractor

def extract_book_sections(conn):
    """Read all synthesized book sections from the database."""
    cur = conn.cursor()
    cur.execute("SELECT id, name, content FROM book_sections ORDER BY id")
    sections = cur.fetchall()
    
    # Filter to sections that contain conversion-relevant content
    relevant_keywords = [
        "gluten-free", "dairy-free", "egg-free", "vegan",
        "substitute", "replacement", "conversion", "adaptation",
        "xanthan", "psyllium", "binder",
        "baking powder", "bicarbonate", "vinegar",
        "per egg removed", "per cup of flour", "per 120g",
        "melted butter", "wet ingredients", "dry ingredients",
        "moisture absorption", "fat response", "fat tolerance"
    ]
    
    relevant = []
    for section in sections:
        content = section["content"]
        if any(kw in content.lower() for kw in relevant_keywords):
            relevant.append({
                "id": section["id"],
                "name": section["name"],
                "content": content
            })
    
    return relevant


def stage_rule_paragraphs(sections):
    """Extract rule-relevant paragraphs and save to staging file for LLM processing.
    
    This two-step approach avoids coupling the extraction to any specific LLM endpoint.
    1. Filter book text down to quantitative rule passages (~10-20K chars)
    2. Save to rules_staging.json 
    3. The Hermes agent (running as Deipneus) processes this file and writes overrides
    
    Called automatically by run_knowledge_extraction() after book section synthesis.
    """
    import re
    
    # Rule-indicator patterns for filtering paragraphs
    rule_indicators = [
        r'(?:per\s+(?:egg|cup|\d+g))',
        r'(?:\d+(?:\.\d+)?\s*(?:g|ml|tsp|tbsp|cup|oz|°C|°F|minutes?|mins?))',
        r'(?:multiply|reduce|increase|decrease|add|replace|substitute)\s+(?:the\s+)?(?:amount|weight|quantity|flour|butter|milk)',
        r'(?:xanthan.*(?:teaspoon|tsp|gram|per))',
        r'(?:psyllium.*(?:teaspoon|tsp|gram|per|husk))',
        r'(?:baking powder.*(?:teaspoon|tsp|per|egg))',
        r'(?:vinegar.*(?:teaspoon|tsp|per|egg))',
        r'(?:add\s+\d+\s*(?:g|teaspoon|tablespoon)\s+(?:of\s+)?(?:flour|milk))',
        r'(?:equal weight|equal volume|1:1\ssubstitut)',
        r'(?:%|percent)\s*(?:of\s+)?(?:butter|flour)',
        r'(?:multiply.*by\s+\d)',
    ]
    
    combined_re = re.compile('|'.join(rule_indicators), re.IGNORECASE)
    
    staging_data = []
    for section in sections:
        name = section["name"]
        content = section["content"]
        
        # Always include section header
        filtered = [{"_section": name, "_header": True}]
        
        # Split into paragraphs, keep only rule-relevant ones
        paragraphs = re.split(r'\n\n+', content)
        for para in paragraphs:
            para = para.strip()
            if len(para) < 20:
                continue
            if combined_re.search(para):
                filtered.append({"_section": name, "content": para})
        
        if len(filtered) > 1:  # Has more than just the header
            staging_data.append({
                "section_name": name,
                "rule_paragraphs": [p["content"] for p in filtered if "content" in p]
            })
    
    staging_path = RULES_DIR / "rules_staging.json"
    with open(staging_path, "w") as f:
        json.dump({
            "generated_at": datetime.now().isoformat(),
            "total_sections": len(staging_data),
            "sections": staging_data
        }, f, indent=2, ensure_ascii=False)
    
    total_paragraphs = sum(len(s["rule_paragraphs"]) for s in staging_data)
    print(f"  Saved {staging_path} ({total_paragraphs} rule paragraphs from {len(staging_data)} sections)")
    
    # Also write the existing overrides so the Hermes agent can see the target schema
    schema_path = RULES_DIR / "conversion_rules.json"
    if schema_path.exists():
        try:
            with open(schema_path) as f:
                schema = json.load(f)
            schema_output_path = RULES_DIR / "rules_schema.json"
            with open(schema_output_path, "w") as f:
                json.dump(schema, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"  Warning: Could not write schema for agent: {e}")
    
    return staging_data


def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge override into base. Lists are replaced."""
    for key, val in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(val, dict):
            _deep_merge(base[key], val)
        else:
            base[key] = val
    return base


def main():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    
    print("Extracting diet conversion rules via LLM...")
    sections = extract_book_sections(conn)
    
    if not sections:
        print("  No relevant book sections found.")
        conn.close()
        return
    
    print(f"  Found {len(sections)} relevant sections")
    
    staging = stage_rule_paragraphs(sections)
    if staging:
        print(f"  Staging complete. {sum(len(s['rule_paragraphs']) for s in staging)} rule paragraphs written.")
    else:
        print("  Staging produced no results.")
    
    conn.close()


if __name__ == "__main__":
    main()
