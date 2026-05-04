#!/usr/bin/env python3
"""Install the Deipneus personality as a toggleable preset in Hermes Agent config.

Reads the full personality string from ~/Deipneus/references/PERSONALITY.md
and injects it as agent.personalities.deipneus in config.yaml.

When ~/Deipneus/references/knowledge/persona_knowledge.md exists, its content is
appended under a "## Baking Knowledge Base (from scanned books)" heading.

Usage:
    python setup_personality.py [--dry-run] [--force]

Flags:
    --dry-run   Show what would change without modifying anything
    --force     Overwrite existing personality without prompting
"""
import sys
import yaml
import argparse
from pathlib import Path

HERMES_HOME = Path.home() / ".hermes"
DEIPNEUS_DIR = Path.home() / "Deipneus"
CONFIG_PATH = HERMES_HOME / "config.yaml"
PERSONALITY_FILE = DEIPNEUS_DIR / "references" / "PERSONALITY.md"
KNOWLEDGE_FILE = DEIPNEUS_DIR / "references" / "knowledge" / "persona_knowledge.md"


def build_personality():
    """Return the full personality string from PERSONALITY.md, including knowledge if available."""
    if not PERSONALITY_FILE.exists():
        print(f"Error: Personality file not found at {PERSONALITY_FILE}")
        print("Run this from the Deipneus project directory, or ensure references/PERSONALITY.md exists.")
        sys.exit(1)

    personality = PERSONALITY_FILE.read_text(encoding="utf-8").strip()

    if KNOWLEDGE_FILE.exists():
        knowledge = KNOWLEDGE_FILE.read_text(encoding="utf-8")
        if knowledge.strip():
            personality += "\n\n## Baking Knowledge Base (from scanned books)\n\n" + knowledge

    return personality


def main():
    parser = argparse.ArgumentParser(
        description="Install Deipneus personality into Hermes Agent config"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Show changes without applying",
    )
    parser.add_argument(
        "--force", action="store_true",
        help="Overwrite existing personality without prompting",
    )
    args = parser.parse_args()

    personality = build_personality()
    has_knowledge = "\n## Baking Knowledge Base" in personality

    config = {}
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, "r") as f:
            config = yaml.safe_load(f) or {}

    if "agent" not in config:
        config["agent"] = {}
    if "personalities" not in config["agent"]:
        config["agent"]["personalities"] = {}

    existing = config["agent"]["personalities"].get("deipneus", "")
    if existing == personality:
        print("deipneus personality is already up to date.")
        if has_knowledge:
            print("Knowledge base is included.")
        else:
            print("No knowledge base file found (base personality only).")
        return

    if existing and existing != personality and not args.force:
        print("deipneus personality exists with different content.")
        print("To update it, run with --force")
        print("\n=== Current ===")
        print(existing[:200] + "...")
        print("\n=== Would replace with ===")
        print(personality[:200] + "...")
        return

    if args.dry_run:
        print("--- Dry run (no changes) ---")
        print(f"Would {'update' if existing else 'add'} agent.personalities: deipneus")
        print(f"  -> {personality[:200]}...")
        if has_knowledge:
            print("  [Knowledge base from scanned books will be included]")
        else:
            print("  [No knowledge base file found — personality file only]")
        return

    config["agent"]["personalities"]["deipneus"] = personality

    with open(CONFIG_PATH, "w") as f:
        yaml.dump(config, f, default_flow_style=False, sort_keys=False, width=200)

    print("Installed deipneus personality from references/PERSONALITY.md.")
    if has_knowledge:
        print("Knowledge base from scanned books is included.")
    else:
        print("No knowledge base file found (base personality only).")
    print("Use '/personality deipneus' in Hermes to toggle it on.")
    print("Use '/personality default' or any other preset to switch back.")


if __name__ == "__main__":
    main()
