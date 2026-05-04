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

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_DIR = os.path.join(PROJECT_DIR, "skills", "ingredient-normalizer")
RULES_PATH = os.path.join(SKILL_DIR, "references", "brands.json")


def load_rules(path=None):
    """Load normalization rules from JSON. Falls back to minimal defaults if file missing."""
    global _rules_cache
    if "_rules_cache" not in globals() or path is not None:
        src_path = path or RULES_PATH
        if os.path.exists(src_path):
            with open(src_path) as f:
                _rules_cache = json.load(f)
        else:
            _rules_cache = {
                "brands": [],
                "packaging": ["jar", "bottle", "can", "bag", "box", "tub", "packet", "tin", "container"],
                "modifiers": ["organic", "natural", "fresh"]
            }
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


def save_rules(rules, path=None):
    """Write normalization rules back to brands.json."""
    save_path = path or RULES_PATH
    os.makedirs(os.path.dirname(save_path), exist_ok=True)
    with open(save_path, "w") as f:
        json.dump(rules, f, indent=2)


def discover_brands(all_item_names, rules_path=None):
    """Discover candidate brands by finding common prefixes across inventory items.
    
    A candidate brand is a prefix (1-3 words) that appears as a prefix on
    at least 2 items with different product suffixes. This filters out
    things like product-specific adjectives that only appear on one item.
    
    Args:
        all_item_names: list of raw inventory item name strings
        rules_path: optional path to brands.json (for reading existing brands)
    
    Returns:
        list of candidate brand strings not already in the rules
    """
    rules = load_rules(rules_path)
    existing_brands = {b.lower() for b in rules.get("brands", [])}
    existing_modifiers = rules.get("modifiers", [])
    packaging = rules.get("packaging", [])
    known = existing_brands | {m.lower() for m in existing_modifiers}
    
    # Strip known modifiers and packaging from each item
    from collections import defaultdict
    import re
    
    cleaned_items = []
    for raw_name in all_item_names:
        words = raw_name.strip().split()
        # Strip packaging from end
        while len(words) > 1 and words[-1].lower().rstrip("s") in packaging:
            words.pop()
        # Strip known modifiers from start
        prefix_stripped = list(words)
        changed = True
        while changed:
            changed = False
            for mod in existing_modifiers:
                mod_words = mod.split()
                if prefix_stripped[:len(mod_words)] == mod_words:
                    prefix_stripped = prefix_stripped[len(mod_words):]
                    changed = True
                    break
        if len(prefix_stripped) >= 3:  # need at least 1 brand word + 1 product word
            cleaned_items.append(" ".join(prefix_stripped))
    
    # Find common prefixes (1-3 words) across cleaned items
    prefix_groups = defaultdict(set)  # prefix -> set of (full_item, suffix)
    max_prefix_words = 3
    min_prefix_words = 1
    
    for item in cleaned_items:
        words = item.split()
        for plen in range(min_prefix_words, min(max_prefix_words + 1, len(words))):
            prefix = " ".join(words[:plen]).lower()
            suffix = " ".join(words[plen:])
            if not suffix or suffix in known:
                continue
            prefix_groups[prefix].add((item, suffix))
    
    # A brand prefix must cover 2+ items with DIFFERENT suffixes
    candidates = []
    for prefix, items in prefix_groups.items():
        if prefix in known:
            continue
        # Get unique suffixes
        suffixes = {suffix for _, suffix in items}
        if len(suffixes) >= 2:
            candidates.append(prefix)
    
    # De-duplicate: if "bob's red mill" covers suffixes {X, Y} and "bob's" covers
    # the same set, keep only the longest prefix. Short prefix is only kept if
    # it covers suffixes that the longer prefix does NOT.
    candidates = _deduplicate_prefixes_v2(candidates, prefix_groups)
    
    return [c for c in candidates if c.lower() not in known]


def _deduplicate_prefixes_v2(candidates, prefix_groups):
    """Keep only the longest prefix that refers to the same underlying products.
    
    If 'bobs red mill' covers {almond flour, yeast, oats} and 'bobs' covers
    suffixes starting with 'Red Mill almond flour', 'Red Mill yeast', etc.,
    recognize these are the same products and keep only the longest match.
    """
    # For each candidate, compute its "core products" — the suffix after stripping
    # any overlapping longer prefixes from the suffix.
    
    # First pass: identify which longer prefixes' suffixes are embedded in shorter prefix entries
    final = []
    for prefix in sorted(candidates, key=lambda p: (-len(p), p)):
        # Get the suffixes from the longest prefix first
        suffixes = {s for _, s in prefix_groups[prefix]}
        # Normalize: split suffixes into words
        suffix_words = []
        for s in suffixes:
            suffix_words.extend(s.split())
        
        # Check if this prefix is fully subsumed by an already-kept longer prefix
        subsumed = False
        for kept in final:
            if prefix in kept:  # shorter prefix is prefix of kept
                # Check if the kept prefix's suffixes appear within this prefix's suffixes
                kept_suffixes = {s for _, s in prefix_groups[kept]}
                # If every kept suffix appears as a suffix within one of this prefix's suffixes,
                # the shorter one is subsumed
                all_covered = True
                for ks in kept_suffixes:
                    found = False
                    for ss in suffixes:
                        if ks in ss or ss in ks:
                            found = True
                            break
                    if not found:
                        all_covered = False
                        break
                if all_covered:
                    subsumed = True
                    break
        if not subsumed:
            final.append(prefix)
    
    # Second pass: remove any prefixes in final that are substrings of longer ones
    # in final, where the product sets overlap significantly
    result = []
    for prefix in sorted(final, key=lambda p: (-len(p), p)):
        suffixes = {s for _, s in prefix_groups[prefix]}
        # Check if any kept longer prefix contains this one
        is_sub = False
        for kept in result:
            if prefix in kept:
                # This shorter prefix is contained in a longer kept one
                is_sub = True
                break
        if not is_sub:
            result.append(prefix)
    
    return sorted(result, key=lambda p: -len(prefix_groups[p]))


def auto_update_brands_from_inventory(all_item_names, rules_path=None):
    """Discover new brands from inventory items and append them to brands.json.
    
    Returns list of newly discovered brand strings.
    """
    new_brands = discover_brands(all_item_names, rules_path)
    if not new_brands:
        return []
    
    rules = load_rules(rules_path)
    existing = set(b.lower() for b in rules.get("brands", []))
    added = []
    for brand in new_brands:
        if brand.lower() not in existing:
            rules["brands"].append(brand)
            added.append(brand)
    
    if added:
        save_rules(rules, rules_path)
    
    return added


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
