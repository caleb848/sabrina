"""Sabrina's MacBook actions: a fixed registry of tested tools with explicit risk levels.

Nothing here runs AI-written shell text. Each tool builds its own argv (or an AppleScript that takes
its values through `on run argv`), so a spoken "search Arsenal; rm -rf ~" is just a search query.

Risk levels:
  auto     low-impact, does exactly what you asked (open/search/switch/volume...): runs at once
  confirm  creates or captures something (new folder, screenshot, new workspace): approval card first
Deleting files, sending messages/email, purchases and arbitrary commands are not tools at all.

macOS permissions (asked by macOS itself, once, for the app that runs the companion):
  - none:          `open` (URLs, apps, folders), volume, battery, front app, clipboard
  - Automation:    Chrome tab control (list/switch/reload/close), Music/Spotify play-pause
  - Accessibility: VS Code "new terminal" (sends the Ctrl+` shortcut)
  - Screen Recording: screenshots
See docs/MAC_AUTOMATION.md.
"""
import asyncio
import glob
import json
import os
import re
import subprocess
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

import psutil

from . import audit

HOME = Path.home()
CHROME = "Google Chrome"
CODE_CLI = "/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code"
PROJECT_ROOTS = [HOME / "Projects", HOME / "Documents" / "Claude Code" / "Experiments"]
PROJECT_ALIASES = {"sabrina": HOME / "Projects" / "Sabrina",
                   "knob": HOME / "Projects" / "waveshare-smart-knob"}
# Personal shortcuts ({"spoken name": "~/path"}) live in the git-ignored private/ folder.
LOCAL_ALIASES = Path(__file__).resolve().parent.parent / "private" / "project_aliases.json"
try:
    PROJECT_ALIASES.update({str(k).lower(): Path(v).expanduser()
                            for k, v in json.loads(LOCAL_ALIASES.read_text()).items()})
except (OSError, ValueError, AttributeError):
    pass


class NeedsPermission(Exception):
    def __init__(self, kind, app, how):
        super().__init__(f"macOS {kind} permission needed for {app}")
        self.kind, self.app, self.how = kind, app, how


@dataclass
class Result:
    ok: bool
    say: str
    title: str = ""
    detail: str = ""
    data: dict = field(default_factory=dict)


@dataclass
class Tool:
    name: str
    summary: str
    risk: str
    args: dict
    needs: str
    fn: object


REGISTRY: dict[str, Tool] = {}


def tool(name, summary, risk="auto", args=None, needs="none"):
    def deco(fn):
        REGISTRY[name] = Tool(name, summary, risk, args or {}, needs, fn)
        return fn
    return deco


# ---------------------------------------------------------------- helpers

def _run(argv, timeout=10) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)


def osa(script: str, *args, app="System Events") -> str:
    p = _run(["osascript", "-e", script, *[str(a) for a in args]])
    if p.returncode != 0:
        err = p.stderr.strip()
        if "-1743" in err or "Not authorized" in err:
            raise NeedsPermission("Automation", app, f"System Settings > Privacy & Security > Automation > allow control of {app}")
        if "-1719" in err or "assistive access" in err.lower() or "not allowed to send keystrokes" in err.lower():
            raise NeedsPermission("Accessibility", app, "System Settings > Privacy & Security > Accessibility > enable the app running Sabrina")
        raise RuntimeError(err or "AppleScript failed")
    return p.stdout.strip()


def front_app() -> str:
    """Frontmost app's name, without any macOS permission (visible apps are listed front to back)."""
    try:
        m = re.search(r'"([^"]+)"', _run(["lsappinfo", "visibleProcessList"]).stdout)
        return m.group(1).replace("_", " ") if m else ""
    except Exception:
        return ""


def app_running(name: str) -> bool:
    return any(p.info["name"] == name for p in psutil.process_iter(["name"]))


def installed_apps() -> dict[str, str]:
    apps = {}
    for root in ("/Applications", "/System/Applications", "/System/Applications/Utilities", str(HOME / "Applications")):
        for p in glob.glob(f"{root}/*.app"):
            apps[Path(p).stem.lower()] = p
    return apps


def find_app(name: str) -> str | None:
    want = name.lower().strip()
    aliases = {"chrome": "google chrome", "vs code": "visual studio code", "vscode": "visual studio code",
               "code": "visual studio code", "teams": "microsoft teams", "settings": "system settings",
               "finder": "finder", "terminal": "terminal"}
    want = aliases.get(want, want)
    apps = installed_apps()
    if want == "finder":
        return "/System/Library/CoreServices/Finder.app"
    if want in apps:
        return apps[want]
    hits = [k for k in apps if want in k]
    return apps[sorted(hits, key=len)[0]] if hits else None


