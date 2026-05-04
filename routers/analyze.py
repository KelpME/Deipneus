from ._db import get_db
from . import _db
from .inventory import get_item, _apply_exif_orientation
from fastapi import APIRouter, HTTPException, Request, UploadFile, File

import os
import json
import io
from PIL import Image
import uuid
import base64

import re
import subprocess
router = APIRouter()

"""Analyze endpoint: vision-based ingredient extraction."""

# ── Analyze Endpoint ─────────────────────────────────────────────────────────

@router.post("/api/items/{item_id}/analyze")
async def analyze_container(item_id: int, file: UploadFile = File(...)):
    """Analyze image using Hermes vision_analyze tool. Returns detected items."""
    if not file.content_type or not file.content_type.startswith('image/'):
        raise HTTPException(400, "File must be an image")
    image_bytes = await file.read()
    if len(image_bytes) > 20 * 1024 * 1024:
        raise HTTPException(400, "Image too large (max 20MB)")

    # Verify container exists
    with get_db() as conn:
        item = get_item(conn, item_id)
        if not item:
            raise HTTPException(404, "Container not found")

    # Save image to disk for analysis
    os.makedirs(_db.VISION_QUEUE_DIR, exist_ok=True)
    scan_path = os.path.join(_db.VISION_QUEUE_DIR, f"scan_{uuid.uuid4().hex[:8]}.jpg")
    with open(scan_path, "wb") as f:
        f.write(image_bytes)

    # Generate thumbnail from source image
    img = Image.open(io.BytesIO(image_bytes))
    img = _apply_exif_orientation(img)
    # Convert RGBA to RGB for JPEG compatibility
    if img.mode == 'RGBA':
        img = img.convert('RGB')
    thumb = img.copy()
    thumb.thumbnail((96, 96), Image.LANCZOS)
    thumb_buf = io.BytesIO()
    thumb.save(thumb_buf, format='JPEG', quality=75)
    thumb_b64 = base64.b64encode(thumb_buf.getvalue()).decode()

    # Encode source image for detect-icons later
    img.thumbnail((2048, 2048), Image.LANCZOS)
    src_buf = io.BytesIO()
    img.save(src_buf, format='JPEG', quality=80)
    src_b64 = base64.b64encode(src_buf.getvalue()).decode()

    # Call Hermes vision_analyze via subprocess (hermes venv required)
    import subprocess
    venv_python = "/home/mee/.hermes/hermes-agent/venv/bin/python"
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    script_path = os.path.join(project_root, "scripts", "analyze_image.py")
    try:
        result = subprocess.run(
            [venv_python, script_path, scan_path],
            capture_output=True, text=True, timeout=180,
        )
        if result.returncode != 0:
            raise Exception(result.stderr.strip() or "vision_analyze failed")

        # Parse the JSON result from vision_analyze_tool
        vision_result = json.loads(result.stdout)
        if not vision_result.get("success"):
            raise Exception(vision_result.get("analysis", "Vision analysis failed"))

        analysis_text = vision_result["analysis"]
        items = _parse_vision_items(analysis_text)

        return {"status": "done", "items": items, "thumbnail": thumb_b64, "source_image": src_b64}
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "Vision analysis timed out")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Analysis failed: {e}")
    finally:
        # Clean up scan image
        try:
            os.remove(scan_path)
        except Exception:
            pass


