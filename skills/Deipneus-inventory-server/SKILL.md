---
name: Deipneus-inventory-server
description: Editing the Deipneus server (~/Deipneus/server.py) — a single-file FastAPI app with embedded raw HTML/CSS/JS. Covers items (pantry inventory), recipes, books, and common pitfalls.
category: edge-computing
---

# Deipneus Server

Single-file FastAPI app at `~/Deipneus/server.py`. Embedded raw HTML/CSS/JS frontend served on port 8686 (binds 0.0.0.0 for Tailscale). Git repo at `github.com/KelpME/Deipneus`.

The inventory system and baking database have been merged into Deipneus. All code lives in `~/Deipneus/` and the database is `~/Deipneus/deipneus.db`.


## Database Notes

- **ALWAYS backup `.py` and `.db` before editing** — user lost a day of inventory work once and was furious
- DB is at `~/Deipneus/deipneus.db`
- SQLite with WAL mode, foreign keys enabled
- Tables: `items`, `recipes`, `recipe_ingredients`, `ingredient_aliases`, `books`, `book_sections`, `book_photos`
- **ALWAYS backup before editing:**
```bash
cp ~/Deipneus/server.py ~/Deipneus/server.py.bak
cp ~/Deipneus/deipneus.db ~/Deipneus/deipneus.db.bak
```

## Architecture
- Frontend: Inventory/Books/Recipes tab toggle, single-page app in embedded `HTML_PAGE` raw string
- Vision: Moondream on Tailscale (100.125.66.37:7636) for recipe photo extraction; `analyze_image.py` via hermes venv subprocess
- Server start: `cd ~/Deipneus && python3 server.py` (system Python, deps installed globally)
- Git: repo at `~/Deipneus/` (KelpME/Deipneus)

## Critical: JS Escape Sequences in Python Raw Strings

The `HTML_PAGE` variable is a **raw string** (`r"""..."""`). This means `\'` does NOT escape a quote — the `\` is literal, so the `'` still closes the JS string.

**BROKEN (causes JS parse error, crashes entire page):**
```python
# In raw string: \\\\ produces \\ in output, then ' closes the JS string
'onclick=\"deleteRecipe('+r.id+',\\\\''+esc(r.name)+'\\\\')\"'
```

**SAFE — use String.fromCharCode(39):**
```python
'onclick=\"deleteRecipe('+r.id+',String.fromCharCode(39)+esc(r.name)+String.fromCharCode(39))\"'
```

**SAFE — avoid quotes entirely, use data attribute:**
```python
'<div data-id=\"'+str(r.id)+'\" data-name=\"'+esc(r.name)+'\" onclick=\"deleteRecipe(this.dataset.id,this.dataset.name)\">'
```

If the page doesn't load after editing server.py, check for broken escape sequences first. The existing codebase uses `\\''+esc(name)+'\\'` patterns (which work because `\\'` in a raw string = `\'` literal, and `'` after it starts a new concatenation). Don't "fix" these — they work by coincidence of the raw string + concatenation interaction.

## Git & Directory Layout

- **Git repo**: `~/Deipneus/` -> `github.com/KelpME/Deipneus` (SSH auth required)

**PITFALL: Old server process keeps restarting.** The old server process may have been started via systemd. Always `fuser -k 8686/tcp` before starting a new one, and check with `ps aux | grep server.py` which process is actually running.

## PITFALL: FastAPI Route Ordering — Literal Paths Must Come Before Path Parameters

In a single-file FastAPI app, route registration order matters when you have both literal
and parameterized paths that share a prefix. If `{recipe_id}` is registered before
`what-can-i-make`, the parameterized route catches the literal string and tries to parse
"what-can-i-make" as an integer, returning a 422 error.

**BROKEN order:**
```python
@app.get("/api/recipes/{recipe_id}")  # registered first — catches everything
def get_recipe(recipe_id: int): ...

@app.get("/api/recipes/what-can-i-make")  # never reached
def what_can_i_make(): ...
```

**FIXED order:**
```python
@app.get("/api/recipes/what-can-i-make")  # literal first
def what_can_i_make(): ...

