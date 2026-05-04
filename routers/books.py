from ._db import get_db
from . import _db
from .models import BookCreate, SectionCreate, BookUpdate, SectionUpdate, VisionExtractRequest
from scripts.extract_knowledge import main as run_knowledge_extraction
from fastapi import APIRouter, HTTPException, Request, File

import json

import asyncio as _asyncio
import base64
import os
import re
import subprocess
import tempfile
import time
import ast
router = APIRouter()

"""Book section synthesis and recipe extraction from photos."""

# ── Vision Recipe Extract ────────────────────────────────────────────────────

# ── Diet column maps for table extraction ───────────────────────────────────────
DIET_COLUMN_MAP = {
    'Regular': '',
    'Gluten-free': 'gluten-free',
    'Dairy-free': 'dairy-free',
    'Egg-free': 'egg-free',
    'Vegan': 'vegan',
    'GF Vegan': 'gluten-free,vegan',
}


# ── Recipe Validation ─────────────────────────────────────────────────────────

def validate_recipe(recipe: dict, existing_ingredients: list = None, diet_tags: str = ""):
    """Validate a recipe draft. Returns list of issues (warnings + errors).
    
    Checks:
    - Structural completeness (name, ingredients, method)
    - Quality standards (no conditional language, proper diet-specific content)
    - Ingredient parsing success
    """
    issues = []
    
    # Phase 1: Structural completeness
    if not recipe.get("name", "").strip():
        issues.append({"level": "error", "field": "name", "message": "Recipe name is empty"})
    
    ings = recipe.get("ingredients", [])
    if not ings:
        issues.append({"level": "error", "field": "ingredients", "message": "No ingredients found"})
    elif len(ings) < 2:
        issues.append({"level": "warning", "field": "ingredients", "message": f"Only {len(ings)} ingredient(s) — unusually few"})
    
    if not recipe.get("instructions", "").strip():
        issues.append({"level": "warning", "field": "instructions", "message": "No instructions/method found"})
    
    # Phase 2: Ingredient validation
    for i, ing in enumerate(ings):
        name = ing.get("name", "").strip()
        qty = ing.get("quantity", "").strip()
        
        if not name:
            issues.append({"level": "error", "field": f"ingredients.{i}", "message": f"Ingredient {i+1} has no name"})
            continue
        
        # Check for common parsing artifacts
        if "|" in name or "---" in name:
            issues.append({"level": "error", "field": f"ingredients.{i}", "message": f"'{name}' appears to be a table fragment, not an ingredient"})
        
        # Check if quantity looks valid
        if qty and len(qty) > 30:
            issues.append({"level": "warning", "field": f"ingredients.{i}", "message": f"'{name}' has unusually long quantity: '{qty}'"})
    
    # Phase 3: Content quality checks
    instructions = recipe.get("instructions", "")
    notes_text = recipe.get("notes", "")
    full_text = instructions + " " + notes_text
    
    if full_text:
        # Check for forbidden conditional language
        forbidden = [
            (r'\(if using\)', 'Contains "(if using)" — this ingredient should be included unconditionally'),
            (r'depending on which version', 'Contains variant-conditional language'),
            (r'egg[s]? or milk', 'Ambiguous: says "eggs or milk" — specify which this recipe uses'),
        ]
        for pattern, msg in forbidden:
            if re.search(pattern, full_text, re.IGNORECASE):
                issues.append({"level": "warning", "field": "instructions", "message": msg})
        
        # Check for cross-diet contamination
        tags = set(t.strip().lower() for t in diet_tags.split(",") if t.strip())
        if "egg-free" in tags or "vegan" in tags:
            if re.search(r'\begg\b', instructions, re.IGNORECASE):
                issues.append({"level": "error", "field": "instructions", "message": "Egg-free/vegan recipe mentions 'egg' in instructions"})
        
    # Phase 4: Confidence score
    error_count = sum(1 for i in issues if i["level"] == "error")
    warning_count = sum(1 for i in issues if i["level"] == "warning")
    
    confidence = max(0, 100 - (error_count * 30) - (warning_count * 10))
    
    return {"issues": issues, "confidence": confidence, "valid": error_count == 0}


