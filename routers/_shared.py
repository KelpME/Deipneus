"""Shared context for all Deipneus router submodules.

Populated by server.py at startup. Each router imports this
instead of expecting globals set from outside.
"""
from typing import Optional

# Populated by server.py
app = None
BASE_DIR = None
DB_PATH = None
VISION_QUEUE_DIR = None
get_db = None
run_knowledge_extraction = None

def inject(**kv):
    """Populate the shared context with values from server.py."""
    import sys
    g = sys.modules[__name__]
    for k, v in kv.items():
        setattr(g, k, v)