def resolve_project(name: str) -> Path | None:
    key = name.lower().strip().removesuffix(" project").strip()
    if key in PROJECT_ALIASES and PROJECT_ALIASES[key].exists():
        return PROJECT_ALIASES[key]
    for root in PROJECT_ROOTS:
        for d in sorted(root.glob("*")):
            if d.is_dir() and key.replace(" ", "") in d.name.lower().replace("-", "").replace(" ", ""):
                return d
    return None


FOCUS_TAB = """on run argv
set want to item 1 of argv
tell application "Google Chrome"
repeat 20 times
set wi to 0
repeat with w in windows
set wi to wi + 1
set ti to 0
repeat with t in tabs of w
set ti to ti + 1
if (URL of t) starts with want then
set active tab index of w to ti
set index of w to 1
activate
return "ok"
end if
end repeat
end repeat
delay 0.15
end repeat
return "missing"
end tell
end run"""


def chrome_open_url(url: str):
    """Opens url in a new Chrome tab, then brings that exact tab's window to the front.
    (macOS `open` can drop the tab into a background Chrome window when several are open.)"""
    p = _run(["open", "-a", CHROME, url])
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip() or "couldn't open Chrome")
    try:  # needs Automation for Chrome; without it the tab still opens, just maybe not in front
        prefix = url.split("#")[0][:200]
        _run(["osascript", "-e", FOCUS_TAB, prefix], timeout=6)
    except Exception:
        pass


# ---------------------------------------------------------------- Chrome

@tool("google_search", "Search Google in a new Chrome tab", args={"query": "what to search"})
def google_search(query: str):
    q = query.strip().strip("\"'.")
    chrome_open_url("https://www.google.com/search?q=" + urllib.parse.quote_plus(q))
    return Result(True, f"Searching {q}.", "Google search", q)


@tool("open_url", "Open a web address in a new Chrome tab", args={"url": "https:// address"})
def open_url(url: str):
    if not re.match(r"^https?://", url):
        url = "https://" + url.lstrip("/")
    chrome_open_url(url)
    return Result(True, "Opened it in Chrome.", "Opened in Chrome", urllib.parse.urlparse(url).netloc)


@tool("youtube", "Open YouTube (optionally searching)", args={"query": "optional search"})
def youtube(query: str = ""):
    url = "https://www.youtube.com/" + (f"results?search_query={urllib.parse.quote_plus(query)}" if query else "")
    chrome_open_url(url)
    return Result(True, "YouTube's up." if not query else f"Searching YouTube for {query}.", "YouTube", query or "Home")


@tool("chrome_open", "Open Google Chrome")
def chrome_open():
    _run(["open", "-a", CHROME])
    return Result(True, "Chrome's open.", "Chrome", "In front")


@tool("chrome_new_tab", "Open a new Chrome tab", needs="Automation (Chrome)")
def chrome_new_tab():
    osa('tell application "Google Chrome"\nactivate\nif (count of windows) = 0 then make new window\n'
        'tell front window to make new tab\nend tell', app=CHROME)
    return Result(True, "New tab.", "New tab", "Chrome")


@tool("chrome_tabs", "List the tabs in Chrome's front window", needs="Automation (Chrome)")
def chrome_tabs():
    out = osa('tell application "Google Chrome"\nif (count of windows) = 0 then return ""\n'
              'set w to front window\nset r to (active tab index of w as text) & linefeed\n'
              'repeat with t in tabs of w\nset r to r & (title of t) & linefeed\nend repeat\nreturn r\nend tell', app=CHROME)
    lines = out.splitlines()
    if not lines:
        return Result(True, "Chrome has no windows open.", "No tabs", "")
    active, titles = int(lines[0]), lines[1:]
    return Result(True, f"You have {len(titles)} tabs. You're on {titles[active - 1][:60]}.", f"{len(titles)} tabs",
                  titles[active - 1][:80], {"titles": titles, "active": active})


@tool("chrome_switch_tab", "Switch Chrome tab (previous, next or a number)", args={"which": "previous | next | 1-9"},
      needs="Automation (Chrome)")
def chrome_switch_tab(which: str = "previous"):
    which = str(which).lower()
    expr = {"previous": "i - 1", "prev": "i - 1", "back": "i - 1", "next": "i + 1"}.get(which, which if which.isdigit() else "i - 1")
    title = osa('tell application "Google Chrome"\nactivate\nset w to front window\nset n to count of tabs of w\n'
                f'set i to active tab index of w\nset j to {expr}\nif j < 1 then set j to n\nif j > n then set j to 1\n'
                'set active tab index of w to j\nreturn title of active tab of w\nend tell', app=CHROME)
    return Result(True, "Switched.", "Switched tab", title[:80])


