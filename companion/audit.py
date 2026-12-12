"""Append-only audit log of everything Sabrina does on the Mac (logs/audit.jsonl, git-ignored).

Secrets never reach it: values whose key looks sensitive are replaced, long text is clipped,
and entries older than RETENTION_DAYS are pruned at start-up.
"""
import json
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "logs" / "audit.jsonl"
RETENTION_DAYS = 30
_SENSITIVE = re.compile(r"pass|token|key|secret|cookie|auth", re.I)
_listeners = []


def _clean(v, depth=0):
    if isinstance(v, dict):
        return {k: ("[redacted]" if _SENSITIVE.search(k) else _clean(x, depth + 1)) for k, x in v.items()}
    if isinstance(v, list):
        return [_clean(x, depth + 1) for x in v[:20]]
    if isinstance(v, str) and len(v) > 400:
        return v[:400] + "..."
    return v


def record(event: str, **fields):
    entry = {"ts": datetime.now().isoformat(timespec="seconds"), "event": event, **_clean(fields)}
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    for fn in _listeners:
        fn(entry)
    return entry


def on_record(fn):
    _listeners.append(fn)


def tail(n=60):
    try:
        lines = LOG.read_text().splitlines()[-n:]
    except OSError:
        return []
    return [json.loads(x) for x in lines if x.strip()]


def prune():
    try:
        lines = LOG.read_text().splitlines()
    except OSError:
        return
    cutoff = (datetime.now() - timedelta(days=RETENTION_DAYS)).isoformat()
    keep = [x for x in lines if x[8:27] >= cutoff[:19]] if lines else []
    if len(keep) != len(lines):
        LOG.write_text("\n".join(keep) + ("\n" if keep else ""))
