#!/usr/bin/env python3
"""
Normalize scanned ingredient names by stripping brands, packaging, and modifiers.

Usage:
    python normalize.py "Bob's Red Mill Active Dry Yeast"
    python normalize.py --batch item1 "item 2" "item 3"

Import:
    from normalize import normalize_ingredient
"""

import json
import os
import re
import sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES_PATH = os.path.join(SKILL_DIR, "references", "brands.json")


def load_rules(path=None):
    """Load normalization rules from JSON. Cached in module scope."""
    global _rules_cache
    if "_rules_cache" not in globals() or path is not None:
        with open(path or RULES_PATH) as f:
            _rules_cache = json.load(f)
    return _rules_cache


def normalize_ingredient(raw, rules_path=None):
    """
    Normalize a scanned ingredient name.
    
    Args:
        raw: Original scanned name string
        rules_path: Optional path to custom brands.json
    
    Returns:
        Cleaned, lowercased name string
    """
    rules = load_rules(rules_path)
    brands = rules.get("brands", [])
    packaging = rules.get("packaging", [])
    modifiers = rules.get("modifiers", [])
    
    # Combine brands and modifiers for prefix stripping
    all_prefixes = brands + modifiers
    
    name = raw.strip()
    
    # Strip prefixes (brands + modifiers) from the start
    # Loop until stable to handle cascading like "Organic Mamma Chia..."
    changed = True
    while changed:
        changed = False
        for prefix in all_prefixes:
            pattern = re.compile("^" + re.escape(prefix) + r"\s+", re.IGNORECASE)
            new_name = pattern.sub("", name)
            if new_name != name:
                name = new_name
                changed = True
                break
    
    # Strip packaging from the end (word by word)
    words = name.split()
    while len(words) > 1:
        last = words[-1].lower().rstrip("s")
        if last in packaging:
            words.pop()
        else:
            break
    name = " ".join(words).strip()
    
    # Collapse repeated words: "Chia Chia" -> "Chia"
    name = re.sub(r"\b(\w+)\s+\1\b", r"\1", name, flags=re.IGNORECASE)
    
    # Lowercase and clean whitespace
    result = name.lower().replace("  ", " ").strip()
    return result or raw.lower().strip()


def main():
    if len(sys.argv) < 2:
        print("Usage: normalize.py <ingredient name> [more names...]")
        print("       normalize.py --batch name1 name2 name3")
        sys.exit(1)
    
    args = sys.argv[1:]
    for name in args:
        print(normalize_ingredient(name))


if __name__ == "__main__":
    main()
