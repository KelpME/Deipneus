from ._db import get_db
from . import _db
from typing import Optional
from fastapi import APIRouter, HTTPException, Request, UploadFile, File, Query
from .models import ItemCreate, ItemUpdate, ItemMove
from scripts.match_ingredients import auto_match_new_ingredients, auto_match_for_item, clean_ingredient_name

import io
import base64
import re

from PIL import Image
router = APIRouter()

"""Inventory API routes and helpers."""

# ── Helpers ─────────────────────────────────────────────────────────────────

def get_item(conn, item_id):
    return conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()


def get_breadcrumb(conn, item_id):
    crumbs = []
    while item_id:
        row = conn.execute("SELECT id, name, parent_id FROM items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            break
        crumbs.insert(0, {"id": row["id"], "name": row["name"]})
        item_id = row["parent_id"]
    return crumbs


THUMB_SIZE = 96  # max dimension for thumbnails

def _apply_exif_orientation(img):
    """Apply EXIF orientation so phone photos display correctly."""
    try:
        from PIL import ImageOps
        return ImageOps.exif_transpose(img)
    except Exception:
        return img


def make_thumbnail(image_bytes: bytes) -> str:
    """Resize image to THUMB_SIZE thumbnail, return base64 string. Original is discarded."""
    img = Image.open(io.BytesIO(image_bytes))
    img = _apply_exif_orientation(img)
    img.thumbnail((THUMB_SIZE, THUMB_SIZE), Image.LANCZOS)
    if img.mode in ('RGBA', 'P'):
        img = img.convert('RGB')
    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=70, optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def enrich_item(conn, row):
    """Add child_count and is_container to a row dict."""
    d = dict(row)
    count = conn.execute("SELECT COUNT(*) as c FROM items WHERE parent_id = ?", (row["id"],)).fetchone()["c"]
    d["child_count"] = count
    d["is_container"] = (row["item_type"] == "container" if "item_type" in row.keys() else False) or count > 0
    d["has_icon"] = bool(row["icon_data"] if "icon_data" in row.keys() else False)
    d.pop("icon_data", None)  # Don't send base64 in listings
    return d


def build_tree(conn, parent_id=None):
    """Recursively build full tree from parent_id (None = root)."""
    rows = conn.execute(
        "SELECT * FROM items WHERE parent_id IS ? ORDER BY name COLLATE NOCASE",
        (parent_id,)
    ).fetchall()
    result = []
    for r in rows:
        d = enrich_item(conn, r)
        d["children"] = build_tree(conn, r["id"])
        d["is_container"] = (r["item_type"] == "container" if "item_type" in r.keys() else False) or len(d["children"]) > 0
        result.append(d)
    return result


def item_path_string(conn, item_id):
    """Return full path as string like 'Shed > Shelf A > Tackle Box'."""
    crumbs = get_breadcrumb(conn, item_id)
    return " > ".join(c["name"] for c in crumbs) if crumbs else ""


# ── API Routes ──────────────────────────────────────────────────────────────

@router.get("/api/tree")
def get_full_tree():
    """Return the entire inventory as a nested tree structure."""
    with get_db() as conn:
        tree = build_tree(conn)
        total = count_all(conn)
    return {"tree": tree, "total_items": total}


def count_all(conn):
    return conn.execute("SELECT COUNT(*) as c FROM items").fetchone()["c"]


@router.get("/api/items")
def browse(parent_id: Optional[int] = None):
    """List items under a parent. parent_id=null for top-level."""
    pid = parent_id
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM items WHERE parent_id IS ? ORDER BY name COLLATE NOCASE",
            (pid,)
        ).fetchall()
        result = [enrich_item(conn, r) for r in rows]
        breadcrumb = get_breadcrumb(conn, pid) if pid else []
    return {"items": result, "breadcrumb": breadcrumb}


@router.get("/api/items/{item_id}")
def get_single_item(item_id: int):
    """Get a single item with breadcrumb, children, and metadata."""
    with get_db() as conn:
        row = get_item(conn, item_id)
        if not row:
            raise HTTPException(404, "Item not found")
        d = enrich_item(conn, row)
        d["breadcrumb"] = get_breadcrumb(conn, item_id)
        d["path_string"] = item_path_string(conn, item_id)
        # Get children
        children = conn.execute(
            "SELECT * FROM items WHERE parent_id = ? ORDER BY name COLLATE NOCASE",
            (item_id,)
        ).fetchall()
        d["children"] = [enrich_item(conn, c) for c in children]
    return d


@router.get("/api/items/{item_id}/path")
def get_item_path(item_id: int):
    """Get the full breadcrumb path for an item."""
    with get_db() as conn:
        item = get_item(conn, item_id)
        if not item:
            raise HTTPException(404, "Item not found")
        breadcrumb = get_breadcrumb(conn, item_id)
        path_string = " > ".join(c["name"] for c in breadcrumb) if breadcrumb else ""
    return {"id": item_id, "breadcrumb": breadcrumb, "path_string": path_string}


