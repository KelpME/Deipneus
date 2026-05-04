---
name: Deipneus-ingredient-normalizer
description: Normalize scanned ingredient names by stripping brand names, packaging descriptors, and modifiers. Configurable via JSON rules file. Used by Deipneus pantry scanning.
category: edge-computing
---

# Ingredient Normalizer

Strips brand names, packaging words, and organic/premium modifiers from scanned ingredient names to produce clean, matchable names for recipe matching.

## Structure

- `scripts/normalize.py` — Main normalization script (importable or CLI)
- `references/brands.json` — Configurable lists of brands, packaging, and modifiers

## Usage

### CLI
```bash
python scripts/normalize.py "Bob's Red Mill Active Dry Yeast"
```

### Python import
```python
from normalize import normalize_ingredient
result = normalize_ingredient("Trader Joe's Minced Garlic")
```

## Updating the Brand List

Edit `references/brands.json` to add or remove brands, packaging terms, or modifiers.
The JSON has three arrays:

- `brands` — Company/product brands to strip (e.g. "Bob's Red Mill", "Kirkland")
- `packaging` — Container words to strip from the end (e.g. "jar", "can", "package")
- `modifiers` — Descriptive prefixes to strip (e.g. "organic", "super-fine", "stone ground")

No restart needed — the script reads the JSON fresh each call.

## Rules

1. Strip brands and modifiers from the start of the name in a loop (each pass re-checks prefixes for cascading — e.g. "Organic Mamma Chia" strips "organic" first pass, then "mamma chia" second pass)
2. Strip packaging words from the end
3. Collapse repeated words like "Chia Chia" into "chia"
4. Lowercase, clean whitespace, clean apostrophes
5. Return original lowercased if nothing was stripped (safe fallback)
