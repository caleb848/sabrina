#!/usr/bin/env python3
"""Drives every Sabrina screen over USB (@ui test messages) and saves LVGL screenshots.

The card/approval contents here are LAYOUT SAMPLES (labelled as such on screen), not real
results. Usage: .venv/bin/python -I scripts/capture_states.py [outdir] [only-name ...]
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))
import sabrina  # noqa: E402

STATES = [
    ("idle", {"t": "assist", "state": "idle"}),
    ("listening", {"t": "assist", "state": "idle"}),  # real listening needs a held finger; see note below
    ("thinking", {"t": "assist", "state": "thinking", "title": "Thinking",
                  "detail": "\"Find Nike sneakers in Canada under $100\""}),
    ("working", {"t": "assist", "state": "working", "title": "Searching Nike Canada",
                 "detail": "Checking prices and stock", "progress": 45}),
    ("result", {"t": "card", "header": "Layout sample - not a real result",
                "items": [{"title": "Sample sneaker with a longer two-line name", "value": "$89.99", "unit": "CAD",
                           "meta": "sample-store.ca - in stock - checked 11:42 PM"},
                          {"title": "Second sample", "value": "$74.00", "unit": "CAD", "meta": "sample"}]}),
    ("approval", {"t": "approval", "id": "layout-test", "kicker": "Claude Code wants to",
                  "title": "Flash Sabrina 0.1.1?",
                  "detail": "Accent ring changed to violet. Flashing restarts Sabrina for about a minute.",
                  "approve": "Flash", "deny": "Not now"}),
    ("done", {"t": "assist", "state": "done", "title": "All set", "detail": "Theme changed to violet"}),
    ("error", {"t": "assist", "state": "error", "title": "Mac offline", "detail": "Start Sabrina on your Mac"}),
    ("updating", {"t": "assist", "state": "updating", "title": "Updating", "detail": "Flashing 0.1.1 - keep the cable in",
                  "progress": 70}),
    ("sessions", {"t": "page", "page": "sessions"}),
    ("settings", {"t": "page", "page": "settings"}),
]


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "screenshots/states"
    only = set(sys.argv[2:])
    out.mkdir(parents=True, exist_ok=True)
    link = sabrina.SerialLink()
    for name, msg in STATES:
        if only and name not in only:
            continue
        if name == "listening":
            continue
        link.call("@ui " + json.dumps({"t": "page", "page": "home"}))
        link.call("@ui " + json.dumps(msg, separators=(",", ":")))
        time.sleep(1.4)
        meta, blob = link.download("@shot", "@shot-chunk")
        link.call("@shot-free")
        w, h, rows = sabrina.decode_shot(blob)
        sabrina.write_png(out / f"{name}.png", w, h, rows)
        print("saved", out / f"{name}.png", flush=True)
        if name in ("result", "approval"):
            # close the modal again without answering anything
            link.call("@ui " + json.dumps({"t": "approval.close", "id": "layout-test"}))
            link.call("@ui " + json.dumps({"t": "page", "page": "home"}))
    link.call("@ui " + json.dumps({"t": "assist", "state": "idle"}))


if __name__ == "__main__":
    main()
