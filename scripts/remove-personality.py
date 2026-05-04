#!/usr/bin/env python3
"""Remove Deipneus personality from Hermes config.yaml."""
from pathlib import Path

HERMES_CONFIG = Path.home() / ".hermes" / "config.yaml"

if not HERMES_CONFIG.exists():
    print("  Hermes config not found — skipping.")
    exit(0)

import yaml

with open(HERMES_CONFIG) as f:
    cfg = yaml.safe_load(f) or {}

if "agent" in cfg and "personalities" in cfg["agent"]:
    if "deipneus" in cfg["agent"]["personalities"]:
        del cfg["agent"]["personalities"]["deipneus"]
        if not cfg["agent"]["personalities"]:
            del cfg["agent"]["personalities"]
        with open(HERMES_CONFIG, "w") as f:
            yaml.dump(cfg, f, default_flow_style=False, sort_keys=False, width=200)
        print("  Personality 'deipneus' removed from config.yaml")
    else:
        print("  No deipneus personality in config — nothing to remove.")
else:
    print("  No personalities section in config — nothing to remove.")