try:
    from scripts.normalize import auto_update_brands_from_inventory
    _HAS_NORMALIZER = True
except ImportError:
    _HAS_NORMALIZER = False


def _try_discover_brands():
    """Attempt brand discovery from current inventory. Non-blocking on errors."""
    if not _HAS_NORMALIZER:
        return
    try:
        with get_db() as conn:
            rows = conn.execute("SELECT name FROM items WHERE item_type = 'item'").fetchall()
        all_names = [r["name"] for r in rows if len(r["name"].split()) > 1]
        if len(all_names) < 4:
            return  # need a few items to make meaningful discoveries
        new_brands = auto_update_brands_from_inventory(all_names)
        if new_brands:
            for b in new_brands:
                print(f"[brand-discover] New candidate brand: '{b}'")
    except Exception as e:
        print(f"[brand-discover] Discovery failed: {e}")


@router.post("/api/items", status_code=201)
def create_item(item: ItemCreate):
    """Create a new item or container. Set quantity=1 for containers."""
    with get_db() as conn:
        if item.parent_id:
            parent = get_item(conn, item.parent_id)
            if not parent:
                raise HTTPException(404, "Parent container not found")
        cur = conn.execute(
            "INSERT INTO items (name, description, parent_id, tags, quantity, item_type, scanned_name) VALUES (?,?,?,?,?,?,?)",
            (item.name, item.description, item.parent_id, item.tags, item.quantity, item.item_type, item.scanned_name)
        )
        new_id = cur.lastrowid
        # Auto-match this new item against all unlinked recipe ingredients
        newly_matched = auto_match_for_item(conn, new_id)
        if newly_matched > 0:
            print(f"[auto-match] New item '{item.name}' matched to {newly_matched} recipe ingredients")
    # Try brand discovery in background (doesn't block the response)
    _try_discover_brands()
    return {"id": new_id, "message": "Created"}


@router.put("/api/items/{item_id}")
def update_item(item_id: int, update: ItemUpdate):
    """Update item fields. Only provided fields are changed."""
    with get_db() as conn:
        item = get_item(conn, item_id)
        if not item:
            raise HTTPException(404, "Item not found")
        fields = []
        values = []
        for field in ("name", "description", "tags", "quantity", "item_type", "scanned_name"):
            val = getattr(update, field)
            if val is not None:
                fields.append(f"{field} = ?")
                values.append(val)
        if fields:
            fields.append("updated_at = CURRENT_TIMESTAMP")
            values.append(item_id)
            conn.execute(f"UPDATE items SET {', '.join(fields)} WHERE id = ?", values)
        # Auto-re-match if name changed
        if update.name is not None:
            newly_matched = auto_match_for_item(conn, item_id)
            if newly_matched > 0:
                print(f"[auto-match] Renamed item to '{update.name}': {newly_matched} recipe ingredients re-matched")
    return {"message": "Updated"}


@router.delete("/api/items/{item_id}")
def delete_item(item_id: int, cascade: bool = False):
    """Delete an item. cascade=false: children move up. cascade=true: delete all descendants."""
    with get_db() as conn:
        item = get_item(conn, item_id)
        if not item:
            raise HTTPException(404, "Item not found")
        if cascade:
            ids_to_delete = [item_id]
            queue = [item_id]
            while queue:
                parent = queue.pop(0)
                children = conn.execute(
                    "SELECT id FROM items WHERE parent_id = ?", (parent,)
                ).fetchall()
                for c in children:
                    ids_to_delete.append(c["id"])
                    queue.append(c["id"])
            placeholders = ",".join("?" * len(ids_to_delete))
            conn.execute(f"DELETE FROM items WHERE id IN ({placeholders})", ids_to_delete)
        else:
            conn.execute(
                "UPDATE items SET parent_id = ? WHERE parent_id = ?",
                (item["parent_id"], item_id)
            )
            conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
    return {"message": "Deleted", "cascade": cascade}


@router.put("/api/items/{item_id}/move")
def move_item(item_id: int, move: ItemMove):
    """Move an item to a new parent. parent_id=null moves to root."""
    with get_db() as conn:
        item = get_item(conn, item_id)
        if not item:
            raise HTTPException(404, "Item not found")
        if move.parent_id is not None:
            parent = get_item(conn, move.parent_id)
            if not parent:
                raise HTTPException(404, "Target container not found")
            # Prevent moving into own subtree
            check_id = move.parent_id
            while check_id:
                if check_id == item_id:
                    raise HTTPException(400, "Cannot move a container into itself")
                row = conn.execute("SELECT parent_id FROM items WHERE id = ?", (check_id,)).fetchone()
                check_id = row["parent_id"] if row else None
        conn.execute(
            "UPDATE items SET parent_id = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (move.parent_id, item_id)
        )
    return {"message": "Moved"}


