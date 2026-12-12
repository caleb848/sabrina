"""Companion-managed Claude Code sessions (Claude Agent SDK, streaming mode).

Only sessions started here are "managed": we hold their process, so we can report their real
state and interrupt exactly that one (ClaudeSDKClient.interrupt(), the SDK's supported stop).
Sessions you run yourself in a terminal or VS Code are not touched and are not reported as ours.

Permissions: each session loads the project's own .claude/settings.json (a tight allowlist:
read/search, edits inside the project, ./sabrina build, git diff/status). Anything else, including
./sabrina deploy (flashing), goes through can_use_tool -> an approval on the device and dashboard.
"""
import asyncio
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient, PermissionResultAllow,
                              PermissionResultDeny, ResultMessage, TextBlock, ToolUseBlock)

from . import audit

TRANSCRIPTS = Path(__file__).resolve().parent.parent / "logs" / "sessions"

STATES = ("starting", "running", "awaiting_approval", "idle", "stopped", "error", "closed")


@dataclass
class Managed:
    id: str
    name: str
    cwd: str
    state: str = "starting"
    last: str = "Starting..."
    started: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    sdk_session_id: str | None = None
    prompts: int = 0
    log: list = field(default_factory=list)
    client: ClaudeSDKClient | None = None
    task: asyncio.Task | None = None
    cost_usd: float = 0.0
    model: str = ""
    usage: dict = field(default_factory=dict)       # cumulative tokens from ResultMessage.usage
    context: dict = field(default_factory=dict)     # from ClaudeSDKClient.get_context_usage()
    last_error: str = ""

    def public(self, with_log=False):
        d = {"id": self.id, "name": self.name, "cwd": self.cwd, "state": self.state, "last": self.last,
             "started": self.started, "updated": self.updated, "prompts": self.prompts,
             "sdk_session_id": self.sdk_session_id, "cost_usd": round(self.cost_usd, 4), "model": self.model,
             "usage": self.usage, "context": self.context, "last_error": self.last_error, "managed": True,
             "duration_s": round(time.time() - self.started)}
        if with_log:
            d["log"] = self.log[-200:]
        return d


def describe_tool(name: str, inp: dict) -> str:
    """Short, safe description of a tool call for the device screen."""
    path = inp.get("file_path") or inp.get("path") or inp.get("notebook_path") or ""
    base = Path(path).name if path else ""
    if name in ("Edit", "MultiEdit", "Write", "NotebookEdit"):
        return f"Editing {base}" if base else "Editing a file"
    if name == "Read":
        return f"Reading {base}" if base else "Reading"
    if name in ("Grep", "Glob"):
        return "Searching the code"
    if name == "Bash":
        cmd = (inp.get("command") or "").strip().splitlines()[0] if inp.get("command") else ""
        cmd = re.sub(r"\s+", " ", cmd)
        return f"Running {cmd[:48]}" if cmd else "Running a command"
    if name in ("WebSearch", "WebFetch"):
        return "Looking something up"
    if name == "TodoWrite":
        return "Planning the steps"
    return f"Using {name}"