@app.get("/api/recipes/{recipe_id}")  # parameterized second
def get_recipe(recipe_id: int): ...
```

**Rule**: Always register literal routes (`/search`, `/categories`, `/what-can-i-make`)
before parameterized routes (`/{id}`) that share the same prefix. When adding new literal
endpoints to an existing file, check if any `{param}` route above them would shadow them.

## Restart After Edits
```bash
fuser -k 8686/tcp  # kill old server
cd ~/Deipneus && nohup python3 server.py &>/dev/null &
# Verify: curl -s http://localhost:8686/api/stats
```

## PITFALL: create_item INSERT Must Include All Fields

The `create_item` endpoint must include ALL fields from `ItemCreate` in the INSERT statement. Bug: `item_type` and `serial_number` were in the Pydantic model but missing from the SQL INSERT, so containers were always created as items. Always verify the INSERT column list matches the model fields.

```python
# BROKEN — missing serial_number, item_type
"INSERT INTO items (name, description, parent_id, tags, quantity) VALUES (?,?,?,?,?)"

# FIXED
"INSERT INTO items (name, description, parent_id, tags, quantity, serial_number, item_type) VALUES (?,?,?,?,?,?,?)"
```

## Adding a New Tab/Feature to the UI

The HTML template is a single raw string (`HTML_PAGE = r"""..."""`). To add a new tab (like Books):

1. Add tab button in the `<div class="tab-bar">` section
2. Add bottom bar buttons in `<div class="bottom-bar">` with `style="display:none"`
3. Add CSS before `</style>` (before the closing style tag)
4. Add JS functions before `loadBrowse(null);` (near end of script)
5. Update `switchTab()` to handle the new tab
6. Update `updateBottomBar()` to show/hide new buttons
7. Add backend API routes between recipe routes and the `# ── Frontend` section

## PITFALL: Markdown Rendering — Literal `\n` from Vision Output

Vision models often return literal `\n` strings (backslash + n) instead of actual newline characters. This breaks regex-based markdown renderers that use `^` and `$` anchors with the `m` flag.

**Python side** — normalize before storing:
```python
text = result.stdout.strip().replace('\\n', '\n')  # literal backslash-n → real newline
```

**JS side** — normalize before rendering:
```javascript
function renderMarkdown(md){
  if(!md)return '';
  let h=md.replace(/\\n/g,'\n');  // literal backslash-n → real newline
  h=esc(h);
  // ... rest of regex replacements
}
```

Both fixes should be applied — Python normalizes at capture time, JS normalizes defensively at render time.

## Vision Analysis System

- **Analyze endpoint**: `POST /api/items/{item_id}/analyze` — analyzes container scan photos
- **Detect icons**: `POST /api/vision/detect-icons` — sets thumbnail icons from scan source images
- **Book synthesis**: `POST /api/sections/{section_id}/synthesize` — processes book section photos into markdown
- **Standalone script**: `~/Deipneus/scripts/analyze_image.py` — runs vision via hermes venv (`/home/mee/.hermes/hermes-agent/venv/bin/python`). Takes **one image path** and an optional prompt. Process sequentially in a loop for multi-page sections.
- Vision queue directory: `~/Deipneus/vision-queue/`

### PITFALL: No Separate Vision Queue Service

There is **no async vision queue service** on port 8687. Do not check `localhost:8687/pending`. Vision analysis is handled **synchronously** inside the main server via subprocess calls to `analyze_image.py`.

### PITFALL: Vision Synthesis Timeout — THREE Things to Get Right

There are **three independent concerns** for reliable synthesis:

1. **Subprocess timeout** — in `server.py`, the subprocess call timeout. Default 120s was too low.
2. **Vision API timeout** — in `~/.hermes/config.yaml` under `auxiliary.vision.timeout`. Default 120s.
3. **Event loop blocking** — `subprocess.run()` is synchronous and blocks the entire Starlette event loop. With 15+ photos × ~15s each, the server is unresponsive for 3+ minutes. The browser's connection drops because the server can't respond to keep-alive pings. The synthesis *completes on the server* but the client gets a "load failed" error.

**Config setting:**
```yaml
auxiliary:
  vision:
    timeout: 500
```

**CRITICAL: Use async subprocess, NOT `subprocess.run()`** — this keeps the event loop responsive during long synthesis:
```python
import asyncio as _asyncio

proc = await _asyncio.create_subprocess_exec(
    VENV_PYTHON, ANALYZE_SCRIPT, photo_path, prompt,
    stdout=_asyncio.subprocess.PIPE, stderr=_asyncio.subprocess.PIPE
)
try:
    stdout, stderr = await _asyncio.wait_for(proc.communicate(), timeout=600)
except _asyncio.TimeoutError:
    proc.kill()
    await proc.wait()
    # handle timeout...
```

