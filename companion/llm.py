"""Sabrina's own Anthropic API access: key, model routing, streaming, spending ledger.

- The API key lives only in the macOS Keychain (service "sabrina-anthropic"). It never goes to the
  device, into the project, or into logs. Set it with `./sabrina api-key` (typed in Terminal).
- Every call is recorded in ~/.config/sabrina/api_usage.jsonl with tokens and an ESTIMATED cost from
  Anthropic's published per-token prices (below). The monthly limit in ~/.config/sabrina/api.json is
  enforced before each call. Anthropic's own billing is the source of truth; account-wide usage needs
  an Admin API key (see docs/CLAUDE_USAGE.md).

Routing: fast chat + Mac tool calls -> Claude Haiku 5.5; web research -> Claude Sonnet 5.5 with the
server-side web search/fetch tools; coding stays in Claude Code sessions (sessions.py).
"""
import json
import os
import time
from datetime import datetime
from pathlib import Path

import anthropic
import keyring

from .keystore import CONF_DIR

KEY_SERVICE, KEY_ACCOUNT = "sabrina-anthropic", "api-key"
API_CONF = CONF_DIR / "api.json"
LEDGER = CONF_DIR / "api_usage.jsonl"

FAST, SMART, CODER = "claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"
# USD per million tokens (Anthropic first-party list prices; Haiku 5.5 rates apply to prompts up to 100K).
PRICES = {
    FAST: {"in": 0.10, "out": 0.50, "cache_read": 0.01, "cache_write": 0.125},
    SMART: {"in": 2.00, "out": 10.00, "cache_read": 0.20, "cache_write": 2.50},
    CODER: {"in": 4.00, "out": 20.00, "cache_read": 0.20, "cache_write": 5.00},
}
WEB_SEARCH_USD = 0.01  # per search ($10 per 1,000)
EFFORTS = ("low", "medium", "high", "xhigh", "max")


class BudgetExceeded(Exception):
    pass


def get_key():
    return keyring.get_password(KEY_SERVICE, KEY_ACCOUNT)


def set_key(key: str):
    keyring.set_password(KEY_SERVICE, KEY_ACCOUNT, key)


def delete_key():
    try:
        keyring.delete_password(KEY_SERVICE, KEY_ACCOUNT)
    except keyring.errors.PasswordDeleteError:
        pass


def load_conf() -> dict:
    try:
        c = json.loads(API_CONF.read_text())
    except (OSError, ValueError):
        c = {}
    return {"monthly_limit_usd": float(c.get("monthly_limit_usd", 50.0)), "enabled": bool(c.get("enabled", True)),
            # Caleb asked for Sonnet at maximum effort (2026-12-12): deeper answers, slower and pricier per call.
            "smart_effort": c.get("smart_effort", "max") if c.get("smart_effort") in EFFORTS else "max"}


def save_conf(conf: dict) -> dict:
    CONF_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    c = load_conf()
    if "monthly_limit_usd" in conf:
        c["monthly_limit_usd"] = max(0.0, min(1000.0, float(conf["monthly_limit_usd"])))
    if "enabled" in conf:
        c["enabled"] = bool(conf["enabled"])
    if conf.get("smart_effort") in EFFORTS:
        c["smart_effort"] = conf["smart_effort"]
    API_CONF.write_text(json.dumps(c, indent=2))
    os.chmod(API_CONF, 0o600)
    return c


def cost_of(model: str, usage) -> float:
    p = PRICES.get(model, PRICES[SMART])
    get = (lambda k: getattr(usage, k, 0) or 0) if not isinstance(usage, dict) else (lambda k: usage.get(k, 0) or 0)
    c = (get("input_tokens") * p["in"] + get("output_tokens") * p["out"] +
         get("cache_read_input_tokens") * p["cache_read"] + get("cache_creation_input_tokens") * p["cache_write"]) / 1e6
    stu = getattr(usage, "server_tool_use", None) if not isinstance(usage, dict) else usage.get("server_tool_use")
    searches = (getattr(stu, "web_search_requests", 0) if stu is not None and not isinstance(stu, dict)
                else (stu or {}).get("web_search_requests", 0)) or 0
    return c + searches * WEB_SEARCH_USD


