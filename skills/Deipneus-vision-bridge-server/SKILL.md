---
name: Deipneus-vision-bridge-server
description: Vision bridge server for inventory system — queuing and processing vision analysis jobs
category: edge-computing
---

# Vision Bridge Server

A compiled vision bridge server exists at `~/inventory/__pycache__/vision_bridge.cpython-311.pyc`. This is a FastAPI app that can run on port 8687 with these endpoints:

## API Endpoints
- `GET /health` — health check (returns pending and total job counts)
- `GET /pending` — list pending jobs
- `POST /queue` — queue an image for processing (multipart/form-data)
- `GET /result/{job_id}` — get result of a job
- `POST /result/{job_id}` — submit result for a job

## Starting the Vision Bridge Server

⚠️ **The .pyc import approach below is UNTESTED and may fail.** As of 2026-04-21, `from vision_bridge import app` with sys.path pointing to `__pycache__` raises `ModuleNotFoundError`. There is no `.py` source file available — only the compiled `.pyc`. If this fails, the server source needs to be recovered or rewritten.

**Attempt** (may not work):
```python
import uvicorn
import sys
sys.path.insert(0, "/home/mee/inventory/__pycache__")
from vision_bridge import app  # ← May raise ModuleNotFoundError
uvicorn.run(app, host="0.0.0.0", port=8687)
```

**If import fails**, decompile the .pyc with `uncompyle6` or `decompyle3`:
```bash
pip install uncompyle6
uncompyle6 ~/inventory/__pycache__/vision_bridge.cpython-311.pyc > ~/inventory/vision_bridge.py
```
Then run from the recovered `.py` file.

## Important Notes

1. **Separate from main server**: The main inventory server runs on port 8686. The vision bridge is a separate service on port 8687.

2. **Not always running**: The vision bridge may not always be running. Check if it's needed before assuming it's available.

3. **Vision queue directory**: The `~/inventory/vision-queue/` directory contains JSON job files. These are typically for text extraction from book/document pages, not physical object recognition. Each file has structure: `{"photos": ["/tmp/tmpXXX.jpg", ...], "prompt": "..."}`

4. **Stale queue — temp files are ephemeral**: The `photos` paths in queue JSON files point to `/tmp/` files that are regularly cleaned up. As of 2026-04, all 274 referenced temp photos across 24 queue files were gone. Queue jobs referencing missing photos cannot be processed and are effectively dead.

5. **Main server handles vision synchronously**: The main inventory server (port 8686) handles vision analysis synchronously via subprocess calls to `analyze_image.py`. The vision bridge on port 8687 is an alternative async approach.

## Checking Health

```bash
curl http://localhost:8687/health
```

Returns:
```json
{"status":"ok","pending":0,"total":0}
```

## Checking Pending Jobs

```bash
curl http://localhost:8687/pending
```

Returns:
```json
{"pending":[]}
```

If there are pending jobs, each job will have a `job_id` and `image_path` field.