**Process one photo at a time** — user rejected batch processing because it lumps all photos' descriptions together. Each page needs its own `## Page N` section. With 17 photos × ~15s each, total synthesis time is ~4-5 minutes.

### PITFALL: analyze_image.py Is Single-Image

`analyze_image.py` takes **one image path** and one prompt. Do NOT pass multiple images — the user wants clean per-page output. Process sequentially in a loop, one subprocess call per photo.

### Adding Logging for Vision Debugging

Add timing logs to diagnose slow vision calls:
```python
import time as _time
for idx, tp in enumerate(temp_paths):
    t0 = _time.time()
    print(f"[SYNTH] Section {section_id}: photo {idx+1}/{len(temp_paths)}", flush=True)
    result = subprocess.run(...)
    elapsed = _time.time() - t0
    print(f"[SYNTH] Photo {idx+1} done in {elapsed:.1f}s", flush=True)
```

### PITFALL: analyze_image.py Output Format — NOT JSON

`analyze_image.py` prints a **Python dict** via `print(result)`, NOT JSON. The output looks like:
```
{'success': True, 'analysis': '# Heading\n\nSome text...'}
```

Problems:
1. **Single quotes** — Python repr uses `'`, not `"`, so `json.loads()` fails
2. **Unescaped newlines** — The `analysis` value contains literal newlines inside the string repr, which breaks both `json.loads()` and `ast.literal_eval()`
3. **Cannot parse with standard methods** — must use regex extraction

**Three-tier extraction approach (try each in order):**
```python
import json, ast, re

raw = result.stdout.strip()
try:
    parsed = json.loads(raw)
    text = parsed.get('analysis', raw)
except (json.JSONDecodeError, ValueError):
    try:
        parsed = ast.literal_eval(raw)
        if isinstance(parsed, dict):
            text = parsed.get('analysis', raw)
        else:
            text = raw
    except (ValueError, SyntaxError):
        # Last resort: regex extraction
        m = re.search(r"analysis['\"]\s*:\s*['\"](.+)", raw, re.DOTALL)
        if m:
            text = m.group(1)
            text = re.sub(r"['\"]\s*\}\s*$", '', text)
            text = text.replace("\\'", "'").replace('\\"', '"').replace('\\n', '\n')
        else:
            text = raw
```

Always extract just the `analysis` text before storing — never save the raw `{success: true, analysis: "..."}` wrapper to the database.

## PITFALL: Duplicate JS Function Names (Inventory Icons vs Book Photos)

The HTML template has functions for both inventory item icons and book section photos. If both use the same name, JS silently overwrites the first declaration (no function overloading). This happened with `removePhoto()` — the inventory icon version (no args) was overwritten by the book version (takes photoId, sectionId).

**Fix:** Use distinct names like `removeIconPhoto()` for inventory and `removePhoto(photoId, sectionId)` for books. When adding new UI features that touch existing code, search for ALL declarations of any function name you're using.

## Per-Page Re-Synthesis

When a user wants to re-run vision on a single page (e.g., bad OCR), add `POST /api/photos/{photo_id}/synthesize` that patches just the `## Page N` section in the existing markdown instead of re-synthesizing the entire section.

**Backend pattern:**
1. Get photo → section_id, position (0-indexed). `page_num = position + 1`.
2. Save photo to temp file, run `analyze_image.py` via async subprocess (same as full section synthesis).
3. Extract `analysis` from output (JSON → ast.literal_eval → regex fallback).
4. Patch the existing markdown with regex:
```python
page_pattern = re.compile(
    rf'(## Page {page_num}\s*\n)(.*?)(?=\n## Page |\n---\s*\n## |\Z)',
    re.DOTALL
)
m = page_pattern.search(content)
if m:
    content = content[:m.start()] + new_page_content + content[m.end():]
else:
    # Page didn't exist yet — append
    content += "\n\n---\n\n" + new_page_content
```
5. Update `book_sections.content` and `books.updated_at`.