class SessionManager:
    def __init__(self, approver, on_change, projects):
        """approver(title, detail, approve_label, deny_label, danger) -> awaitable bool."""
        self.approver = approver
        self.on_change = on_change
        self.projects = projects
        self.sessions: dict[str, Managed] = {}

    # ------------------------------------------------------------ queries
    def list(self):
        return [s.public() for s in sorted(self.sessions.values(), key=lambda s: -s.started) if s.state != "closed"]

    def get(self, sid):
        return self.sessions.get(sid)

    def find(self, words: str):
        """Best match for a spoken name ("the sabrina project session")."""
        live = [s for s in self.sessions.values() if s.state != "closed"]
        words = words.lower()
        hits = [s for s in live if any(w in words for w in re.findall(r"[a-z0-9]+", s.name.lower()) if len(w) > 2)]
        if len(hits) == 1:
            return hits[0], None
        busy = [s for s in live if s.state in ("running", "awaiting_approval")]
        if not hits and len(busy) == 1:
            return busy[0], None
        if not hits and len(live) == 1:
            return live[0], None
        return None, (hits or live)

    # ------------------------------------------------------------ lifecycle
    def _allowed_cwd(self, cwd: str) -> str:
        p = Path(cwd).expanduser().resolve()
        for proj in self.projects():
            root = Path(proj).expanduser().resolve()
            if p == root or root in p.parents:
                return str(p)
        raise PermissionError(f"{p} is not an authorised project (dashboard > Permissions)")

    async def start(self, name: str, cwd: str, prompt: str | None = None) -> Managed:
        cwd = self._allowed_cwd(cwd)
        s = Managed(id=uuid.uuid4().hex[:8], name=name[:40], cwd=cwd)
        self.sessions[s.id] = s

        async def can_use_tool(tool, inp, ctx):
            return await self._permission(s, tool, inp, ctx)

        opts = ClaudeAgentOptions(
            cwd=cwd,
            permission_mode="acceptEdits",       # edits inside the project; everything else asks
            setting_sources=["project"],         # the project's CLAUDE.md + .claude/settings.json only
            can_use_tool=can_use_tool,
            system_prompt={"type": "preset", "preset": "claude_code",
                           "append": ("You were started by Sabrina, Caleb's desk assistant, as a managed session. "
                                      "Keep status lines short. Flashing firmware needs Caleb's approval on the device. "
                                      "Use the Read, Grep and Glob tools to look around and the Edit tool to change files "
                                      "(pre-approved); use Bash only for `./sabrina build` (exactly that, no pipes) and `./sabrina deploy`.")},
        )
        s.client = ClaudeSDKClient(options=opts)
        audit.record("claude.session.start", id=s.id, name=s.name, cwd=cwd)
        try:
            await s.client.connect()
        except Exception as e:
            self._set(s, "error", f"Couldn't start Claude Code: {e}")
            raise
        self._set(s, "idle", "Ready")
        self._log(s, {"t": time.time(), "kind": "text",
                      "text": "Session started. Waiting for a prompt from Sabrina or the dashboard."})
        if prompt:
            await self.prompt(s.id, prompt)
        return s

    async def prompt(self, sid: str, text: str):
        s = self.sessions[sid]
        if s.state in ("running", "awaiting_approval"):
            raise RuntimeError(f"'{s.name}' is busy; stop it first or wait")
        if s.state in ("closed", "error") or not s.client:
            raise RuntimeError(f"'{s.name}' isn't running")
        s.prompts += 1
        self._log(s, {"t": time.time(), "kind": "prompt", "text": text[:2000]})
        audit.record("claude.session.prompt", id=s.id, text=text)
        self._set(s, "running", "Thinking...")
        await s.client.query(text)
        s.task = asyncio.create_task(self._consume(s))

    async def _consume(self, s: Managed):
        try:
            async for msg in s.client.receive_response():
                if isinstance(msg, AssistantMessage):
                    s.model = getattr(msg, "model", "") or s.model
                    for b in msg.content:
                        if isinstance(b, ToolUseBlock):
                            what = describe_tool(b.name, b.input or {})
                            self._log(s, {"t": time.time(), "kind": "tool", "tool": b.name, "text": what,
                                          "input": {k: (str(v)[:600]) for k, v in (b.input or {}).items()}})
                            self._set(s, "running", what)
                        elif isinstance(b, TextBlock) and b.text.strip():
                            self._log(s, {"t": time.time(), "kind": "text", "text": b.text[:4000]})
                            first = b.text.strip().splitlines()[0]
                            self._set(s, s.state, first[:90])
                elif isinstance(msg, ResultMessage):
                    s.sdk_session_id = msg.session_id
                    s.cost_usd += msg.total_cost_usd or 0
                    for k, v in (msg.usage or {}).items():
                        if isinstance(v, (int, float)):
                            s.usage[k] = s.usage.get(k, 0) + v
                    for mid, mu in (msg.model_usage or {}).items():
                        s.model = s.model or mid
                        cw = mu.get("contextWindow") if isinstance(mu, dict) else getattr(mu, "contextWindow", None)
                        if cw:
                            s.context["window"] = cw
                    if msg.is_error:
                        s.last_error = (msg.result or "")[:200]
                    await self._refresh_context(s)
                    interrupted = s.state == "stopping" or msg.subtype == "error_during_execution"
                    if interrupted:
                        self._set(s, "stopped", "Stopped. History kept; you can send it a new prompt.")
                    elif msg.is_error:
                        self._set(s, "error", (msg.result or "Claude Code reported an error")[:120])
                    else:
                        summary = (msg.result or "Done").strip().splitlines()[0][:120]
                        self._set(s, "idle", summary)
                    self._log(s, {"t": time.time(), "kind": "result", "subtype": msg.subtype,
                                  "text": (msg.result or "")[:4000], "cost_usd": msg.total_cost_usd})
                    audit.record("claude.session.turn_end", id=s.id, subtype=msg.subtype, state=s.state)
        except Exception as e:
            self._set(s, "error", f"Session error: {e}"[:120])
            audit.record("claude.session.error", id=s.id, error=str(e))

    async def _refresh_context(self, s: Managed):
        try:
            cu = await asyncio.wait_for(s.client.get_context_usage(), 5)
            d = cu if isinstance(cu, dict) else getattr(cu, "__dict__", {})
            tot = d.get("totalTokens") or d.get("total_tokens")
            mx = d.get("maxTokens") or d.get("max_tokens") or s.context.get("window")
            if tot is not None:
                s.context.update({"used": tot, "window": mx, "percent": round(100 * tot / mx, 1) if mx else None})
        except Exception as e:
            s.context.setdefault("note", f"unavailable ({type(e).__name__})")

    async def interrupt(self, sid: str, timeout: float = 20) -> bool:
        """Gracefully interrupt ONE managed session and confirm it stopped."""
        s = self.sessions[sid]
        if s.state not in ("running", "awaiting_approval") or not s.client:
            return True
        audit.record("claude.session.interrupt", id=s.id, name=s.name)
        s.state = "stopping"
        await s.client.interrupt()
        if s.task:
            try:
                await asyncio.wait_for(asyncio.shield(s.task), timeout)
            except asyncio.TimeoutError:
                self._set(s, "error", "Didn't confirm the stop in time")
                return False
        return s.state == "stopped" or s.state == "idle"

    async def close(self, sid: str):
        s = self.sessions[sid]
        if s.state in ("running", "awaiting_approval"):
            await self.interrupt(sid)
        if s.client:
            await s.client.disconnect()
        self._set(s, "closed", "Closed")

    async def interrupt_all(self):
        for sid, s in list(self.sessions.items()):
            if s.state in ("running", "awaiting_approval"):
                await self.interrupt(sid)

    # ------------------------------------------------------------ permissions
    async def _permission(self, s: Managed, tool: str, inp: dict, ctx):
        what = ctx.title or describe_tool(tool, inp)
        detail = ""
        if tool == "Bash":
            detail = (inp.get("command") or "")[:300]
        elif inp.get("file_path"):
            detail = inp["file_path"]
        flashing = tool == "Bash" and re.search(r"\./sabrina\s+(deploy|flash|restore)|esptool|write[-_]flash", detail or "")
        title = "Flash new firmware to Sabrina?" if flashing else what
        if flashing:
            detail = "Claude built new firmware for your request. Flashing restarts Sabrina for about a minute. " \
                     "Recovery: ./sabrina restore (docs/RECOVERY.md)."
        prev = s.state
        self._set(s, "awaiting_approval", f"Needs your OK: {title}"[:90])
        ok = await self.approver(title=title, detail=detail, approve_label="Flash" if flashing else "Allow",
                                 deny_label="Not now" if flashing else "Deny", danger=bool(flashing),
                                 kicker=f"Claude Code ({s.name})")
        audit.record("claude.session.permission", id=s.id, tool=tool, detail=detail, approved=ok)
        if s.state == "awaiting_approval":
            self._set(s, "running" if ok else prev if prev != "awaiting_approval" else "running",
                      ("Approved: " if ok else "Denied: ") + title[:70])
        if ok:
            return PermissionResultAllow()
        return PermissionResultDeny(message="Caleb denied this on the device/dashboard.")

    def transcript_path(self, s: Managed) -> Path:
        TRANSCRIPTS.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "-", s.name.lower()).strip("-")
        return TRANSCRIPTS / f"{time.strftime('%Y%m%d', time.localtime(s.started))}-{slug}-{s.id}.md"

    def _log(self, s: Managed, e: dict):
        """Keeps the entry for the dashboard and appends it to the live Markdown transcript (open in VS Code)."""
        s.log.append(e)
        path = self.transcript_path(s)
        new = not path.exists()
        ts = time.strftime("%H:%M:%S", time.localtime(e.get("t", time.time())))
        k = e.get("kind")
        if k == "prompt":
            line = f"\n### {ts} You asked\n\n{e['text']}\n"
        elif k == "tool":
            cmd = e.get("input", {}).get("command")
            line = f"- `{ts}` **{e['text']}**" + (f"\n  ```\n  {cmd}\n  ```" if cmd else "") + "\n"
        elif k == "result":
            line = f"\n**{ts} Turn finished** ({e.get('subtype')})\n\n{e.get('text', '')}\n"
        else:
            line = f"\n{e.get('text', '')}\n"
        with open(path, "a") as f:
            if new:
                f.write(f"# Claude Code session: {s.name}\n\nManaged by Sabrina. Project: `{s.cwd}`. Session id `{s.id}`. "
                        "This file updates live.\n")
            f.write(line)

    def _set(self, s: Managed, state: str, last: str):
        s.state = state
        s.last = last
        s.updated = time.time()
        self.on_change(s)
