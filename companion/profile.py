"""Caleb's full profile (private/SABRINA_USER_PROFILE.md), used locally and selectively.

The file is split into facts (one per bullet) on this Mac. For each request only the few facts that
match it are added to the prompt, never the whole file. "What do you know about me" uses the
background sections only. Caleb can hide any fact (dashboard, or "forget that ...") without
editing the original file: hidden ids live in private/profile_hidden.json.
"""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "private" / "SABRINA_USER_PROFILE.md"
HIDDEN = ROOT / "private" / "profile_hidden.json"
# Sections that are instructions or examples for Sabrina, not facts about Caleb.
NOT_FACTS = ("memory and retrieval rules", "example voice exchanges")
ABOUT_SECTIONS = ("identity", "career", "tools", "representative projects", "how sabrina should speak")
STOP = set("the a an and or of to in on for with is are be he his him i me my you your it that this what do does about "
           "know tell can could would should please sabrina".split())


def _id(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:8]


def hidden() -> set:
    try:
        return set(json.loads(HIDDEN.read_text()))
    except (OSError, ValueError):
        return set()


def _save_hidden(ids: set):
    HIDDEN.parent.mkdir(exist_ok=True)
    HIDDEN.write_text(json.dumps(sorted(ids)))
    HIDDEN.chmod(0o600)


def facts(include_hidden=False) -> list[dict]:
    if not PROFILE.exists():
        return []
    out, section = [], ""
    hid = hidden()
    for line in PROFILE.read_text().splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        m = re.match(r"^\s*(?:[-*]|\d+\.)\s+(.*)", line)
        if not m or any(section.lower().startswith(x) for x in NOT_FACTS):
            continue
        text = re.sub(r"\*\*(.+?)\*\*", r"\1", m.group(1)).strip()
        f = {"id": _id(text), "section": section, "text": text, "hidden": _id(text) in hid}
        if include_hidden or not f["hidden"]:
            out.append(f)
    return out


SYNONYMS = {"job": "career role manager", "work": "career projects", "role": "manager career", "company": "career",
            "employer": "career", "like": "enjoys interested", "interests": "interested enjoys", "hobbies": "interested enjoys",
            "live": "lives", "city": "lives london", "background": "career", "talk": "speak style", "prefer": "prefers style"}


def _words(s: str, expand=False) -> set:
    ws = {w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP and len(w) > 2}
    if expand:
        for w in list(ws):
            ws |= set(SYNONYMS.get(w, "").split())
    return ws


def relevant(query: str, k: int = 5) -> list[dict]:
    """The few facts that share meaningful words with the request (local scoring, nothing sent)."""
    q = _words(query, expand=True)
    if not q:
        return []
    scored = []
    for f in facts():
        overlap = len(q & _words(f["text"] + " " + f["section"]))
        if overlap:
            scored.append((overlap, f))
    return [f for _, f in sorted(scored, key=lambda x: -x[0])[:k]]


def about_me() -> list[dict]:
    return [f for f in facts() if any(f["section"].lower().startswith(s) for s in ABOUT_SECTIONS)]


def hide_matching(words: str) -> list[dict]:
    w = words.lower().strip()
    gone = [f for f in facts() if w and w in f["text"].lower()]
    if gone:
        _save_hidden(hidden() | {f["id"] for f in gone})
    return gone


def set_hidden(fact_id: str, value: bool):
    ids = hidden()
    (ids.add if value else ids.discard)(fact_id)
    _save_hidden(ids)