def audit_all_recipes():
    """Audit ALL recipes in the database. Returns report dict."""
    with get_db() as conn:
        recipes = conn.execute("SELECT * FROM recipes ORDER BY id").fetchall()
        report = {"total": 0, "errors": [], "warnings": [], "clean": [], "by_diet": {}}
        
        for r in recipes:
            recipe_id = r["id"]
            rname = r["name"]
            diet_tags = r.get("diet_tags") or ""
            
            # Get ingredients
            ings = conn.execute("SELECT * FROM recipe_ingredients WHERE recipe_id = ?", (recipe_id,)).fetchall()
            ingredient_list = [{"name": ing["name"], "quantity": ing["quantity"], "unit": ing["unit"]} for ing in ings]
            
            recipe_data = {
                "name": rname,
                "instructions": r.get("instructions") or "",
                "notes": r.get("notes") or "",
                "ingredients": ingredient_list
            }
            
            result = validate_recipe(recipe_data, diet_tags=diet_tags)
            
            if not result["valid"]:
                report["errors"].append({"id": recipe_id, "name": rname, "issues": result["issues"]})
            elif result["issues"]:
                report["warnings"].append({"id": recipe_id, "name": rname, "issues": result["issues"]})
            else:
                report["clean"].append({"id": recipe_id, "name": rname, "confidence": result["confidence"]})
            
            report["total"] += 1
        
        report["error_count"] = len(report["errors"])
        report["warning_count"] = len(report["warnings"])
        report["clean_count"] = len(report["clean"])
        
        return report


@router.post("/api/recipes/validate")
def validate_recipe_endpoint(recipe: dict):
    """Validate a recipe draft before saving. Returns issues and confidence score."""
    result = validate_recipe(
        recipe,
        diet_tags=recipe.get("diet_tags", "")
    )
    return result


# ── Extract Recipes from Section Markdown (LLM-based) ─────────────────────────

import sys
import os as _os
_scripts_dir = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), 'scripts')
if _scripts_dir not in sys.path:
    sys.path.insert(0, _scripts_dir)
from parse_recipe import parse_recipe_from_markdown