@router.post("/api/items/{item_id}/icon")
async def upload_icon(item_id: int, file: UploadFile = File(...)):
    """Upload a photo for an item. Automatically resized to thumbnail. Original discarded."""
    if not file.content_type or not file.content_type.startswith('image/'):
        raise HTTPException(400, "File must be an image")
    image_bytes = await file.read()
    if len(image_bytes) > 10 * 1024 * 1024:
        raise HTTPException(400, "Image too large (max 10MB)")
    try:
        thumb_b64 = make_thumbnail(image_bytes)
    except Exception as e:
        raise HTTPException(400, f"Invalid image: {e}")
    with get_db() as conn:
        item = get_item(conn, item_id)
        if not item:
            raise HTTPException(404, "Item not found")
        conn.execute("UPDATE items SET icon_data = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                      (thumb_b64, item_id))
    return {"message": "Icon uploaded", "thumbnail_size": len(thumb_b64)}


@router.delete("/api/items/{item_id}/icon")
def delete_icon(item_id: int):
    """Remove the icon from an item."""
    with get_db() as conn:
        item = get_item(conn, item_id)
        if not item:
            raise HTTPException(404, "Item not found")
        conn.execute("UPDATE items SET icon_data = '', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                      (item_id,))
    return {"message": "Icon removed"}


@router.post("/api/items/{item_id}/icon/rotate")
def rotate_icon(item_id: int):
    """Rotate an item's thumbnail 90 degrees clockwise."""
    with get_db() as conn:
        item = get_item(conn, item_id)
        if not item or not item["icon_data"]:
            raise HTTPException(404, "No icon to rotate")
        img_bytes = base64.b64decode(item["icon_data"])
        img = Image.open(io.BytesIO(img_bytes))
        img = img.rotate(-90, expand=True)  # 90° clockwise
        buf = io.BytesIO()
        img.save(buf, format='JPEG', quality=70, optimize=True)
        new_b64 = base64.b64encode(buf.getvalue()).decode()
        conn.execute("UPDATE items SET icon_data = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                      (new_b64, item_id))
    return {"message": "Rotated"}


@router.post("/api/normalize")
async def normalize_names(request: Request):
    """Normalize ingredient names using the ingredient-normalizer skill.
    Body: {"names": ["name1", "name2", ...]}
    Returns: {"results": [{"original": "...", "normalized": "..."}, ...]}
    """
    body = await request.json()
    names = body.get("names", [])
    results = []
    for name in names:
        if isinstance(name, str) and name.strip():
            results.append({
                "original": name,
                "normalized": normalize_ingredient(name)
            })
    return {"results": results}


@router.get("/api/items/{item_id}/icon")
def get_icon(item_id: int):
    """Get an item's thumbnail icon as a JPEG image."""
    with get_db() as conn:
        item = get_item(conn, item_id)
        if not item or not item["icon_data"]:
            raise HTTPException(404, "No icon set")
    from fastapi.responses import Response
    img_bytes = base64.b64decode(item["icon_data"])
    return Response(content=img_bytes, media_type="image/jpeg")


@router.get("/api/search")
def search(q: str = Query(..., min_length=1)):
    """Search items by name, description, or tags. Partial match supported."""
    pattern = f"%{q}%"
    with get_db() as conn:
        rows = conn.execute(
            """SELECT * FROM items
               WHERE name LIKE ? OR description LIKE ? OR tags LIKE ?
               ORDER BY name COLLATE NOCASE""",
            (pattern, pattern, pattern)
        ).fetchall()
        results = []
        for r in rows:
            d = enrich_item(conn, r)
            d["breadcrumb"] = get_breadcrumb(conn, r["parent_id"])
            d["path_string"] = item_path_string(conn, r["id"])
            results.append(d)
    return {"query": q, "count": len(results), "results": results}


@router.get("/api/containers")
def list_containers():
    """List all items that have children (are containers)."""
    with get_db() as conn:
        rows = conn.execute("""
            SELECT i.*, COUNT(c.id) as child_count
            FROM items i
            INNER JOIN items c ON c.parent_id = i.id
            GROUP BY i.id
            ORDER BY i.name COLLATE NOCASE
        """).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d["path_string"] = item_path_string(conn, r["id"])
            result.append(d)
    return {"containers": result}


@router.get("/api/stats")
def stats():
    """Return inventory statistics."""
    with get_db() as conn:
        total = conn.execute("SELECT COUNT(*) as c FROM items").fetchone()["c"]
        containers = conn.execute(
            "SELECT COUNT(DISTINCT parent_id) as c FROM items WHERE parent_id IS NOT NULL"
        ).fetchone()["c"]
        root = conn.execute(
            "SELECT COUNT(*) as c FROM items WHERE parent_id IS NULL"
        ).fetchone()["c"]
    return {"total_items": total, "containers": containers, "root_items": root}