def record(model: str, route: str, usage, latency_ms: float):
    stu = getattr(usage, "server_tool_use", None)
    entry = {"ts": datetime.now().isoformat(timespec="seconds"), "model": model, "route": route,
             "input": usage.input_tokens, "output": usage.output_tokens,
             "cache_read": getattr(usage, "cache_read_input_tokens", 0) or 0,
             "cache_write": getattr(usage, "cache_creation_input_tokens", 0) or 0,
             "searches": (getattr(stu, "web_search_requests", 0) or 0) if stu else 0,
             "cost_usd": round(cost_of(model, usage), 6), "latency_ms": round(latency_ms)}
    CONF_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(LEDGER, "a") as f:
        f.write(json.dumps(entry) + "\n")
    os.chmod(LEDGER, 0o600)
    return entry


def ledger(month: str | None = None):
    try:
        rows = [json.loads(x) for x in LEDGER.read_text().splitlines() if x.strip()]
    except OSError:
        return []
    return [r for r in rows if not month or r["ts"].startswith(month)]


def usage_summary() -> dict:
    """Sabrina's own API spending (this key, this Mac), estimated from list prices."""
    now = datetime.now()
    month, today = now.strftime("%Y-%m"), now.strftime("%Y-%m-%d")
    rows = ledger(month)
    by_model = {}
    for r in rows:
        m = by_model.setdefault(r["model"], {"calls": 0, "input": 0, "output": 0, "cache_read": 0, "cost_usd": 0.0})
        m["calls"] += 1
        for k in ("input", "output", "cache_read"):
            m[k] += r[k]
        m["cost_usd"] = round(m["cost_usd"] + r["cost_usd"], 6)
    conf = load_conf()
    spent = round(sum(r["cost_usd"] for r in rows), 4)
    return {"key_set": bool(get_key()), "enabled": conf["enabled"], "limit_usd": conf["monthly_limit_usd"],
            "month_usd": spent, "today_usd": round(sum(r["cost_usd"] for r in rows if r["ts"].startswith(today)), 4),
            "remaining_usd": round(max(0.0, conf["monthly_limit_usd"] - spent), 4), "calls_month": len(rows),
            "by_model": by_model, "recent": rows[-12:], "estimated": True}


def check_budget():
    conf = load_conf()
    if not conf["enabled"]:
        raise BudgetExceeded("Sabrina's API use is switched off on the dashboard")
    if usage_summary()["month_usd"] >= conf["monthly_limit_usd"]:
        raise BudgetExceeded(f"This month's Sabrina API limit (${conf['monthly_limit_usd']:.0f}) is used up")


def client() -> anthropic.AsyncAnthropic | None:
    key = get_key()
    return anthropic.AsyncAnthropic(api_key=key, max_retries=2, timeout=60.0) if key else None


async def check_access() -> dict:
    """Which of Sabrina's models this key can use (GET /v1/models; free, no tokens)."""
    c = client()
    if not c:
        return {"ok": False, "error": "no API key in the Keychain (run ./sabrina api-key)"}
    try:
        ids = [m.id async for m in c.models.list(limit=100)]
    except anthropic.AuthenticationError:
        return {"ok": False, "error": "the key was rejected (invalid or revoked)"}
    except anthropic.APIConnectionError:
        return {"ok": False, "error": "couldn't reach api.anthropic.com"}
    want = {"fast": FAST, "smart": SMART, "coder": CODER}
    return {"ok": True, "models": {k: (v, v in ids) for k, v in want.items()}, "available": len(ids)}


async def verify_call() -> dict:
    """One tiny Haiku request: proves the key can actually spend (and costs a fraction of a cent)."""
    check_budget()
    c = client()
    t = time.perf_counter()
    r = await c.messages.create(model=FAST, max_tokens=20, thinking={"type": "disabled"},
                                output_config={"effort": "low"},
                                messages=[{"role": "user", "content": "Reply with just: ok"}])
    ms = (time.perf_counter() - t) * 1000
    entry = record(FAST, "verify", r.usage, ms)
    return {"reply": "".join(b.text for b in r.content if b.type == "text"), "latency_ms": round(ms), "cost_usd": entry["cost_usd"]}
