#!/usr/bin/env python3
"""Quick vision analysis via hermes agent's vision_analyze tool.
Called by the inventory server as a subprocess.
Must run in the hermes venv.

Usage: /home/mee/.hermes/hermes-agent/venv/bin/python analyze_image.py <image_path> [question]
"""
import sys
import json
import asyncio

sys.path.insert(0, "/home/mee/.hermes/hermes-agent")

async def main():
    from tools.vision_tools import vision_analyze_tool

    image_path = sys.argv[1]
    question = sys.argv[2] if len(sys.argv) > 2 else (
        "Output ONLY a list of items, nothing else. No introduction, no explanation. "
        "One item per line in this exact format: NAME | QTY "
        "where QTY is how many you can see. Be specific with tool types "
        "(e.g. 'needle nose pliers' not just 'pliers')."
    )

    result = await vision_analyze_tool(
        image_url=image_path,
        user_prompt=question,
    )
    print(result)

asyncio.run(main())