**Frontend pattern:**
- Add a 🔬 button on each photo thumbnail (next to the 🔍 magnify button).
- Position: `top:2px; left:28px` (offset right of magnify button at left:2px).
- CSS class `.photo-synth` — hidden by default, visible on `.photo-item:hover`.
- Add `.synthing` class while working: spins the icon + purple background.
- JS function `synthesizePhoto(photoId, sectionId)` calls the endpoint, then refreshes the book data and section photos.

```javascript
async function synthesizePhoto(photoId, sectionId){
  const btn = document.getElementById('synth-btn-' + photoId);
  if(btn){btn.classList.add('synthing'); btn.disabled = true;}
  try{
    await api('/photos/' + photoId + '/synthesize', {method:'POST'});
    if(bookState.currentBook){
      bookState.currentBook = await api('/books/' + bookState.currentBook.id);
    }
    const photos = await api('/sections/' + sectionId + '/photos');
    bookState.sectionPhotos = photos.photos || [];
    renderBookDetail();
  }catch(e){
    alert('Re-synthesis failed: ' + e.message);
  }finally{
    if(btn){btn.classList.remove('synthing'); btn.disabled = false;}
  }
}
```

**HTML for the button** (inside the photo-item div, after magnify button):
```python
html += '<button class=\"photo-synth\" id=\"synth-btn-'+p.id+'\" onclick=\"event.stopPropagation();synthesizePhoto('+p.id+','+sectionId+')\">\\ud83d\\udd2c</button>';
```

## Known Frontends
- Deipneus server: port 8686 (`~/Deipneus/server.py`)
- Hermes Dashboard: port 9119 (`hermes dashboard --host 0.0.0.0 --port 9119 --no-open`)

## Book Photos API

- `POST /api/sections/{section_id}/photos` — upload base64 images (body: `{images: [b64, ...]}`)
- `GET /api/sections/{section_id}/photos` — list photo IDs
- `GET /api/photos/{photo_id}/image` — serve photo as JPEG
- `DELETE /api/photos/{photo_id}` — delete a single photo
Use `onclick="event.stopPropagation()"` on the select to prevent the parent card's click handler from firing when the user interacts with the dropdown.

## Handle-Only Drag Pattern (Photo Reorder)

Dragging photos by tapping anywhere causes accidental reorders. Restrict drag to a dedicated handle:

**CSS — make handle interactive (NOT pointer-events: none):**
```css
.photo-grid .photo-item .drag-handle{
  position:absolute;bottom:2px;right:2px;width:28px;height:28px;
  background:rgba(0,0,0,.6);border-radius:6px;
  /* CRITICAL: pointer-events must NOT be 'none' or drag won't work */
  cursor:grab;user-select:none;-webkit-user-select:none;touch-action:none;
  /* Faintly visible, brighter on hover */
  opacity:.4;transition:opacity .15s;
}
.photo-grid .photo-item:hover .drag-handle{opacity:1}
```

**PITFALL: `pointer-events: none` blocks drag events.** If the handle has `pointer-events: none`, `e.target.closest('.drag-handle')` will never match in `dragstart` because the event target is the parent photo-item div, not the handle. The handle must be interactive.

**JS — check drag origin in dragstart/touchstart:**
```javascript
function photoDragStart(e){
  if(!e.target.closest('.drag-handle')){e.preventDefault();return;}
  // ... proceed with drag
}
function photoTouchStart(e){
  if(!e.target.closest('.drag-handle'))return;
  // ... proceed with touch drag
}
```

## Ordered Insert Endpoint

For inserting a photo at a specific position (before/after another photo), add a `position` param to the upload endpoint:

```python
@app.post("/api/sections/{section_id}/photos", status_code=201)
async def upload_section_photos(section_id: int, request: Request):
    body = await request.json()
    images = body.get("images", [])
    insert_position = body.get("position")  # None = append, int = insert at position
    with get_db() as conn:
        existing = conn.execute("SELECT id FROM book_photos WHERE section_id = ? ORDER BY position",
                                (section_id,)).fetchall()
        existing_ids = [r["id"] for r in existing]
        new_ids = []
        for img_b64 in images:
            cur = conn.execute("INSERT INTO book_photos (section_id, image_data, position) VALUES (?,?,0)",
                               (section_id, img_b64))
            new_ids.append(cur.lastrowid)
        if insert_position is not None:
            insert_position = max(0, min(insert_position, len(existing_ids)))
            for nid in reversed(new_ids):
                existing_ids.insert(insert_position, nid)
        else:
            existing_ids.extend(new_ids)
        for i, pid in enumerate(existing_ids):
            conn.execute("UPDATE book_photos SET position = ? WHERE id = ?", (i, pid))
        conn.commit()
    return {"message": f"Uploaded {len(images)} photos", "new_ids": new_ids}
```