@tool("chrome_reload", "Refresh the current Chrome tab", needs="Automation (Chrome)")
def chrome_reload():
    osa('tell application "Google Chrome" to reload active tab of front window', app=CHROME)
    return Result(True, "Refreshed.", "Refreshed", "Chrome")


@tool("chrome_close_tab", "Close the current Chrome tab", needs="Automation (Chrome)")
def chrome_close_tab():
    title = osa('tell application "Google Chrome"\nset t to active tab of front window\nset n to title of t\n'
                'close t\nreturn n\nend tell', app=CHROME)
    return Result(True, "Closed it.", "Closed tab", title[:80])


@tool("chrome_back", "Go back in the current Chrome tab", needs="Automation (Chrome)")
def chrome_back():
    osa('tell application "Google Chrome" to go back active tab of front window', app=CHROME)
    return Result(True, "Back.", "Back", "Chrome")


# ---------------------------------------------------------------- apps, files

@tool("open_app", "Open or bring an installed app to the front", args={"name": "app name"})
def open_app(name: str):
    path = find_app(name)
    if not path:
        return Result(False, f"I couldn't find an app called {name}.", "App not found", name)
    _run(["open", "-a", path])
    return Result(True, f"{Path(path).stem}'s up.", Path(path).stem, "In front")


@tool("open_folder", "Open a folder in Finder (Downloads, Documents, Desktop, a project)", args={"name": "folder"})
def open_folder(name: str, allowed: list | None = None):
    std = {"downloads": HOME / "Downloads", "documents": HOME / "Documents", "desktop": HOME / "Desktop"}
    p = std.get(name.lower()) or resolve_project(name)
    if not p:
        return Result(False, f"I don't know a folder called {name}.", "Folder not found", name)
    if p.name.lower() in std and allowed is not None and p.name not in allowed:
        return Result(False, f"I'm not allowed to open {p.name} yet. You can allow it on the dashboard.",
                      "Not allowed yet", f"Allow Open {p.name}")
    _run(["open", str(p)])
    return Result(True, f"Opened {p.name}.", f"Opened {p.name}", "Finder")


@tool("search_files", "Find files by name in your projects", args={"query": "words in the file name"})
def search_files(query: str):
    hits = []
    for root in PROJECT_ROOTS:
        out = _run(["mdfind", "-onlyin", str(root), "-name", query], timeout=8).stdout.splitlines()
        hits += [h for h in out if "/node_modules/" not in h and "/." not in h and "/.venv/" not in h]
    hits = hits[:8]
    if not hits:
        return Result(True, f"I couldn't find files named {query} in your projects.", "No files found", query)
    return Result(True, f"Found {len(hits)}. The first is {Path(hits[0]).name}.", f"{len(hits)} files", Path(hits[0]).name,
                  {"files": hits})


@tool("create_folder", "Create a new folder inside ~/Projects", risk="confirm", args={"name": "folder name"})
def create_folder(name: str):
    clean = re.sub(r"[^A-Za-z0-9 _.-]", "", name).strip()[:60]
    if not clean:
        return Result(False, "That folder name doesn't work.", "Bad name", name)
    p = HOME / "Projects" / clean
    p.mkdir(parents=True, exist_ok=True)
    _run(["open", str(p)])
    return Result(True, f"Made {clean} in Projects.", "Folder created", f"~/Projects/{clean}")


@tool("clipboard_copy", "Copy text to the clipboard", args={"text": "text"})
def clipboard_copy(text: str):
    subprocess.run(["pbcopy"], input=text.encode(), check=True)
    return Result(True, "Copied.", "Copied", text[:60])


@tool("screenshot", "Take a screenshot to the Desktop", risk="confirm", needs="Screen Recording")
def screenshot():
    path = HOME / "Desktop" / f"Sabrina screenshot {time.strftime('%Y-%m-%d at %H.%M.%S')}.png"
    p = _run(["screencapture", "-x", str(path)], timeout=15)
    if p.returncode != 0 or not path.exists():
        raise NeedsPermission("Screen Recording", "the app running Sabrina",
                              "System Settings > Privacy & Security > Screen & System Audio Recording")
    return Result(True, "Screenshot's on your Desktop.", "Screenshot saved", path.name)


# ---------------------------------------------------------------- sound, media, system

def _volume() -> int:
    return int(osa("output volume of (get volume settings)") or 0)


@tool("volume", "Set or change the Mac's volume", args={"level": "0-100, up, down, mute, unmute"})
def volume(level="up"):
    lv = str(level).lower()
    if lv in ("mute", "unmute"):
        osa(f"set volume output muted {'true' if lv == 'mute' else 'false'}")
        return Result(True, "Muted." if lv == "mute" else "Sound's back.", lv.capitalize(), "")
    cur = _volume()
    new = cur + 15 if lv == "up" else cur - 15 if lv == "down" else int(re.sub(r"\D", "", lv) or cur)
    new = max(0, min(100, new))
    osa(f"set volume output volume {new}")
    return Result(True, f"Volume {new}.", f"Volume {new}%", "")


