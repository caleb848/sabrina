"""What Sabrina is allowed to do on this Mac. Deny by default; every switch is visible and
revocable on the dashboard. Stored in ~/.config/sabrina/permissions.json (mode 600)."""
import json
import os

from .keystore import CONF_DIR

FILE = CONF_DIR / "permissions.json"

DEFAULTS = {
    # Read-only / low-impact actions Sabrina may do when you ask, without asking again.
    "open_folders": [],              # e.g. ["Downloads"]: folders she may open in Finder
    "open_result_links": True,       # open a result's web page in your browser when you tap it
    # Things that send data off this Mac.
    "web_research": True,            # answer questions with Claude + web search (Anthropic)
    "profile_summary": True,         # include the short approved profile summary in those prompts
    # Claude Code sessions.
    "claude_sessions": True,         # start/prompt/stop companion-managed Claude Code sessions
    "claude_projects": ["~/Projects/Sabrina"],
    # Voice.
    "spoken_replies": True,
    "voice": "Samantha",
    "voice_rate": 185,
    # Hands-free conversation.
    "handsfree_follow_up_s": 30,     # call ends this long after she finishes speaking (0 = until you end it)
    "end_silence_ms": 700,           # how long a pause means "I'm done talking" during a call
}

FOLDERS = {"Downloads": "~/Downloads", "Documents": "~/Documents", "Desktop": "~/Desktop"}
VOICES = ["Samantha", "Karen", "Moira", "Flo (English (US))", "Shelley (English (US))", "Sandy (English (US))"]


def load() -> dict:
    try:
        data = json.loads(FILE.read_text())
    except (OSError, ValueError):
        data = {}
    out = dict(DEFAULTS)
    out.update({k: v for k, v in data.items() if k in DEFAULTS})
    return out


def save(perms: dict) -> dict:
    clean = {k: perms[k] for k in DEFAULTS if k in perms}
    clean["open_folders"] = [f for f in clean.get("open_folders", []) if f in FOLDERS]
    if clean.get("voice") not in VOICES:
        clean["voice"] = DEFAULTS["voice"]
    clean["voice_rate"] = max(120, min(260, int(clean.get("voice_rate", 185))))
    clean["handsfree_follow_up_s"] = max(0, min(600, int(clean.get("handsfree_follow_up_s", 30))))
    clean["end_silence_ms"] = max(300, min(2000, int(clean.get("end_silence_ms", 700))))
    CONF_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(clean, f, indent=2)
    os.replace(tmp, FILE)
    return load()