def _create_recipe_record(conn, recipe, section_id):
    name = recipe['name'].strip().rstrip(':')
    if not name or len(name) > 120: return None
    existing = conn.execute("SELECT id FROM recipes WHERE LOWER(name) = LOWER(?) AND section_id = ?", (name, section_id)).fetchone()
    if existing: return existing[0]
    cur = conn.execute("INSERT INTO recipes (name, category, prep_time, cook_time, cook_temp, servings, instructions, notes, section_id, diet_tags) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (name, 'baking', recipe.get('prep_time',''), recipe.get('cook_time',''), recipe.get('cook_temp',''), recipe.get('servings',''), recipe.get('instructions',''), '', section_id, recipe.get('diet_tags','')))
    rid = cur.lastrowid
    for ing in recipe.get('ingredients', []):
        n = ing['name'].strip().rstrip(':').strip()
        if not n or len(n) > 120 or n.lower() in ('ingredient','amount','notes') or '|' in n or '---' in n: continue
        conn.execute("INSERT INTO recipe_ingredients (recipe_id, name, quantity, unit, optional) VALUES (?,?,?,?,?)",
                     (rid, n, ing.get('quantity',''), ing.get('unit',''), 1 if ing.get('optional') else 0))
    return rid


@router.post("/api/sections/{section_id}/extract-recipes")
def extract_recipes_section(section_id: int):
    with get_db() as conn:
        sec = conn.execute("SELECT content FROM book_sections WHERE id = ?", (section_id,)).fetchone()
        if not sec or not sec["content"]:
            raise HTTPException(400, "No content to extract from")

        # Write markdown to temp file and call LLM parser as subprocess
        # (same pattern as synthesize — uses hermes venv with API access)
        tmp_path = tempfile.mktemp(suffix=".md")
        with open(tmp_path, "w") as f:
            f.write(sec["content"])

        scripts_dir = _os.path.join(_os.path.dirname(_os.path.realpath(__file__)), "..", "scripts")
        extractor_path = _os.path.join(scripts_dir, "extract_recipes.py")

        proc = subprocess.run(
            ["/home/mee/.hermes/hermes-agent/venv/bin/python", extractor_path, tmp_path],
            capture_output=True, text=True, timeout=180,
        )

        try:
            os.unlink(tmp_path)
        except OSError:
            pass

        if proc.returncode != 0:
            err_text = proc.stderr[:300] if proc.stderr else "unknown error"
            raise HTTPException(500, f"Extraction failed: {err_text}")

        raw = proc.stdout.strip()

        # Strip code fences if present
        if raw.startswith("```"):
            raw = re.sub(r'^```(?:json)?\s*\n', '', raw)
            raw = re.sub(r'\s*```\s*$', '', raw)

        try:
            recipes = json.loads(raw)
            if isinstance(recipes, dict):
                recipes = [recipes]
        except (json.JSONDecodeError, ValueError):
            raise HTTPException(500, f"LLM returned invalid JSON: {raw[:200]}")

        recipe_ids = []
        recipe_data_list = []
        for recipe in recipes:
            if len(recipe.get("ingredients", [])) < 2:
                continue
            rid = _create_recipe_record(conn, recipe, section_id)
            if rid:
                recipe_ids.append(rid)
                recipe_data_list.append(recipe)

    if recipe_ids:
        try:
            import threading
            threading.Thread(target=run_knowledge_extraction, daemon=True).start()
        except Exception:
            pass

    return {
        "recipe_ids": recipe_ids,
        "count": len(recipe_ids),
        "recipes": recipe_data_list,
        "message": f"Extracted {len(recipe_ids)} recipe(s)" if recipe_ids else "No recipes found",
    }



# ── Book API Routes ──────────────────────────────────────────────────────

@router.get("/api/books")
def list_books():
    with get_db() as conn:
        rows = conn.execute("""
            SELECT b.*, COUNT(s.id) as section_count, COALESCE(SUM(CASE WHEN s.status='done' THEN 1 ELSE 0 END),0) as done_count
            FROM books b LEFT JOIN book_sections s ON s.book_id = b.id
            GROUP BY b.id ORDER BY b.updated_at DESC
        """).fetchall()
    return {"books": [dict(r) for r in rows]}

@router.post("/api/books", status_code=201)
def create_book(book: BookCreate):
    with get_db() as conn:
        cur = conn.execute("INSERT INTO books (name, description) VALUES (?,?)", (book.name, book.description))
    return {"id": cur.lastrowid, "message": "Created"}

@router.get("/api/books/{book_id}")
def get_book(book_id: int):
    with get_db() as conn:
        book = conn.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
        if not book:
            raise HTTPException(404, "Book not found")
        sections = conn.execute("SELECT * FROM book_sections WHERE book_id = ? ORDER BY position, id", (book_id,)).fetchall()
        result = dict(book)
        result["sections"] = []
        for s in sections:
            sd = dict(s)
            photo_count = conn.execute("SELECT COUNT(*) as c FROM book_photos WHERE section_id = ?", (s["id"],)).fetchone()["c"]
            sd["photo_count"] = photo_count
            result["sections"].append(sd)
    return result

@router.put("/api/books/{book_id}")
def update_book(book_id: int, update: BookUpdate):
    with get_db() as conn:
        book = conn.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
        if not book:
            raise HTTPException(404, "Book not found")
        fields, values = [], []
        for f in ("name", "description"):
            v = getattr(update, f)
            if v is not None:
                fields.append(f"{f} = ?")
                values.append(v)
        if fields:
            fields.append("updated_at = CURRENT_TIMESTAMP")
            values.append(book_id)
            conn.execute(f"UPDATE books SET {', '.join(fields)} WHERE id = ?", values)
    return {"message": "Updated"}

@router.delete("/api/books/{book_id}")
def delete_book(book_id: int):
    with get_db() as conn:
        if conn.execute("SELECT id FROM books WHERE id = ?", (book_id,)).fetchone() is None:
            raise HTTPException(404, "Book not found")
        # Delete children in reverse dependency order
        conn.execute("DELETE FROM book_photos WHERE section_id IN (SELECT id FROM book_sections WHERE book_id=?)", (book_id,))
        conn.execute("DELETE FROM recipe_ingredients WHERE recipe_id IN (SELECT id FROM recipes WHERE section_id IN (SELECT id FROM book_sections WHERE book_id=?))", (book_id,))
        conn.execute("DELETE FROM recipes WHERE section_id IN (SELECT id FROM book_sections WHERE book_id=?)", (book_id,))
        conn.execute("DELETE FROM book_sections WHERE book_id = ?", (book_id,))
        conn.execute("DELETE FROM books WHERE id = ?", (book_id,))
    return {"message": "Deleted"}

@router.post("/api/books/{book_id}/sections", status_code=201)
def create_section(book_id: int, section: SectionCreate):
    with get_db() as conn:
        if conn.execute("SELECT id FROM books WHERE id = ?", (book_id,)).fetchone() is None:
            raise HTTPException(404, "Book not found")
        cur = conn.execute("INSERT INTO book_sections (book_id, name, position) VALUES (?,?,?)",
                           (book_id, section.name, section.position))
    return {"id": cur.lastrowid, "message": "Section created"}

@router.put("/api/sections/{section_id}")
def update_section(section_id: int, update: SectionUpdate):
    with get_db() as conn:
        sec = conn.execute("SELECT * FROM book_sections WHERE id = ?", (section_id,)).fetchone()
        if not sec:
            raise HTTPException(404, "Section not found")
        fields, values = [], []
        for f in ("name", "position", "content", "status"):
            v = getattr(update, f)
            if v is not None:
                fields.append(f"{f} = ?")
                values.append(v)
        if fields:
            values.append(section_id)
            conn.execute(f"UPDATE book_sections SET {', '.join(fields)} WHERE id = ?", values)
    return {"message": "Updated"}

@router.delete("/api/sections/{section_id}")
def delete_section(section_id: int):
    with get_db() as conn:
        if conn.execute("SELECT id FROM book_sections WHERE id = ?", (section_id,)).fetchone() is None:
            raise HTTPException(404, "Section not found")
        # Delete children in reverse dependency order
        conn.execute("DELETE FROM book_photos WHERE section_id = ?", (section_id,))
        conn.execute("DELETE FROM recipe_ingredients WHERE recipe_id IN (SELECT id FROM recipes WHERE section_id=?)", (section_id,))
        conn.execute("DELETE FROM recipes WHERE section_id = ?", (section_id,))
        conn.execute("DELETE FROM book_sections WHERE id = ?", (section_id,))
    return {"message": "Deleted"}

@router.post("/api/sections/{section_id}/photos", status_code=201)
async def upload_section_photos(section_id: int, request: Request):
    """Upload one or more base64 images as photos for a section.
    Optional: position (int) to insert at a specific position instead of appending.
    """
    body = await request.json()
    images = body.get("images", [])
    insert_position = body.get("position")  # None = append, int = insert at this position
    if not images:
        raise HTTPException(400, "No images provided")
    with get_db() as conn:
        if conn.execute("SELECT id FROM book_sections WHERE id = ?", (section_id,)).fetchone() is None:
            raise HTTPException(404, "Section not found")
        existing = conn.execute("SELECT id FROM book_photos WHERE section_id = ? ORDER BY position",
                                (section_id,)).fetchall()
        existing_ids = [r["id"] for r in existing]
        new_ids = []
        for img_b64 in images:
            cur = conn.execute("INSERT INTO book_photos (section_id, image_data, position) VALUES (?,?,0)",
                               (section_id, img_b64))
            new_ids.append(cur.lastrowid)
        # Build final order
        if insert_position is not None:
            insert_position = max(0, min(insert_position, len(existing_ids)))
            for nid in reversed(new_ids):
                existing_ids.insert(insert_position, nid)
        else:
            existing_ids.extend(new_ids)
        # Update all positions
        for i, pid in enumerate(existing_ids):
            conn.execute("UPDATE book_photos SET position = ? WHERE id = ?", (i, pid))
        conn.commit()
    return {"message": f"Uploaded {len(images)} photos", "new_ids": new_ids}

@router.get("/api/sections/{section_id}/photos")
def get_section_photos(section_id: int):
    with get_db() as conn:
        rows = conn.execute("SELECT id, position, created_at FROM book_photos WHERE section_id = ? ORDER BY position",
                            (section_id,)).fetchall()
    return {"photos": [dict(r) for r in rows]}

@router.get("/api/photos/{photo_id}/image")
def get_photo_image(photo_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT image_data FROM book_photos WHERE id = ?", (photo_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Photo not found")
    from fastapi.responses import Response
    img_data = row["image_data"]
    if img_data.startswith("data:"):
        img_data = img_data.split(",", 1)[1]
    img_bytes = base64.b64decode(img_data)
    return Response(content=img_bytes, media_type="image/jpeg")


@router.delete("/api/photos/{photo_id}")
def delete_photo(photo_id: int):
    with get_db() as conn:
        photo = conn.execute("SELECT section_id FROM book_photos WHERE id = ?", (photo_id,)).fetchone()
        if photo is None:
            raise HTTPException(404, "Photo not found")
        section_id = photo["section_id"]
        conn.execute("DELETE FROM book_photos WHERE id = ?", (photo_id,))
        # Reset section if it was already synthesized
        sec = conn.execute("SELECT status FROM book_sections WHERE id = ?", (section_id,)).fetchone()
        if sec and sec["status"] == "done":
            conn.execute("UPDATE book_sections SET content = '', status = 'pending' WHERE id = ?", (section_id,))
    return {"message": "Deleted"}


@router.put("/api/photos/reorder")
async def reorder_photos(request: Request):
    """Reorder photos. Body: {order: [photo_id1, photo_id2, ...]}"""
    body = await request.json()
    order = body.get("order", [])
    if not order:
        raise HTTPException(400, "Missing order list")
    with get_db() as conn:
        for i, photo_id in enumerate(order):
            conn.execute("UPDATE book_photos SET position = ? WHERE id = ?", (i, photo_id))
    return {"message": "Reordered"}


@router.post("/api/sections/{section_id}/synthesize")
async def synthesize_section(section_id: int):
    """Analyze all photos in a section using vision and generate markdown content."""
    import tempfile, subprocess
    with get_db() as conn:
        sec = conn.execute("SELECT * FROM book_sections WHERE id = ?", (section_id,)).fetchone()
        if not sec:
            raise HTTPException(404, "Section not found")
        photos = conn.execute("SELECT image_data FROM book_photos WHERE section_id = ? ORDER BY position",
                              (section_id,)).fetchall()
        if not photos:
            raise HTTPException(400, "No photos in section")

        conn.execute("UPDATE book_sections SET status = 'processing' WHERE id = ?", (section_id,))
        conn.commit()

        # Save photos to temp files for vision analysis
        temp_paths = []
        for p in photos:
            img_data = p["image_data"]
            if img_data.startswith("data:"):
                img_data = img_data.split(",", 1)[1]
            img_bytes = base64.b64decode(img_data)
            tf = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
            tf.write(img_bytes)
            tf.close()
            temp_paths.append(tf.name)

    # Call vision_analyze via the hermes CLI
    try:
        # Build the prompt
        prompt = (
            "Extract ALL text from this book page into clean Markdown.\n"
            "RULES:\n"
            "1. Use ## for page titles, ### for subheadings\n"
            "2. Use - for bullet lists, 1. for numbered lists\n"
            "3. Use **bold** and *italic* for emphasis\n"
            "4. ANY tabular data (ingredients, measurements, conversion charts, nutritional info, "
            "step-by-step with columns) MUST be a Markdown table with | separators\n"
            "5. Describe diagrams/images in [brackets]\n"
            "\n"
            "TABLE FORMAT - follow this EXACTLY:\n"
            "| Ingredient | Amount | Notes |\n"
            "|---|---|---|\n"
            "| All-purpose flour | 2 cups (240g) | sifted |\n"
            "| Granulated sugar | 1 cup (200g) | |\n"
            "| Eggs | 2 large | room temperature |\n"
            "\n"
            "Note: the separator row |---|---|---| is REQUIRED for the table to render.\n"
            "Output ONLY the markdown. No preamble, no explanation."
        )

        # Write photos list to temp file for the vision bridge
        manifest = json.dumps({"photos": temp_paths, "prompt": prompt})
        manifest_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vision-queue", f"synth_{section_id}.json")
        os.makedirs(os.path.dirname(manifest_path), exist_ok=True)
        with open(manifest_path, "w") as f:
            f.write(manifest)

        # Process photos one at a time using async subprocess (keeps event loop responsive)
        all_content = []
        for idx, tp in enumerate(temp_paths):
            t0 = time.time()
            print(f"[SYNTH] Section {section_id}: processing photo {idx+1}/{len(temp_paths)}", flush=True)
            proc = await _asyncio.create_subprocess_exec(
                "/home/mee/.hermes/hermes-agent/venv/bin/python", os.path.join(_db.BASE_DIR, "scripts", "analyze_image.py"), tp, prompt,
                stdout=_asyncio.subprocess.PIPE, stderr=_asyncio.subprocess.PIPE
            )
            try:
                stdout, stderr = await _asyncio.wait_for(proc.communicate(), timeout=600)
            except _asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                all_content.append(f"## Page {idx + 1}\n\n*[Analysis timed out]*")
                continue
            if proc.returncode == 0:
                elapsed = time.time() - t0
                print(f"[SYNTH] Photo {idx+1} done in {elapsed:.1f}s", flush=True)
                raw = stdout.decode().strip()
                try:
                    parsed = json.loads(raw)
                    text = parsed.get('analysis', raw)
                except (json.JSONDecodeError, ValueError):
                    try:
                        import ast
                        parsed = ast.literal_eval(raw)
                        if isinstance(parsed, dict):
                            text = parsed.get('analysis', raw)
                        else:
                            text = raw
                    except (ValueError, SyntaxError):
                        text = raw
                all_content.append(f"## Page {idx + 1}\n\n{text}")
            else:
                elapsed = time.time() - t0
                err_text = stderr.decode()[:200] if stderr else "unknown error"
                print(f"[SYNTH] Photo {idx+1} FAILED after {elapsed:.1f}s: {err_text}", flush=True)
                all_content.append(f"## Page {idx + 1}\n\n*[Analysis failed: {err_text}]*")

        markdown = "\n\n---\n\n".join(all_content)

        with get_db() as conn:
            conn.execute("UPDATE book_sections SET content = ?, status = 'done' WHERE id = ?",
                         (markdown, section_id))
            # Update book timestamp
            book_id = sec["book_id"]
            conn.execute("UPDATE books SET updated_at = CURRENT_TIMESTAMP WHERE id = ?", (book_id,))

        run_knowledge_extraction()
        return {"message": "Synthesized", "content_length": len(markdown)}
    except Exception as e:
        with get_db() as conn:
            conn.execute("UPDATE book_sections SET status = 'pending' WHERE id = ?", (section_id,))
        raise HTTPException(500, f"Synthesis failed: {e}")
    finally:
        for tp in temp_paths:
            try:
                os.unlink(tp)
            except:
                pass


@router.post("/api/photos/{photo_id}/synthesize")
async def synthesize_single_photo(photo_id: int):
    """Re-synthesize a single photo and patch its Page X section in the markdown."""
    with get_db() as conn:
        photo = conn.execute("SELECT * FROM book_photos WHERE id = ?", (photo_id,)).fetchone()
        if not photo:
            raise HTTPException(404, "Photo not found")
        section_id = photo["section_id"]
        position = photo["position"]
        sec = conn.execute("SELECT * FROM book_sections WHERE id = ?", (section_id,)).fetchone()
        if not sec:
            raise HTTPException(404, "Section not found")

        # Save photo to temp file
        img_data = photo["image_data"]
        if img_data.startswith("data:"):
            img_data = img_data.split(",", 1)[1]
        img_bytes = base64.b64decode(img_data)
        tf = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
        tf.write(img_bytes)
        tf.close()

    page_num = position + 1  # 1-indexed for display
    prompt = (
        "Extract ALL text from this book page into clean Markdown.\n"
        "RULES:\n"
        "1. Use ## for page titles, ### for subheadings\n"
        "2. Use - for bullet lists, 1. for numbered lists\n"
        "3. Use **bold** and *italic* for emphasis\n"
        "4. ANY tabular data (ingredients, measurements, conversion charts, nutritional info, "
        "step-by-step with columns) MUST be a Markdown table with | separators\n"
        "5. Describe diagrams/images in [brackets]\n"
        "\n"
        "TABLE FORMAT - follow this EXACTLY:\n"
        "| Ingredient | Amount | Notes |\n"
        "|---|---|---|\n"
        "| All-purpose flour | 2 cups (240g) | sifted |\n"
        "| Granulated sugar | 1 cup (200g) | |\n"
        "| Eggs | 2 large | room temperature |\n"
        "\n"
        "Note: the separator row |---|---|---| is REQUIRED for the table to render.\n"
        "Output ONLY the markdown. No preamble, no explanation."
    )

    try:
        proc = await _asyncio.create_subprocess_exec(
            "/home/mee/.hermes/hermes-agent/venv/bin/python", os.path.join(_db.BASE_DIR, "scripts", "analyze_image.py"), tf.name, prompt,
            stdout=_asyncio.subprocess.PIPE, stderr=_asyncio.subprocess.PIPE
        )
        try:
            stdout, stderr = await _asyncio.wait_for(proc.communicate(), timeout=600)
        except _asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise HTTPException(504, "Vision analysis timed out")

        if proc.returncode != 0:
            err_text = stderr.decode()[:200] if stderr else "unknown error"
            raise HTTPException(500, f"Vision failed: {err_text}")

        raw = stdout.decode().strip()
        try:
            parsed = json.loads(raw)
            new_text = parsed.get('analysis', raw)
        except (json.JSONDecodeError, ValueError):
            try:
                parsed = ast.literal_eval(raw)
                new_text = parsed.get('analysis', raw) if isinstance(parsed, dict) else raw
            except (ValueError, SyntaxError):
                new_text = raw

        # Patch the ## Page X section in the existing markdown
        import re as _re
        new_page_content = f"## Page {page_num}\n\n{new_text}"

        with get_db() as conn:
            current = conn.execute("SELECT content FROM book_sections WHERE id = ?", (section_id,)).fetchone()
            content = current["content"] or ""

            # Find and replace the existing ## Page X section
            page_pattern = _re.compile(
                rf'(## Page {page_num}\s*\n)(.*?)(?=\n## Page |\n---\s*\n## |\Z)',
                _re.DOTALL
            )
            m = page_pattern.search(content)
            if m:
                # Replace existing page content
                content = content[:m.start()] + new_page_content + content[m.end():]
            else:
                # Append if page doesn't exist yet
                if content.strip():
                    content += "\n\n---\n\n" + new_page_content
                else:
                    content = new_page_content

            conn.execute("UPDATE book_sections SET content = ? WHERE id = ?", (content, section_id))
            book_id = sec["book_id"]
            conn.execute("UPDATE books SET updated_at = CURRENT_TIMESTAMP WHERE id = ?", (book_id,))

        run_knowledge_extraction()
        return {"message": f"Re-synthesized page {page_num}", "page": page_num}

    finally:
        try:
            os.unlink(tf.name)
        except:
            pass

