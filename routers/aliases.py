from ._db import get_db
from . import _db
from typing import Optional
from fastapi import APIRouter, HTTPException
from .models import AliasIn, AliasUpdate

router = APIRouter()

"""Ingredient alias management for recipe-inventory matching."""

# ── Ingredient Alias Routes ──────────────────────────────────────────────────

@router.post("/api/aliases")
def add_alias(alias: AliasIn):
    """Map an ingredient name to an inventory item for 'what can I make' matching."""
    with get_db() as conn:
        item = conn.execute("SELECT id FROM items WHERE id = ?", (alias.item_id,)).fetchone()
        if not item:
            raise HTTPException(404, "Inventory item not found")
        conn.execute(
            "INSERT INTO ingredient_aliases (alias, item_id) VALUES (?, ?)",
            (alias.alias.lower(), alias.item_id)
        )
    return {"message": "Alias created"}


@router.get("/api/aliases")
def list_aliases(item_id: Optional[int] = None):
    """List ingredient aliases, optionally filtered by inventory item."""
    with get_db() as conn:
        if item_id:
            rows = conn.execute(
                "SELECT ia.*, i.name as item_name FROM ingredient_aliases ia JOIN items i ON i.id = ia.item_id WHERE ia.item_id = ? ORDER BY ia.alias",
                (item_id,)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT ia.*, i.name as item_name FROM ingredient_aliases ia JOIN items i ON i.id = ia.item_id ORDER BY ia.alias"
            ).fetchall()
    return {"aliases": [{"id": r["id"], "alias": r["alias"], "item_id": r["item_id"], "item_name": r["item_name"]} for r in rows]}


@router.delete("/api/aliases/{alias_id}")
def delete_alias(alias_id: int):
    """Remove an ingredient alias."""
    with get_db() as conn:
        existing = conn.execute("SELECT id FROM ingredient_aliases WHERE id = ?", (alias_id,)).fetchone()
        if not existing:
            raise HTTPException(404, "Alias not found")
        conn.execute("DELETE FROM ingredient_aliases WHERE id = ?", (alias_id,))
    return {"message": "Alias deleted"}


# ── Ingredient Alias API ────────────────────────────────────────────────────

@router.get("/api/aliases")
def list_aliases(item_id: Optional[int] = None):
    """List all ingredient aliases, optionally filtered by item_id."""
    with get_db() as conn:
        if item_id is not None:
            rows = conn.execute(
                "SELECT a.id, a.alias, a.item_id, i.name as item_name FROM ingredient_aliases a "
                "JOIN items i ON i.id = a.item_id WHERE a.item_id = ? ORDER BY a.alias COLLATE NOCASE",
                (item_id,)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT a.id, a.alias, a.item_id, i.name as item_name FROM ingredient_aliases a "
                "JOIN items i ON i.id = a.item_id ORDER BY a.alias COLLATE NOCASE"
            ).fetchall()
        return {"aliases": [dict(r) for r in rows]}

@router.post("/api/aliases", status_code=201)
def create_alias(alias: AliasIn):
    """Create an ingredient alias mapping (e.g. 'flour' → item #42)."""
    with get_db() as conn:
        item = conn.execute("SELECT id FROM items WHERE id = ?", (alias.item_id,)).fetchone()
        if not item:
            raise HTTPException(404, "Item not found")
        cur = conn.execute(
            "INSERT INTO ingredient_aliases (alias, item_id) VALUES (?, ?)",
            (alias.alias.lower().strip(), alias.item_id)
        )
        return {"id": cur.lastrowid, "message": "Alias created"}

@router.delete("/api/aliases/{alias_id}")
def delete_alias(alias_id: int):
    """Delete an ingredient alias."""
    with get_db() as conn:
        result = conn.execute("DELETE FROM ingredient_aliases WHERE id = ?", (alias_id,))
        if result.rowcount == 0:
            raise HTTPException(404, "Alias not found")
    return {"message": "Alias deleted"}