@router.post("/api/items/{item_id}/icon/base64")
async def set_icon_base64(item_id: int, request: Request):
    """Set item icon from base64 JPEG data in JSON body: {"image_b64": "..."}"""
    body = await request.json()
    b64 = body.get("image_b64", "")
    if not b64:
        raise HTTPException(400, "image_b64 field required")
    try:
        image_data = base64.b64decode(b64)
    except Exception:
        raise HTTPException(400, "Invalid base64 data")

    with get_db() as conn:
        item = get_item(conn, item_id)
        if not item:
            raise HTTPException(404, "Item not found")
        # Resize to 96px thumbnail
        img = Image.open(io.BytesIO(image_data))
        img = _apply_exif_orientation(img)
        img.thumbnail((96, 96), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format='JPEG', quality=75)
        icon_b64 = base64.b64encode(buf.getvalue()).decode()
        conn.execute("UPDATE items SET icon_data = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (icon_b64, item_id))
        conn.commit()
    return {"status": "ok"}


@router.post("/api/vision/detect-icons")
async def detect_icons(request: Request):
    """Set thumbnail icons for newly created items from the scan source image.
    Body: {"source_image": "<base64>", "items": [{"name": "...", "db_id": 123}, ...]}
    Returns: {"icons": [{"db_id": 123, "icon_b64": "..."}, ...]}
    """
    body = await request.json()
    source_b64 = body.get("source_image", "")
    items = body.get("items", [])
    if not source_b64 or not items:
        raise HTTPException(400, "source_image and items required")

    try:
        source_data = base64.b64decode(source_b64)
        source_img = Image.open(io.BytesIO(source_data))
        source_img = _apply_exif_orientation(source_img)
    except Exception:
        raise HTTPException(400, "Invalid source_image")

    # Use source image as thumbnail for all items
    thumb = source_img.copy()
    thumb.thumbnail((96, 96), Image.LANCZOS)
    buf = io.BytesIO()
    thumb.save(buf, format='JPEG', quality=75)
    thumb_b64 = base64.b64encode(buf.getvalue()).decode()

    icons = []
    for item in items:
        db_id = item.get("db_id")
        if db_id is not None:
            icons.append({"db_id": db_id, "icon_b64": thumb_b64})

    return {"status": "done", "icons": icons}


def _parse_vision_items(answer: str) -> list:
    """Extract item list from vision model's text response.
    Handles JSON arrays, pipe-separated format (name|quantity), and bullet points.
    """
    seen = {}

    def add_item(name, qty):
        name = name.strip().strip('"').strip("'")
        if not name or len(name) > 120:
            return
        qty = max(1, min(int(qty), 10)) if qty else 1
        key = name.lower()
        if key in seen:
            seen[key]["quantity"] += qty
        else:
            seen[key] = {"name": name, "quantity": qty}

    # Try JSON array first (find outermost [...])
    start = answer.find('[')
    end = answer.rfind(']')
    if start != -1 and end != -1 and end > start:
        try:
            items = json.loads(answer[start:end+1])
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and "name" in item:
                        add_item(str(item["name"]), item.get("quantity"))
                if seen:
                    return list(seen.values())
        except (json.JSONDecodeError, ValueError):
            pass

    # Try pipe-separated format: name|quantity
    import re
    # Patterns to skip — model preamble/chatter, not actual items
    skip_patterns = [
        r"^(got it|let me|let's|i'll|here('s| is| are)|ok[,\.]|sure|alright|wait|now)",
        r"^(looking|examining|analyzing|processing|i can see|i see|this image)",
        r"^(the following|these are|below are|above are|in this image)",
        r"^(output|result|answer|response|list|format)",
        r"^(note|important|disclaimer|please|remember)",
    ]
    skip_re = re.compile("|".join(skip_patterns), re.IGNORECASE)

    for line in answer.strip().split('\n'):
        line = line.strip().lstrip('•-*').strip()
        if not line:
            continue

        # Skip model chatter
        if skip_re.match(line):
            continue

        # Handle "N. Name | Qty" or "N. Name: Qty" numbered format
        # Strip leading number prefix like "1. " or "10) "
        line = re.sub(r'^\d+[\.\)\]]\s*', '', line)

        if '|' in line:
            parts = line.rsplit('|', 1)
            name = parts[0].strip()
            try:
                qty = int(parts[1].strip())
            except (ValueError, IndexError):
                qty = 1
            if name and len(name) > 1 and len(name) < 120:
                add_item(name, qty)
        elif ':' in line:
            # "Name: Qty" format — split on last colon
            parts = line.rsplit(':', 1)
            name = parts[0].strip()
            try:
                qty = int(parts[1].strip())
            except (ValueError, IndexError):
                qty = 1
                # If the "qty" part isn't a number, the whole line is the name
                name = line
            if name and len(name) > 1 and len(name) < 120:
                add_item(name, qty)
        elif line and not line.startswith('{') and not line.startswith('['):
            # Plain text line — treat as item with qty 1
            name = line.strip().rstrip('.,;')
            if len(name) > 2 and len(name) < 120:
                add_item(name, 1)

    if seen:
        return list(seen.values())

    # Fallback: return the whole answer as a single item
    if answer.strip():
        return [{"name": answer.strip()[:100], "quantity": 1}]
    return []

