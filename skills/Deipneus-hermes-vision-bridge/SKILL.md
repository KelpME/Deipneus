---
name: Deipneus-hermes-vision-bridge
description: "Bridge web applications to Hermes agent's vision_analyze tool via a file-queue + HTTP bridge + cron auto-processor. Use when external vision APIs (Moondream, OpenRouter, etc.) are unavailable and you need the agent itself to be the vision backend."
---

# Hermes Vision Bridge

Connect any web application to the agent's built-in `vision_analyze` tool when external vision APIs are broken or unavailable. Two approaches: synchronous subprocess (preferred for most cases) or async queue+bridge+cron.

## Approach 1: Synchronous Subprocess (Preferred)

Call `vision_analyze` directly from your Python server via subprocess. No bridge, no cron, no queue. Results in ~15-30 seconds.

**Server-side** (runs on `/usr/bin/python3` which has PIL):
```python
import subprocess, json

result = subprocess.run(
    ["/home/mee/.hermes/hermes-agent/venv/bin/python", "/path/to/analyze_image.py", image_path],
    capture_output=True, text=True, timeout=180,
)
vision_result = json.loads(result.stdout)
analysis = vision_result["analysis"]  # The vision model's text response
```

**Helper script** (`analyze_image.py`):
```python
#!/usr/bin/env python3
import sys, asyncio
sys.path.insert(0, "/home/mee/.hermes/hermes-agent")

async def main():
    from tools.vision_tools import vision_analyze_tool
    result = await vision_analyze_tool(image_url=sys.argv[1], user_prompt=sys.argv[2])
    print(result)

asyncio.run(main())
```

- **Pros**: Simple, synchronous, no extra servers or processes
- **Cons**: Blocks the HTTP request while processing (~15-30s)
- **Key detail**: Server runs on `/usr/bin/python3` (system Python with PIL). Helper runs on hermes venv Python (`/home/mee/.hermes/hermes-agent/venv/bin/python`) which has the agent imports.

## Approach 2: Queue + Bridge + Cron (For async/background processing)

## When to Use

- User wants vision analysis WITHOUT external APIs (OpenRouter, Moondream, etc.) — "Use you, Hermes"
- You need zero-cost vision analysis (agent does it for free)
- The web app can tolerate 15-30s latency (synchronous) or needs async processing (bridge)

**Always prefer Approach 1 (subprocess) unless you specifically need async.** The bridge approach adds complexity (extra server, cron, polling, timeout issues) that is rarely worth it.

## Architecture

```
Web App ──POST /analyze──→ Server (saves image, registers job)
                               │
                               ▼
                         Vision Bridge (:8687) — job queue
                               │
                               ▼ (cron every 1m)
                         Hermes Agent → vision_analyze tool
                               │
                               ▼ (POST results back)
                         Vision Bridge → Frontend polls → Review Modal
```

## Parsing Vision Output

vision_analyze returns free-form text, not structured data. The parser must handle:

1. **Model preamble/chatter**: Lines like "Got it, let's go through each item", "Looking at this image...", "The following items..." — not actual items, skip them
2. **Numbered format**: "1. Hacksaw: 1", "2. Bosch jigsaw blade set: 1" — strip leading number prefix
3. **Pipe-separated**: "Needle-nose pliers | 1" — preferred format, easy to parse
4. **Name:Qty format**: "Hacksaw: 1" — split on last colon

**Prompt tip**: Be forceful — "Output ONLY a list of items, nothing else. No introduction, no explanation." reduces preamble significantly.

**Parser approach** (in `_parse_vision_items`):
```python
import re
skip_patterns = [
    r"^(got it|let me|let's|i'll|here('s| is| are)|ok[,\.]|sure|alright|wait|now)",
    r"^(looking|examining|analyzing|processing|i can see|i see|this image)",
    r"^(the following|these are|below are|above are|in this image)",
]
skip_re = re.compile("|".join(skip_patterns), re.IGNORECASE)

for line in answer.strip().split('\n'):
    line = line.strip().lstrip('•-*').strip()
    if not line or skip_re.match(line):
        continue
    line = re.sub(r'^\d+[\.\)\]]\s*', '', line)  # Strip "1. " prefix
    # Then parse pipe, colon, or plain text formats...
```

### 1. Vision Bridge Server (`vision_bridge.py`)

Lightweight FastAPI app managing the job queue. Listens on port 8687.

Endpoints:
- `POST /queue` — register image for analysis (job_id, image_path, container_id)
- `GET /pending` — list all pending jobs
- `GET /next` — get next pending job (marks as processing)
- `POST /result/{job_id}` — submit analysis results (items list)
- `GET /result/{job_id}` — poll for results (status + items)

### 2. Web App Side