**Frontend — insert before/after buttons on each photo:**
```javascript
function insertPhotoAt(refPhotoId, sectionId, position){
  insertContext = {refPhotoId, sectionId, position};
  document.getElementById('insertPhotoInput').click();
}
async function handleInsertPhoto(input){
  // ... get file, convert to base64
  const refIdx = bookState.sectionPhotos.findIndex(p => p.id === refPhotoId);
  const insertIdx = position === 'before' ? refIdx : refIdx + 1;
  await api('/sections/' + sectionId + '/photos', {
    method: 'POST',
    body: {images: [b64], position: insertIdx}
  });
  renderSectionView(sectionId);
}
```

CSS for insert buttons — positioned at mid-left (before) and mid-right (after) edges:
```css
.photo-insert{position:absolute;top:50%;transform:translateY(-50%);
  width:28px;height:28px;border-radius:50%;
  background:rgba(0,0,0,.6);border:1px solid rgba(255,255,255,.2);
  opacity:0;transition:opacity .15s;cursor:pointer}
.photo-insert-before{left:-10px}
.photo-insert-after{right:-10px}
.photo-grid .photo-item:hover .photo-insert{opacity:.6}
.photo-insert:hover{opacity:1!important;background:rgba(91,138,245,.8)}
```

## Recipe Grouping Pattern

When recipes have diet variants (Regular, GF, DF, etc.) stored as separate DB rows with names like "Buttery Vanilla Cake" and "Buttery Vanilla Cake (Gluten-free)", group them client-side for a cleaner UI.

**Backend — grouped endpoint:**
```python
DIET_PATTERN = re.compile(r'\s*\((Gluten-free|Dairy-free|Egg-free|Vegan|GF Vegan|Dairy-free/Vegan)\)\s*')
# Strip diet suffix → base_name, extract diet label
# Group by category → base_name → list of variant dicts
# Sort variants: Regular=0, GF=1, DF=2, Egg-free=3, Vegan=4, GF Vegan=5
```

**Frontend — collapsible categories + diet dropdown:**
```javascript
// State: recipeState.grouped = data from /api/recipes/grouped
//        recipeState.collapsedCats = {catId: true/false}
//        g._activeVariant = index into g.variants
// Diet selector: <select> with onclick=stopPropagation to prevent card click
// Color: .diet-regular (green) for Regular, .diet-modified (blue) for others
```

## Photo Lightbox Pattern

Full-screen image viewer overlay for book section photos. Keyboard + click navigation.

```javascript
// openPhotoLB(photoId) — find photo in sectionPhotos array, show lightbox
// showLB() — render overlay with img, close button, prev/next nav
// Click delegation: background or × closes, prev/next navigates
// Keyboard: Escape closes, ArrowLeft/Right navigates
```

CSS: `.photo-lightbox` — fixed inset, dark semi-transparent bg, z-index 300+, flexbox centering.

On each photo thumbnail, add a magnify button:
```html
<button class="photo-magnify" onclick="event.stopPropagation();openPhotoLB(p.id)">🔍</button>
```

## iOS Safari File Input Workaround

iOS Safari blocks programmatic `.click()` on file inputs unless triggered by a direct synchronous user action. Instead of calling `input.click()` from JS, use a `<label>` wrapping a hidden file input — tapping the label natively triggers the file picker, which iOS allows.

```html
<!-- Each ➕ gets its own input — no shared file input -->
<label class="photo-insert-after" data-section-id="1" data-ref-photo-id="42" data-position="after">
  ＋
  <input type="file" accept="image/*" capture="environment"
         style="position:absolute;opacity:0;width:0;height:0"
         onchange="handleInsertPhoto(this)">
</label>
```

This avoids the "nothing happens when I tap +" bug on iPhone. The `capture="environment"` attribute opens the rear camera directly on mobile.

## Dynamic UI Update After Photo Insertion

After uploading a photo via the insert endpoint, the frontend MUST refresh the photo grid dynamically — otherwise the user has to manually reload the page to see the new photo.

