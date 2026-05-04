#!/usr/bin/env python3
"""Extract recipes from book section markdown using LLM.

Reads markdown, asks an LLM to parse it into structured JSON, returns the result.
Called directly by the FastAPI server or from CLI.

Usage:
    parse_recipe.py < markdown.md
    parse_recipe.py --section-id 27
"""
import json, sqlite3, sys, os, re
from typing import Optional

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "deipneus.db")


def _get_openrouter_key() -> str:
    """Get OpenRouter API key from config or env."""
    env_key = os.environ.get("OPENROUTER_API_KEY", "")
    if env_key:
        return env_key

    config_path = os.path.expanduser("~/.hermes/config.yaml")
    if not os.path.exists(config_path):
        return ""

    try:
        import yaml
        with open(config_path) as f:
            cfg = yaml.safe_load(f)
        providers = cfg.get("providers", {})
        or_section = providers.get("openrouter", {})
        if isinstance(or_section, dict):
            return or_section.get("api_key", "")
    except Exception:
        pass
    return ""


def _extract_via_llm(markdown: str) -> list:
    """Send markdown to LLM, get back structured recipe list."""
    import urllib.request, urllib.error

    api_key = _get_openrouter_key()
    if not api_key:
        raise RuntimeError("No OpenRouter API key found. Set OPENROUTER_API_KEY env var or configure in ~/.hermes/config.yaml")

    prompt = f"""Extract ALL recipes from the following markdown text. Return ONLY a valid JSON array.

Each recipe object must have these exact fields:
- name (string): recipe name, clean
- prep_time (string): e.g. "5 min" or "" if not found
- cook_time (string): e.g. "1 hour" or "" if not found
- cook_temp (string): e.g. "350\u00b0F" or "180\u00b0C" or "" if not found
- servings (string): e.g. "1 loaf" or "" if not found
- diet_tags (string): blank for regular, or comma-sep: "gluten-free,dairy-free,egg-free,vegan"
- ingredients (array): each with {{ "name": "ingredient", "quantity": "1/2", "unit": "cup" }}
- instructions (string): full method text, clean

Rules:
1. Strip OCR artifacts like [Illustration of X], [Drawing...], ~~strikethrough~~
2. Split quantities and units: "1/3 cup melted butter" -> quantity="1/3", unit="cup", name="melted butter"
3. If there's no unit (e.g. "3 ripe bananas"), leave unit empty
4. Remove footnote refs like [1] from ingredient names
5. Preserve fractions as written (1/2, 1/3, 150g, etc.)
6. Clean instruction text into readable sentences

Markdown to parse:
---
{markdown}
---"""

    url = "https://openrouter.ai/api/v1/chat/completions"
    body = json.dumps({
        "model": "qwen/qwen3.6-plus",
        "messages": [
            {"role": "system", "content": "You are a recipe parser. Output ONLY valid JSON. No markdown fences, no explanation."},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.0,
        "response_format": {"type": "json_object"}
    }).encode()

    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", f"Bearer {api_key}")

    with urllib.request.urlopen(req, timeout=120) as resp:
        result = json.loads(resp.read())

    content = result["choices"][0]["message"]["content"].strip()

    # Strip code fences if present
    content = re.sub(r'^```(?:json)?\s*\n', '', content)
    content = re.sub(r'\s*```\s*$', '', content)

    recipes = json.loads(content)
    if isinstance(recipes, dict):
        recipes = [recipes]
    return recipes


def parse_recipe_from_file(filepath: str) -> list:
    """Extract recipes from a markdown file."""
    with open(filepath) as f:
        markdown = f.read()
    return _extract_via_llm(markdown)


def parse_recipe_from_db(section_id: int) -> list:
    """Extract recipes from a book_sections record."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT content FROM book_sections WHERE id = ?", (section_id,)).fetchone()
    conn.close()
    if not row or not row["content"]:
        return []
    return _extract_via_llm(row["content"])


def parse_recipe_from_markdown(markdown: str) -> list:
    """Extract recipes from raw markdown string."""
    return _extract_via_llm(markdown)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        if sys.argv[1].startswith("--section-id"):
            sid = int(sys.argv[2]) if len(sys.argv) > 2 else None
            if not sid:
                print("Usage: parse_recipe.py --section-id <id>")
                sys.exit(1)
            recipes = parse_recipe_from_db(sid)
        else:
            recipes = parse_recipe_from_file(sys.argv[1])
    else:
        recipes = parse_recipe_from_markdown(sys.stdin.read())

    print(json.dumps(recipes, indent=2))