- **Analyze endpoint**: Save image to queue dir, register with bridge, return job_id
- **Result endpoint**: Proxy to bridge's `/result/{job_id}`
- **Frontend**: Poll result endpoint every 2s until status is "done", then show review modal

### 3. Cron Job

Create via Hermes cron with `schedule: every 1m`. Prompt should:
1. GET `/pending` to check for jobs
2. For each job, call `vision_analyze` with `image_url` = file path
3. Parse JSON array from response
4. POST results to `/result/{job_id}`

## Troubleshooting: 404 Error on Vision Analyze

If `vision_analyze` returns a 404 ("Couldn't find that, sorry."), the vision provider resolved to a **non-multimodal model**.

**Debug**: Check resolved vision model:
```bash
cd ~/.hermes/hermes-agent && source venv/bin/activate
python3 -c "
from agent.auxiliary_client import resolve_vision_provider_client
p, c, m = resolve_vision_provider_client()
print(f'Provider: {p}, Model: {m}, Client: {c is not None}')
"
```

**Root cause**: `_PROVIDER_VISION_MODELS` in `auxiliary_client.py` maps providers to vision models. Aggregator providers (like `nous`) that serve models from other vendors need their own entry. Without it, the auto-resolver uses the main text model (e.g. `mimo-v2-pro`) which cannot process images.

**Fix**: Add the missing aggregator entry to `_PROVIDER_VISION_MODELS` in `~/.hermes/hermes-agent/agent/auxiliary_client.py`, or set `auxiliary.vision.model` explicitly in config.

## Pitfalls

- **vision_analyze quality**: Depends on configured `auxiliary.vision.provider` in config.yaml.
- **Bridge state is in-memory**: Restarting loses pending jobs. Images persist on disk.
- **Orphaned images**: If the bridge restarts, images already in `vision-queue/` won't be registered as jobs. You must POST each to `/queue` manually or they'll never be processed. Check with `ls vision-queue/` and compare to bridge's `/pending`.
- **vision_analyze quality**: Depends on configured `auxiliary.vision.provider` in config.yaml.
- **Resize images**: ≤1024px before queuing to save disk and speed up analysis.
- **Python environment**: The hermes-agent venv doesn't have PIL/Pillow. Always use `/usr/bin/python3` to run both `server.py` and `vision_bridge.py`. Using bare `python3` may resolve to the venv binary and crash with `ModuleNotFoundError: No module named 'PIL'`.
- **Result endpoint must accept JSON**: The `/result/{job_id}` POST endpoint must parse `await request.json()` and extract `items` from the body — FastAPI can't deserialize a raw list as a top-level body parameter. Use: `body = await request.json(); items = body.get("items", body if isinstance(body, list) else [])`.
- **Stale bridge processes**: `pkill -f vision_bridge.py` may match other processes. Check `ss -tlnp | grep 8687` and kill by PID if port conflict on restart.
- **Test files**: `echo "test" | curl -F "file=@/dev/stdin"` creates a text file, not an image. vision_analyze rejects it with "Only real image files are supported". Always test with a real JPEG/PNG.
- **Frontend timeout**: The frontend polls for 2 minutes max (60 attempts × 2s). If processing takes longer, user sees "Scan timed out" and stops polling. Results are still in the bridge but the frontend won't pick them up — user must refresh and rescan.
- **Moondream 2 limitations**: 2B parameter model — good at object detection but terrible at fine-grained classification. Returns "Pliers" × 8 instead of "needle nose pliers", "dykes", "wire strippers", etc. vision_analyze with a proper model gives dramatically better results.

## Manual Processing

Ask the agent directly: "Process pending inventory scans" — skips cron, immediate results.

The agent should:
1. Start the vision bridge if not running: `/usr/bin/python3 vision_bridge.py &`
2. Check for orphaned images in `vision-queue/` not in `/pending`, register them via `POST /queue`
3. GET `/pending` and process each job with `vision_analyze`
4. POST results back to `/result/{job_id}`

## Diagnostic Steps for Vision Job Issues

When vision jobs aren't processing, use this diagnostic sequence:

1. **Check port 8687**: `ss -tlnp | grep 8687` — verify bridge is running
2. **Check for source file**: `ls -la /home/mee/inventory/vision_bridge.py` — verify source exists
3. **Check queue contents**: `ls -la /home/mee/inventory/vision-queue/` — verify images exist
4. **Check server location**: Verify which server.py is running with `ps aux | grep server.py`
5. **Check for JSON vs images**: The queue may contain JSON files (book synthesis) rather than images (inventory items)

**Common failure pattern**: Bridge down + source missing = cannot auto-start. Report this clearly and stop.

## Start Commands

```bash
# MUST use /usr/bin/python3 (not system python3 which may point to hermes venv)
/usr/bin/python3 vision_bridge.py &   # Port 8687
/usr/bin/python3 server.py &          # Port 8686
```

### Cron Health Check (add to cron prompt)