```javascript
async function handleInsertPhoto(input){
  const file = input.files[0];
  if(!file) return;
  // ... convert to base64, call POST /api/sections/{id}/photos with position
  const sectionId = parseInt(input.closest('label').dataset.sectionId);
  await api('/sections/' + sectionId + '/photos', {
    method: 'POST',
    body: {images: [b64], position: insertIdx}
  });
  // CRITICAL: re-render the section view to show the new photo
  renderSectionView(sectionId);  // or equivalent DOM refresh
  input.value = '';  // reset so same file can be re-selected
}
```

Without the `renderSectionView()` call after upload, the photo is in the DB but not visible until F5. Always test the full insert→visible flow on a real device (not just desktop).

## Markdown Table Rendering

The `renderMarkdown()` function is a custom regex-based renderer — it does NOT use a library. Tables must be parsed before `esc()` (HTML entity encoding) since `|` and `<` would be escaped.

**Pattern — parse table blocks line-by-line before esc():**
```javascript
function renderMarkdown(md){
  if(!md)return '';
  let h=md.replace(/\\n/g,'\n');

  // ── Tables (must run before esc()) ──
  const lines=h.split('\n');
  const out=[];
  let i=0;
  while(i<lines.length){
    if(lines[i].trim().startsWith('|')){
      const tbl=[];
      while(i<lines.length && lines[i].trim().startsWith('|')){
        tbl.push(lines[i]);i++;
      }
      if(tbl.length>=2){
        const hdr=tbl[0].split('|').slice(1,-1).map(c=>c.trim());
        const isSep=/^\s*\|[\s\-:|]+\|\s*$/.test(tbl[1]);
        const bodyStart=isSep?2:1;
        const bodyRows=tbl.slice(bodyStart).map(r=>r.split('|').slice(1,-1).map(c=>c.trim()));
        let t='<table><thead><tr>';
        hdr.forEach(c=>{t+='<th>'+c+'</th>';});
        t+='</tr></thead><tbody>';
        bodyRows.forEach(row=>{
          t+='<tr>';row.forEach(c=>{t+='<td>'+c+'</td>';});t+='</tr>';
        });
        t+='</tbody></table>';
        out.push(t);
      } else { tbl.forEach(r=>out.push(r)); }
    } else { out.push(lines[i]);i++; }
  }
  h=out.join('\n');
  h=esc(h);
  // ... headers, bold, lists, etc.
}
```

**CSS for tables:**
```css
.synth-content table{width:100%;border-collapse:collapse;margin:12px 0;font-size:13px}
.synth-content th,.synth-content td{border:1px solid var(--card-border);padding:6px 10px;text-align:left}
.synth-content th{background:rgba(255,255,255,.06);font-weight:600}
.synth-content tr:nth-child(even) td{background:rgba(255,255,255,.02)}
```

**Vision prompt must explicitly request tables** — generic "preserve formatting" is not enough. Include a concrete example:
```
IMPORTANT: When the page contains any tabular data (ingredient lists with quantities,
measurements, conversion charts), you MUST format it as a Markdown table using
| column | column | syntax with a |---|---| separator row.
For example:
| Ingredient | Amount | Notes |
|---|---|---|
| Flour | 2 cups | All-purpose |
```

## Old Server Keeps Restarting

If port 8686 is in use by an old process, `fuser -k 8686/tcp` before starting. Check with `ps aux | grep server.py` — there may be an old server process started from a different context or directory. Always kill it before starting a fresh one.

## PITFALL: Native `<select>` with `appearance: none` — Text Won't Center

When restyling a native `<select>` dropdown with `appearance: none`, `text-align: center` and `text-align-last: center` do NOT reliably work. Left-aligned text with a visible dropdown arrow (custom SVG background) is the standard approach — don't fight it.

```css
.diet-select{
  appearance:none;-webkit-appearance:none;
  /* Arrow on right via background-image SVG */
  background:var(--bg) url("data:image/svg+xml,...") no-repeat right 8px center;
  padding:5px 26px 5px 10px; /* right padding for arrow space */
  border:1px solid rgba(255,255,255,.12);
  border-radius:var(--radius-sm);
}
```

Use `onclick="event.stopPropagation()"` on the select to prevent the parent card's click handler from firing when the user interacts with the dropdown.
