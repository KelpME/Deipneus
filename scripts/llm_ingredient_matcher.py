#!/usr/bin/env python3
"""Batch-match recipe ingredients to inventory items via LLM.

Called by the Deipneus server as a subprocess. Takes a list of unmatched
ingredients and a list of inventory items. Asks Hermes to resolve matches.

Must run in the hermes venv.

Input (stdin JSON):
{
  "ingredients": ["large eggs, beaten", "unsalted butter, softened"],
  "inventory": ["eggs", "flour", "butter", "sugar"]
}

Output (stdout JSON):
{
  "matches": [
    {"ingredient": "large eggs, beaten", "item_name": "eggs", "reasoning": "..."},
    {"ingredient": "unsalted butter, softened", "item_name": "butter", "reasoning": "..."}
  ]
}
"""
import sys
import json

sys.path.insert(0, "/home/mee/.hermes/hermes-agent")

SYSTEM_PROMPT = """You are a recipe ingredient matcher. Given recipe ingredients and inventory items, find the best match for each ingredient.

RULES:
- Match ONLY if the ingredient and inventory item are the SAME thing.
- Different types of the same category are NOT matches:
  - "bread flour" ≠ "all-purpose flour" ≠ "cake flour" ≠ "self-raising flour"
  - "brown sugar" ≠ "white sugar" ≠ "caster sugar" ≠ "powdered sugar"
  - "unsalted butter" ≠ "salted butter" (but "butter" matches either)
- Ignore prep instructions, quantities, and size descriptors (e.g., "large eggs, beaten" → "eggs")
- "butter" matches "unsalted butter" or "salted butter" (general matches specific)
- "flour" matches "all-purpose flour" or "plain flour" (general matches specific)
- If no inventory item is a true match, don't match it.
- Be conservative — when in doubt, don't match.

Return ONLY valid JSON, no other text:
{"matches": [{"ingredient": "...", "item_name": "exact inventory item name or null", "reasoning": "..."}, ...]}"""


def main():
    data = json.loads(sys.stdin.read())
    ingredients = data["ingredients"]
    inventory = data["inventory"]

    inventory_list = "\n".join(f"- {name}" for name in inventory)
    ingredients_list = "\n".join(f"- {ing}" for ing in ingredients)

    user_msg = f"""Recipe ingredients to match:
{ingredients_list}

Inventory items:
{inventory_list}

Find the best match for each ingredient."""

    try:
        from agent.auxiliary_client import call_llm

        response = call_llm(
            task="ingredient_match",
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_msg},
            ],
            temperature=0.0,
            max_tokens=500,
            timeout=30,
        )

        text = response.choices[0].message.content.strip()

        # Extract JSON from response (handle markdown code blocks)
        if "```" in text:
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
            text = text.strip()

        result = json.loads(text)
        # Validate structure
        if "matches" not in result:
            result = {"matches": []}
        print(json.dumps(result))

    except Exception as e:
        print(json.dumps({"matches": [], "error": str(e)}))


if __name__ == "__main__":
    main()