The bridge server is in-memory and does NOT auto-start. If it crashes or the machine reboots, the cron job will fail with `ConnectionRefused` on port 8687. **Key lesson**: The inventory server (8686) and vision bridge (8687) are separate processes — one can be up while the other is down. Always check which services are running before assuming a port is wrong.

If the vision bridge is down and can't be started, report "Inventory/vision services not running" and stop — don't retry in a cron context.

Add this to the start of any cron job prompt:

```python
import requests
try:
    resp = requests.get("http://localhost:8687/pending", timeout=5)
except requests.exceptions.ConnectionError:
    # Bridge not running — try to start it
    import subprocess
    subprocess.Popen(["/usr/bin/python3", "/home/mee/inventory/vision_bridge.py"],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    import time; time.sleep(2)
    # Re-check
    resp = requests.get("http://localhost:8687/pending", timeout=5)
```

**Port confusion (common gotcha)**: The inventory server runs on 8686, the vision bridge on 8687. They are **separate processes** — the inventory server does NOT include the bridge. If you connect to 8686 expecting `/pending` vision jobs, you'll get a 404 or the inventory HTML page. Always verify which services are actually running: `ss -tlnp | grep -E '8686|8687'`. Only the bridge (8687) handles vision job queues.

**Missing vision_bridge.py source file**: The vision bridge script may not exist as a source file (only a compiled .pyc file in `__pycache__/`). If the bridge can't be started, check:
```bash
ls -la /home/mee/inventory/vision_bridge.py  # Should exist
ls -la /home/mee/inventory/__pycache__/vision_bridge.*.pyc  # May be all that exists
```
If only .pyc exists, the source was deleted or never committed. You'll need to recreate it or restore from backup.

**Cron job failure mode**: When a cron job hits `ConnectionRefused` on port 8687 and the .pyc exists but source is missing, the bridge cannot be auto-started. The cron job should report "Vision bridge not running — source file missing (only .pyc exists)" and stop. Do NOT attempt to run the .pyc directly or decompile it; the bridge needs to be recreated from the skill's documented architecture.

## Registering Orphaned Images

If images exist in `vision-queue/` but no jobs show in `/pending`:
```python
import requests, uuid, os
for f in os.listdir("vision-queue"):
    if f.endswith(('.jpg', '.jpeg', '.png')):
        requests.post("http://localhost:8687/queue", json={
            "job_id": str(uuid.uuid4())[:8],
            "image_path": os.path.join("vision-queue", f),
            "container_id": 0
        })
```

## Vision Queue Directory Paths

**IMPORTANT**: There are TWO different vision queue directories:

1. **Inventory server queue** (`/home/mee/inventory/vision-queue/`): Where `server.py` (port 8686) stores book/document synthesis jobs. Contains JSON files like `synth_*.json` with photo paths and extraction prompts. NOT for inventory item analysis.

2. **Vision bridge queue** (`/home/mee/inventory/vision-queue/`): Where the vision bridge (port 8687) expects inventory item analysis images. This is what the cron job should reference.

**NOTE**: Both the inventory server and vision bridge reference the same `/home/mee/inventory/vision-queue/` directory, but for different purposes:
- The server stores book synthesis JSON files (synth_*.json)
- The vision bridge expects inventory item image files (.jpg/.png)

**Common mistake**: Confusing the two server locations. There are actually TWO server.py files:
- `/home/mee/inventory/server.py` (running on port 8686)
- `/home/mee/shopkeeper/server.py` (also exists but not currently running)

The server code defines:
```python
VISION_QUEUE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vision-queue")
```
Since the running `server.py` is in `/home/mee/inventory/`, files go to `/home/mee/inventory/vision-queue/`.

**Job types**:
- `/home/mee/inventory/vision-queue/`: Contains both book synthesis JSON files AND should contain inventory item images
- `/home/mee/shopkeeper/vision-queue/`: Contains 3 book synthesis jobs (synth_1.json, synth_2.json, synth_3.json)

## Current System State (as of April 2026)

**Services**:
- Inventory server: Running on port 8686 (✅) — located at `/home/mee/inventory/server.py`
- Vision bridge: NOT running on port 8687 (❌)
- Vision bridge source: Missing (only `.pyc` exists at `/home/mee/inventory/__pycache__/vision_bridge.cpython-311.pyc`)

**Queue status**:
- `/home/mee/inventory/vision-queue/`: 24 JSON files (book synthesis jobs like synth_*.json), 0 image files for inventory items
- `/home/mee/shopkeeper/vision-queue/`: 3 JSON files (book synthesis jobs)

**When vision bridge is down**: Cron jobs will fail with `ConnectionRefused` on port 8687. Since the source file is missing, the bridge cannot be auto-started. The cron job should report "Vision bridge not running — source file missing (only .pyc exists)" and stop.