@tool("media_play_pause", "Play or pause Music or Spotify", needs="Automation (Music/Spotify)")
def media_play_pause():
    for app in ("Spotify", "Music"):
        if app_running(app):
            osa(f'tell application "{app}" to playpause', app=app)
            return Result(True, "Done.", "Play / pause", app)
    return Result(False, "Music and Spotify aren't open.", "Nothing playing", "")


@tool("system_info", "Battery, CPU, memory and the app in front")
def system_info():
    batt = _run(["pmset", "-g", "batt"]).stdout
    m = re.search(r"(\d+)%;\s*([^;]+);", batt)
    pct, state = (int(m.group(1)), m.group(2).strip()) if m else (None, "")
    cpu = psutil.cpu_percent(interval=0.3)
    mem = psutil.virtual_memory().percent
    app = front_app()
    say = (f"Battery's at {pct} percent, {state}. " if pct is not None else "") + f"CPU {cpu:.0f} percent, memory {mem:.0f}."
    return Result(True, say, f"Battery {pct}%" if pct is not None else "System", f"CPU {cpu:.0f}% - RAM {mem:.0f}%",
                  {"battery": pct, "battery_state": state, "cpu": cpu, "mem": mem, "front_app": app})


# ---------------------------------------------------------------- VS Code

def code_cli(*args):
    p = _run([CODE_CLI, *args], timeout=20)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip() or "VS Code didn't open")


@tool("vscode_open", "Open VS Code (optionally on a project)", args={"project": "Sabrina, Knob, ..."})
def vscode_open(project: str = ""):
    if not project:
        _run(["open", "-a", "Visual Studio Code"])
        return Result(True, "VS Code's up.", "VS Code", "")
    p = resolve_project(project)
    if not p:
        return Result(False, f"I don't know a project called {project}.", "Project not found", project)
    code_cli(str(p))
    return Result(True, f"Opened {p.name} in VS Code.", "VS Code", p.name, {"path": str(p)})


@tool("vscode_open_file", "Open a file in VS Code", args={"path": "file path"})
def vscode_open_file(path: str):
    p = Path(path).expanduser()
    if not any(str(p.resolve()).startswith(str(r)) for r in PROJECT_ROOTS):
        return Result(False, "I only open files from your projects.", "Not allowed", p.name)
    code_cli("-r", str(p))
    return Result(True, f"Opened {p.name}.", "VS Code", p.name)


@tool("vscode_terminal", "Open a new terminal in VS Code", needs="Accessibility")
def vscode_terminal():
    _run(["open", "-a", "Visual Studio Code"])
    time.sleep(0.6)
    osa('tell application "System Events" to keystroke "`" using {control down, shift down}', app="System Events")
    return Result(True, "New terminal's open in VS Code.", "VS Code terminal", "")


# ---------------------------------------------------------------- run

def describe():
    return [{"name": t.name, "summary": t.summary, "risk": t.risk, "args": t.args, "needs": t.needs} for t in REGISTRY.values()]


async def run(name: str, args: dict | None, approver=None, **ctx) -> Result:
    t = REGISTRY.get(name)
    if not t:
        return Result(False, "I can't do that one yet.", "Unknown action", name)
    args = {k: v for k, v in (args or {}).items() if k in t.args}
    if t.risk == "confirm":
        if not approver or not await approver(title=f"{t.summary}?", detail=", ".join(f"{k}: {v}" for k, v in args.items()) or t.summary,
                                              approve_label="Do it", deny_label="Cancel", kicker="Mac action"):
            audit.record("mac.denied", tool=name, args=args)
            return Result(False, "Okay, I won't.", "Cancelled", t.summary)
    if name == "open_folder":
        args["allowed"] = ctx.get("allowed_folders", [])
    try:
        res = await asyncio.to_thread(t.fn, **args)
    except NeedsPermission as e:
        audit.record("mac.permission_needed", tool=name, kind=e.kind, app=e.app)
        return Result(False, f"macOS needs your OK first: {e.kind} for {e.app}.", f"{e.kind} needed", e.how,
                      {"permission": e.kind, "how": e.how})
    except Exception as e:
        audit.record("mac.error", tool=name, args=args, error=str(e))
        return Result(False, "Hmm, that didn't work.", "Didn't work", str(e)[:80])
    audit.record("mac.action", tool=name, args={k: v for k, v in args.items() if k != "allowed"}, ok=res.ok, result=res.detail)
    return res
