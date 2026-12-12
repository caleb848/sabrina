"""Claude usage for the dashboard and the device, from sources that are actually available.

  managed   Sabrina-managed Claude Code sessions: tokens / cost estimate from the Agent SDK's
            ResultMessage, context use from ClaudeSDKClient.get_context_usage().
  external  Claude Code sessions you run yourself (VS Code, Terminal): READ-ONLY summaries from
            ~/.claude/projects/<project>/<session>.jsonl (last activity, model, context tokens of the
            latest turn). These files are never written, renamed or locked.
  api       Sabrina's own Anthropic API calls (llm.py ledger): estimated from list prices.
  unavailable  Claude subscription limits/usage windows and account-wide API spend have no reliable
            source here (account-wide needs an Admin API key: docs/CLAUDE_USAGE.md). Shown as such.
"""
import json
import os
import time
from pathlib import Path

from . import llm

PROJECTS = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / "projects"
WINDOWS = {"claude-opus-5-5": 1_000_000, "claude-sonnet-5-5": 1_000_000, "claude-haiku-5-5": 1_000_000,
           "claude-fable-5-1": 1_000_000, "claude-opus-5": 1_000_000, "claude-sonnet-5": 1_000_000}


def _tail_records(path: Path, max_bytes=400_000):
    """Last records of a transcript, read-only (it may be growing; partial last lines are skipped)."""
    with open(path, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - max_bytes))
        chunk = f.read().decode("utf-8", "replace")
    out = []
    for line in chunk.splitlines()[1 if size > max_bytes else 0:]:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def external_sessions(managed_ids: set, hours=8, limit=8):
    if not PROJECTS.exists():
        return []
    cutoff = time.time() - hours * 3600
    files = [p for p in PROJECTS.glob("*/*.jsonl") if p.stat().st_mtime > cutoff and p.stem not in managed_ids]
    rows = []
    for p in sorted(files, key=lambda x: -x.stat().st_mtime)[:limit]:
        try:
            recs = _tail_records(p)
        except OSError:
            continue
        last = next((r for r in reversed(recs) if r.get("type") == "assistant" and (r.get("message") or {}).get("usage")), None)
        if not last:
            continue
        if not str(last["message"].get("model", "")).startswith("claude"):
            continue  # plugin bookkeeping entries, not real Claude turns
        u = last["message"]["usage"]
        ctx = (u.get("input_tokens", 0) or 0) + (u.get("cache_read_input_tokens", 0) or 0) + (u.get("cache_creation_input_tokens", 0) or 0)
        model = last["message"].get("model", "")
        win = WINDOWS.get(model)
        cwd = next((r.get("cwd") for r in reversed(recs) if r.get("cwd")), "")
        rows.append({"session": p.stem[:8], "project": Path(cwd).name if cwd else p.parent.name[-30:], "model": model,
                     "last_activity": int(p.stat().st_mtime), "context_tokens": ctx,
                     "context_percent": round(100 * ctx / win, 1) if win else None,
                     "managed": False, "note": "read-only (started outside Sabrina)"})
    return rows


def summary(sessions) -> dict:
    managed = [s.public() for s in sessions.sessions.values() if s.state != "closed"]
    ids = {s.sdk_session_id for s in sessions.sessions.values() if s.sdk_session_id}
    active = next((s for s in managed if s["state"] in ("running", "awaiting_approval")), managed[0] if managed else None)
    return {"api": llm.usage_summary(), "managed": managed, "external": external_sessions(ids), "active": active,
            "unavailable": {"subscription_limits": "Unavailable: Claude doesn't expose plan usage windows to local tools",
                            "account_api_spend": "Unavailable: needs an Admin API key (sk-ant-admin...), see docs/CLAUDE_USAGE.md"},
            "ts": int(time.time())}


def device_summary(sessions) -> dict:
    """Compact numbers for the round screen."""
    s = summary(sessions)
    api, act = s["api"], s["active"]
    d = {"t": "usage", "api_month": round(api["month_usd"], 2), "api_limit": round(api["limit_usd"]),
         "api_today": round(api["today_usd"], 2), "api_calls": api["calls_month"]}
    if act:
        ctx = act.get("context") or {}
        u = act.get("usage") or {}
        d["session"] = {"name": act["name"][:24], "state": act["state"], "model": (act.get("model") or "")[:20],
                        "context_pct": ctx.get("percent"), "tokens_in": u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0),
                        "tokens_out": u.get("output_tokens", 0), "cost": round(act.get("cost_usd") or 0, 2)}
    return d
