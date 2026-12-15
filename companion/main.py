"""Sabrina's Mac companion: device link, voice, request router, approvals, Claude sessions, dashboard.

Run with ./sabrina companion. Everything listens on 127.0.0.1 only; the Mac makes the outgoing,
encrypted connection to the device, so nothing on this Mac is exposed to the network.
"""
import asyncio
import hmac
import json
import os
import re
import secrets
import signal
import subprocess
import time
import unicodedata
import uuid
from collections import deque
from pathlib import Path

from aiohttp import WSMsgType, web

from . import audit, keystore, llm, mac, permissions, research, usage, voice
from .assistant import KNOWN_SITES, SCREEN_Q, Brain, direct_command, forget, load_memory, page_command, remember, screen_command
from . import screen
from .trace import Trace, recent as recent_traces
from .link import KIND_AUDIO, KIND_STREAM, DeviceLink, LinkError
from .listen import Listener
from .sessions import SessionManager
from .tts import SabrinaVoice, intro_text as tts_intro_text

RESEARCH_WORDS = re.compile(r"^(find|look for|shop for|get me)\b|\b(price|prices|under \$|cheapest|deals?|in stock|news|weather|score|scores|reviews?)\b", re.I)

ROOT = Path(__file__).resolve().parent.parent
PORTS = range(8765, 8771)
LOCK_FILE = keystore.CONF_DIR / "companion.lock"


def friendly_link_error(e) -> str:
    """Plain-English reason for the dashboard (the raw error is kept in the audit log)."""
    msg = str(e) or type(e).__name__
    if "busy" in msg:
        return "Sabrina is connected to another companion on this or another Mac"
    if "reset by peer" in msg or "Errno 54" in msg:
        return "Sabrina refused the connection (another companion may be connected, or she is restarting)"
    if "not paired" in msg:
        return "Sabrina isn't paired with this Mac (run ./sabrina setup)"
    if "prove" in msg:
        return "The device at that address doesn't hold this Mac's key (re-pair with ./sabrina setup)"
    if "timed out" in msg.lower() or "TimeoutError" in msg or "Errno 60" in msg:
        return "No answer from sabrina.local (is she powered and on Wi-Fi?)"
    if "nodename" in msg or "Errno 8" in msg:
        return "sabrina.local isn't on the network right now"
    if "0 bytes read" in msg or "stopped answering" in msg:
        return "The connection dropped; reconnecting"
    return msg
SABRINA_PROJECT = str(Path.home() / "Projects" / "Sabrina")

THEME_WORDS = {"teal": "teal", "cyan": "teal", "aqua": "teal", "turquoise": "teal", "violet": "violet",
               "purple": "violet", "lilac": "violet", "lavender": "violet", "coral": "coral", "orange": "coral",
               "peach": "coral", "mono": "mono", "monochrome": "mono", "grey": "mono", "gray": "mono", "silver": "mono"}
DESTRUCTIVE = re.compile(r"\b(delete|remove|erase|wipe|trash|format|empty|rm)\b", re.I)


def ascii_text(s: str, limit: int) -> str:
    """The device fonts are ASCII: fold accents, quotes and dashes."""
    s = (s or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace("–", "-").replace("—", " - ").replace("…", "...").replace(" ", " ")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= limit else s[: limit - 3].rstrip() + "..."


# "Introduce yourself" gets her fixed script (companion/intro.txt), word for word.
INTRO_ASK = re.compile(r"\b(introduce (?:yourself|you|herself)|tell (?:them|us|everyone|people|the world|linkedin) "
                       r"(?:about yourself|who you are)|say (?:hi|hello) to (?:everyone|the world|linkedin|them|the camera))\b", re.I)
# "Start a new conversation" clears the chat turns only; remembered facts and the profile are kept.
NEW_CONVO = re.compile(r"\b(start (?:a |the )?(?:new|fresh) conversation|(?:a |the )?new conversation|fresh start|start (?:over|fresh)|"
                       r"reset (?:the |our |this )?(?:conversation|chat)|reset your memory|clear (?:the |our |this )?(?:conversation|chat)|"
                       r"forget (?:this|our|the) conversation)\b", re.I)

class Companion:
    def __init__(self):
        self.dev = keystore.load_device()
        self.key = keystore.get_key(self.dev)
        self.perms = permissions.load()
        self.link: DeviceLink | None = None
        self.link_state = "starting"
        self.link_error = ""
        self.device_status: dict = {}
        self.device_seen = 0.0          # when the last status arrived (0 = never this run)
        self.loop_lag_ms = 0.0          # event-loop responsiveness (speech models run in threads)
        self.last_rx = 0.0
        self.locked = False
        self.approvals: dict[str, dict] = {}
        self.ws_clients: set = set()
        self.capture = None            # current push-to-talk capture
        self.request_task: asyncio.Task | None = None
        self.card_urls: list[str] = []
        self.followed: str | None = None   # Claude session whose progress the device is showing
        self.firmware = {"stage": None}
        self.events = deque(maxlen=150)
        self.config_waiters: dict[int, asyncio.Future] = {}
        self._cfg_id = 0
        self.sessions = SessionManager(self.ask_approval, self.on_session_change,
                                       lambda: self.perms["claude_projects"])
        self.tts = SabrinaVoice(on_event=self.on_tts_event)
        self.brain = Brain(self)
        self.listener = Listener(self)
        self.trace: Trace | None = None
        self.mac_recent: deque = deque(maxlen=20)
        self.loop = None
        self.speech = {"stt": "waiting", "tts": "waiting"}
        self.token = secrets.token_urlsafe(24)
        self.port = None
        audit.on_record(lambda e: self.broadcast({"type": "audit", "entry": e}))

    # ------------------------------------------------------------------ dashboard events
    def broadcast(self, ev: dict):
        ev.setdefault("ts", time.time())
        if ev.get("type") != "audit":
            self.events.append(ev)
        dead = []
        for ws in self.ws_clients:
            try:
                asyncio.get_event_loop().create_task(ws.send_json(ev))
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.ws_clients.discard(ws)

    def snapshot(self):
        return {"link": {"state": self.link_state, "error": self.link_error, "host": self.link.host if self.link else None,
                         "paired": bool(self.key), "mac_name": self.dev.get("mac_name"),
                         "last_ip": self.dev.get("ip")},
                "device": self.device_status, "device_seen": self.device_seen, "now": time.time(),
                "loop_lag_ms": round(self.loop_lag_ms, 1), "speech": self.speech,
                "locked": self.locked, "perms": self.perms,
                "voices": permissions.VOICES, "folders": list(permissions.FOLDERS),
                "sessions": self.sessions.list(),
                "approvals": [{k: v for k, v in a.items() if k != "future"} for a in self.approvals.values()],
                "firmware": self.firmware, "events": list(self.events)[-60:], "audit": audit.tail(40),
                "latency": recent_traces()[:15], "listen": self.listener.public(), "mac_recent": list(self.mac_recent)[:12],
                "api": llm.usage_summary(), "api_conf": llm.load_conf(), "memory": load_memory(),
                "profile": __import__("companion.profile", fromlist=["facts"]).facts(include_hidden=True)}

    # ------------------------------------------------------------------ device link
    async def device_send(self, obj: dict):
        if self.link and self.link_state == "linked":
            try:
                await self.link.send_json(obj)
                return True
            except Exception:
                pass
        return False

    async def device_loop(self):
        backoff = 1
        while True:
            if self.locked:
                self.link_state = "paused"
                await asyncio.sleep(1)
                continue
            if not self.key:
                self.dev = keystore.load_device()
                self.key = keystore.get_key(self.dev)
                if not self.key:
                    self.link_state, self.link_error = "not paired", "Run ./sabrina setup"
                    await asyncio.sleep(3)
                    continue
            link = DeviceLink(self.key, self.dev.get("mac_name", "Mac"))
            self.link_state = "connecting"
            self.broadcast({"type": "link", "state": self.link_state})
            try:
                host = await link.connect([self.dev.get("ip"), "sabrina.local"])
                self.link, self.link_state, self.link_error, backoff = link, "linked", "", 1
                self.last_rx = time.time()
                if self.dev.get("ip") != host:
                    self.dev["ip"] = host
                    keystore.save_device(self.dev)
                audit.record("device.linked", host=host, fw=link.fw)
                self.broadcast({"type": "link", "state": "linked", "host": host})
                await self.push_sessions()
                tasks = [asyncio.create_task(self.recv_loop(link)), asyncio.create_task(self.ping_loop(link))]
                done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for t in pending:
                    t.cancel()
                for t in done:
                    if t.exception():
                        raise t.exception()
            except (LinkError, OSError, asyncio.IncompleteReadError, asyncio.TimeoutError, ConnectionError) as e:
                self.link_error = friendly_link_error(e)
                self.link_error_raw = str(e) or type(e).__name__
            finally:
                was = self.link_state
                self.link, self.link_state = None, "offline"
                await link.close()
                if was == "linked":
                    audit.record("device.unlinked", reason=getattr(self, "link_error_raw", self.link_error))
                    self.capture = None
                self.broadcast({"type": "link", "state": "offline", "error": self.link_error})
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 8)

    async def ping_loop(self, link: DeviceLink):
        while True:
            await link.send_json({"t": "ping", "epoch": int(time.time())})
            await asyncio.sleep(2)
            if time.time() - self.last_rx > 8:
                raise LinkError("device stopped answering")

    async def recv_loop(self, link: DeviceLink):
        while True:
            kind, msg = await link.recv()
            self.last_rx = time.time()
            if kind == KIND_STREAM:
                self.listener.feed(msg)
                continue
            if kind == KIND_AUDIO:
                if self.capture and len(self.capture["pcm"]) < 16000 * 2 * 35:
                    self.capture["pcm"] += msg
                continue
            await self.on_device_message(msg)

    async def on_device_message(self, m: dict):
        t = m.get("t")
        if t in ("hello", "status"):
            first = t == "hello"
            self.device_status = m
            self.device_seen = time.time()
            self.broadcast({"type": "device", "status": m})
            if first and self.firmware.get("stage") == "flashing":
                self.firmware = {"stage": "done", "built": m.get("built"), "fw": m.get("fw")}
                self.broadcast({"type": "firmware", **self.firmware})
                await self.device_send({"t": "assist", "state": "done", "title": "Updated",
                                        "detail": f"Firmware built {m.get('built', '')[5:16]}"})
                await self.say("And I'm back, with fresh firmware!")
        elif t == "pong":
            pass
        elif t == "wake":  # held the screen in hands-free mode: wake her without the wake word
            self.start_request(self.listener.start_call(time.time(), quiet=True, via="touch"), keep_running=True)
        elif t == "voice.start":
            self.tts.stop()
            self.capture = {"id": m.get("id"), "pcm": bytearray(), "rate": m.get("rate", 16000), "t0": time.time(),
                            "target": m.get("target", "")}
            self.broadcast({"type": "voice", "state": "listening"})
        elif t == "voice.end":
            cap, self.capture = self.capture, None
            if cap and cap["id"] == m.get("id"):
                cap["t_end"], cap["device_ms"] = time.time(), m.get("ms")
                self.start_request(self.handle_voice(bytes(cap["pcm"]), cap["rate"], cap))
        elif t == "voice.cancel":
            self.capture = None
            self.broadcast({"type": "voice", "state": "cancelled"})
        elif t == "request.cancel":
            if self.request_task and not self.request_task.done():
                self.request_task.cancel()
                audit.record("request.cancelled", via="device")
            self.tts.stop()
        elif t == "approval.response":
            a = self.approvals.get(m.get("id"))
            if a and not a["future"].done():
                a["future"].set_result(bool(m.get("approve")))
                a["answered_via"] = "device"
        elif t == "session.stop":
            self.start_request(self.stop_session(m.get("id"), confirmed=True), keep_running=True)
        elif t == "mac.run":
            name = m.get("tool", "")
            if name in mac.REGISTRY and mac.REGISTRY[name].risk == "auto":
                tr = self.new_trace("device", f"[{name}]")
                tr.route = "mac." + name
                self.start_request(self.run_mac(name, m.get("args") or {}, tr), keep_running=True)
        elif t == "session.new":
            self.start_request(self.start_session_by_words("start"), keep_running=True)
        elif t == "sessions.refresh":
            await self.push_sessions()
        elif t == "result.open":
            await self.open_result(int(m.get("index", 0)))
        elif t == "config.result":
            f = self.config_waiters.pop(m.get("id"), None)
            if f and not f.done():
                f.set_result(m)
        elif t == "config":
            self.device_status.setdefault("config", {}).update(m.get("config", {}))
            audit.record("device.setting_changed", source=m.get("source"), config=m.get("config"))
            self.broadcast({"type": "device", "status": self.device_status})

    async def set_device_config(self, patch: dict) -> dict:
        self._cfg_id += 1
        fut = asyncio.get_event_loop().create_future()
        self.config_waiters[self._cfg_id] = fut
        if not await self.device_send({"t": "config", "id": self._cfg_id, "patch": patch}):
            self.config_waiters.pop(self._cfg_id, None)
            raise RuntimeError("Sabrina isn't connected")
        r = await asyncio.wait_for(fut, 5)
        if not r.get("ok"):
            raise ValueError(r.get("error", "rejected"))
        self.device_status["config"] = r.get("config", {})
        audit.record("device.config", patch=patch)
        return r["config"]

    # ------------------------------------------------------------------ replies
    async def assist(self, state, title="", detail="", progress=-1):
        await self.device_send({"t": "assist", "state": state, "title": ascii_text(title, 48),
                                "detail": ascii_text(detail, 90), "progress": progress})
        self.broadcast({"type": "assist", "state": state, "title": title, "detail": detail})

    def _voice_ready(self):
        vol = (self.device_status.get("config") or {}).get("volume", 80) / 100
        self.tts.volume = max(0.1, min(1.0, vol))
        self.tts.fallback_voice = self.perms.get("voice", "Samantha")
        return bool(self.perms.get("spoken_replies"))

    def _reply_to_device(self, text: str):
        if self.loop and text:
            asyncio.ensure_future(self.device_send({"t": "reply", "text": ascii_text(text, 90)}))

    def speak(self, text: str):
        """Say a whole reply (Voice A, streamed)."""
        if text:
            self.broadcast({"type": "say", "text": text})
            self._reply_to_device(text)
            if self._voice_ready():
                self.tts.say(text)

    def speak_stream(self, delta: str):
        """Text arriving from a streaming model: spoken sentence by sentence."""
        self._reply_buf = getattr(self, "_reply_buf", "") + delta
        self.broadcast({"type": "say_delta", "text": delta})
        if self._voice_ready():
            self.tts.feed(delta)

    def speak_flush(self):
        self.tts.flush()
        self._reply_to_device(getattr(self, "_reply_buf", ""))
        self._reply_buf = ""

    async def say(self, text):
        self.speak(text)

    def on_tts_event(self, kind, info):
        """Called from the voice thread."""
        if not self.loop:
            return
        def handle():
            tr = self.trace
            if kind == "first_audio" and tr:
                tr.mark("first_audio")
                tr.facts.setdefault("voice_engine", info.get("engine"))
            if kind == "idle":
                self.listener.note_tts_idle()
                if tr and "first_audio" in tr.marks and "handled" in tr.marks:  # not while still working
                    tr.mark("speech_done")
                    tr.close()
                self.broadcast({"type": "speech", "speaking": False})
                asyncio.ensure_future(self.device_send({"t": "speaking", "on": False}))
            elif kind == "first_audio":
                self.broadcast({"type": "speech", "speaking": True})
                asyncio.ensure_future(self.device_send({"t": "speaking", "on": True}))
        self.loop.call_soon_threadsafe(handle)

    def start_request(self, coro, keep_running=False):
        if not keep_running and self.request_task and not self.request_task.done():
            self.request_task.cancel()
        task = asyncio.create_task(self._guard(coro))
        if not keep_running:
            self.request_task = task
        return task

    async def _guard(self, coro):
        try:
            await coro
        except asyncio.CancelledError:
            await self.assist("idle")
        except Exception as e:
            audit.record("request.error", error=str(e))
            await self.assist("error", "That didn't work", str(e)[:90])
            await self.say("Hmm, that didn't work. Sorry!")

    # ------------------------------------------------------------------ requests
    async def handle_voice(self, pcm: bytes, rate: int, cap: dict | None = None):
        tr = self.new_trace("voice")
        secs = len(pcm) / 2 / rate
        rms, peak = voice.pcm_stats(pcm)
        tr.facts.update({"audio_s": round(secs, 2), "peak": peak})
        if cap and cap.get("t_end"):
            # how long after the device stopped talking the last audio reached the Mac
            tr.facts["transfer_lag_ms"] = max(0, round(((cap["t_end"] - cap["t0"]) - (cap.get("device_ms") or secs * 1000) / 1000) * 1000))
        self.broadcast({"type": "voice", "state": "received", "seconds": round(secs, 2), "rms": round(rms), "peak": peak})
        if secs < 0.4 or peak < 250:
            await self.assist("error", "I heard nothing", "Hold the screen while you talk")
            tr.close()
            return
        await self.assist("thinking", "Thinking", "Transcribing...")
        text = await voice.transcribe_pcm(pcm, rate)
        tr.mark("stt")
        tr.text = text
        audit.record("voice.transcript", seconds=round(secs, 1), text=text)
        if not text:
            await self.assist("error", "I didn't catch that", "Try again a little closer")
            tr.close()
            return
        await self.device_send({"t": "voice.ack", "text": ascii_text(text, 80)})
        self.broadcast({"type": "heard", "text": text})
        target = (cap or {}).get("target", "")
        if target.startswith("session:") and self.sessions.get(target[8:]):
            # dictated on the device's Claude Code page: goes straight to that session
            tr.route = "claude.dictate"
            sid = target[8:]
            try:
                self.followed = sid
                await self.sessions.prompt(sid, text)
                self.speak("Sent to Claude Code.")
            except RuntimeError as e:
                await self.assist("error", "Session busy", str(e)[:80])
            tr.mark("handled")
            return
        await self.handle_request(text, "voice", tr)

    def new_trace(self, source, text=""):
        if self.trace and not self.trace.closed:
            self.trace.close()
        self.trace = Trace(source, text)
        return self.trace

    async def handle_request(self, text: str, source: str, tr: Trace | None = None):
        tr = tr or self.new_trace(source, text)
        try:
            await self._route(text, source, tr)
        finally:
            tr.mark("handled")
            self.broadcast({"type": "trace", "trace": tr.public()})
            if not self.tts.speaking:
                tr.close()
            else:  # closes when her voice finishes (on_tts_event); safety net:
                self.loop.call_later(30, tr.close)

    async def _route(self, text: str, source: str, tr: Trace):
        audit.record("request", source=source, text=text)
        if self.locked:
            await self.assist("error", "Sabrina is paused", "Resume her on the Mac dashboard")
            return
        clean = re.sub(r"^\s*(hey\s+)?sabrina[,.!]?\s*", "", text, flags=re.I).strip()
        low = clean.lower().rstrip("?.! ")
        theme = next((THEME_WORDS[w] for w in re.findall(r"[a-z]+", low) if w in THEME_WORDS), None)
        mentions_code = re.search(r"\b(claude|code|firmware|source|flash|deploy|build)\b", low)
        def route(name):
            tr.route = name
            tr.mark("routed")
        if INTRO_ASK.search(low):
            route("chat.intro")
            script = tts_intro_text()
            await self.assist("done", "Hi, I'm Sabrina!", "Caleb's AI companion")
            self.brain.history.append({"role": "user", "content": clean})
            self.brain.history.append({"role": "assistant", "content": script})
            self.brain.last_reply = script
            return self.speak(script)
        if NEW_CONVO.search(low):
            route("chat.new_conversation")
            self.brain.new_conversation()
            audit.record("chat.new_conversation", source=source)
            await self.assist("done", "Fresh start", "Chat cleared - saved memories kept")
            return self.speak("Fresh start! What's on your mind?")

        m = re.search(r"\b(?:ask|tell|get|have)\s+claude(?:\s+code)?\s+(?:to\s+)?(.+)", clean, re.I)
        if m:
            route("claude.prompt")
            return await self.ask_claude(m.group(1).strip())
        if theme and re.search(r"\b(theme|accent|colou?r|look|ring)\b", low) and not mentions_code:
            route("theme")
            return await self.change_theme(theme)
        stop_words = re.search(r"\b(stop|interrupt|cancel|halt|kill|end)\b", low)
        if stop_words and (re.search(r"\b(session|claude)\b", low) or self.sessions.find(low)[0]):
            route("claude.stop")
            return await self.stop_session_by_words(low)
        if re.search(r"\b(start|open|begin|new|launch)\b", low) and re.search(r"\bclaude\b", low) and "session" in low:
            route("claude.start")
            if re.search(r"vs ?code|visual studio", low):
                return await self.vscode_claude_session()
            return await self.start_session_by_words(clean)
        if re.search(r"\bclaude\b", low) and re.search(r"\b(doing|working|status|up to|busy)\b", low):
            route("claude.status")
            return await self.claude_status()
        if re.search(r"what (do )?you know about me", low):
            route("memory.about")
            return await self.about_me()
        m = re.match(r"^remember (?:that )?(.+)$", clean, re.I)
        if m:
            route("memory.add")
            remember(m.group(1))
            await self.assist("done", "Remembered", m.group(1)[:80])
            return self.speak("Got it, I'll remember that.")
        m = re.match(r"^forget (?:that |about )?(.+)$", clean, re.I)
        if m:
            route("memory.forget")
            gone = forget(m.group(1))
            await self.assist("done", "Forgotten" if gone else "Nothing to forget", m.group(1)[:80])
            return self.speak("Done, it's gone." if gone else "I didn't have anything like that saved.")
        if re.match(r"^(repeat that|say that again|what did you (just )?say)$", low):
            route("repeat")
            return self.speak(self.brain.last_reply or "I haven't said anything yet!")
        if DESTRUCTIVE.search(low):
            route("refused")
            audit.record("action.refused", text=text, reason="destructive request by voice")
            await self.assist("error", "I won't do that", "Deleting needs you to pick exact files on the Mac")
            return self.speak("I won't delete anything from a voice command. Pick the exact files on your Mac and I can help from there.")
        if re.search(r"\bopen\b.*\b(sabrina )?dashboard\b", low):
            route("mac.dashboard")
            mac.chrome_open_url(f"http://127.0.0.1:{self.port}/?t={self.token}")
            await self.assist("done", "Dashboard", "Opened in Chrome")
            return self.speak("Here's your dashboard.")
        m2 = re.match(r"^(.+?)\s+(?:and|then)\s+(.+)$", clean, re.I)
        first = await asyncio.to_thread(screen_command, m2.group(1)) if m2 else None
        if first and first[0] == "open_site":      # "open ProjectSignal and click Active Projects"
            route("screen.open_site+page")
            if not await self.screen_nav(first[0], first[1], tr):
                return     # the open step failed and she said why; don't act on some other page
            pc = page_command(m2.group(2))
            if not (pc and await self.page_nav(pc, tr)):
                await self.brain.screen_answer(m2.group(2), tr)
            return
        cmd = direct_command(clean)
        if cmd:
            route("mac." + cmd[0])
            return await self.run_mac(cmd[0], cmd[1], tr, ack=cmd[2])
        sc = await asyncio.to_thread(screen_command, clean)
        if sc:
            route("screen." + sc[0])
            return await self.screen_nav(sc[0], sc[1], tr)
        if re.search(r"\bbest result\b", low):
            route("research.open_best")
            q = re.sub(r"(search the web|and )?(open )?(the )?best result( for)?", "", clean, flags=re.I).strip() or clean
            data = await self.brain.research(q, tr, web=True, open_page=False)
            url = next((i.get("url") for i in data.get("items", []) if i.get("url", "").startswith("http")), None)
            if url:
                mac.chrome_open_url(url)
            return
        pc = page_command(clean) if mac.front_app() == "Google Chrome" else None
        if pc:
            route("page." + pc[0])
            if await self.page_nav(pc, tr):
                return
            route("screen.answer")   # nothing on the page matched: let Haiku look and decide
            await self.brain.screen_answer(clean, tr)
            return
        if SCREEN_Q.search(low):
            route("screen.answer")
            await self.brain.screen_answer(clean, tr)
            if not self.tts.speaking:
                await self.assist("idle")
            return
        if RESEARCH_WORDS.search(low):
            route("research")
            self.speak("Looking that up.")
            return await self.brain.research(clean, tr, web=True)
        route("chat")
        await self.assist("thinking", "Thinking", ascii_text(clean, 80))
        await self.brain.chat(clean, tr)
        if not self.tts.speaking:
            await self.assist("idle")

    async def run_mac(self, name: str, args: dict, tr: Trace, ack: str | None = None, speak=True):
        if ack and speak:
            self.speak(ack)
        await self.assist("working", "On it", mac.REGISTRY[name].summary if name in mac.REGISTRY else name)
        res = await mac.run(name, args, approver=self.ask_approval, allowed_folders=self.perms.get("open_folders", []))
        tr.mark("action_done")
        entry = {"ts": time.strftime("%H:%M:%S"), "tool": name, "args": args, "ok": res.ok, "title": res.title,
                 "detail": res.detail, "ms": tr.marks.get("action_done")}
        self.mac_recent.appendleft(entry)
        self.broadcast({"type": "mac", "entry": entry, "data": res.data})
        await self.device_send({"t": "mac.recent", "items": [{"title": ascii_text(e["title"], 28), "ok": e["ok"],
                                                               "ts": e["ts"]} for e in list(self.mac_recent)[:5]]})
        await self.assist("done" if res.ok else "error", res.title or ("Done" if res.ok else "Didn't work"), res.detail)
        tr.mark("device_updated")
        if speak and res.say and not (ack and res.ok and len(res.say) < 18):
            self.speak(res.say)
        return res

    async def screen_nav(self, action: str, arg: str, tr: Trace):
        """Direct page navigation; only confirms after it actually happened."""
        try:
            if action == "open_site":
                self.speak("On it!")
                home = KNOWN_SITES.get(arg)
                tabs = await asyncio.to_thread(screen.chrome_tabs) if home else []
                tab = next((t for t in tabs if t["url"].startswith(home)), None) if home else \
                    await asyncio.to_thread(screen.find_tab, arg)
                if tab:
                    at_home = not home or tab["url"].split("#")[0].rstrip("/") == home.rstrip("/")
                    await asyncio.to_thread(screen.activate_tab, tab, "" if at_home else home)   # "open X" = X's home page
                    title = tab["title"]
                else:
                    await asyncio.to_thread(mac.chrome_open_url, home)
                    title = arg.title()
                await asyncio.to_thread(screen.wait_ready)
                tr.mark("action_done")
                self.brain.page_note = title
                await self.assist("done", "Opened", ascii_text(title, 60))
                self.speak(f"{arg.title()} is up.")
                return True
            if action == "scroll":
                r = await asyncio.to_thread(screen.scroll, arg)
                tr.mark("action_done")
                moved = r.get("moved", 0)
                await self.assist("done", "Scrolled" if moved else "Can't scroll further", f"{arg}")
                return self.speak("Okay!" if moved else "That's as far as it goes.")
            if action == "nth_result":
                info = await asyncio.to_thread(screen.search_result, int(arg))
                if not info.get("found"):
                    await self.assist("error", "No search results here", "Search first, then ask")
                    return self.speak("I don't see search results on this page.")
                self.speak(f"Opening {info['title'][:60]}.")
                await asyncio.to_thread(screen.click, info["title"])
                tr.mark("action_done")
                await self.assist("done", "Opened", ascii_text(info["title"], 60))
                self.brain.page_note = info["title"]
                audit.record("screen.first_result", title=info["title"], url=info["url"])
        except screen.PageError as e:
            await self.assist("error", "Can't do that", str(e)[:80])
            self.speak(f"I can't do that yet: {e}.")

    async def page_nav(self, pc, tr: Trace, depth=0) -> bool:
        """Direct page action on the visible Chrome tab, verified by re-reading. False = nothing matched."""
        kind, arg, rest = pc
        try:
            if kind == "click":
                info = await asyncio.to_thread(screen.find_element, arg)
                if not info.get("found"):
                    return False
                if screen.needs_approval(info) and not await self.ask_approval(
                        title=f'Click "{info["text"][:50]}"?', detail="It may change, send or delete something.",
                        approve_label="Click", deny_label="Cancel", kicker="Page action"):
                    self.speak("Okay, I won't.")
                    return True
                before = await asyncio.to_thread(screen.location)
                await asyncio.to_thread(screen.click, arg)
                await asyncio.sleep(0.7)
                after = await asyncio.to_thread(screen.location)
                tr.mark("action_done")
                moved = after["url"] != before["url"]
                full = info["text"].split(" | ")[0]
                i = full.lower().find(arg.lower())   # say what he asked for, not the tile's numbers too
                label = full[i:i + len(arg)] if i >= 0 else re.split(r"\s+[+\d]", full)[0][:50]
                await self.assist("done", "Opened" if moved else "Clicked", ascii_text(label, 60))
                self.brain.page_note = f"{after['title']} ({after['url']})"
                audit.record("page.click", target=label, url_changed=moved, url=after["url"])
                if not rest:
                    self.speak(f"Here's {label}." if moved else f"Clicked {label}.")
            elif kind == "scroll_to":
                r = await asyncio.to_thread(screen.scroll_to, arg)
                if not r.get("found") and len(arg.split()) > 1:   # "scenario mode" vs a heading "Scenario"
                    r = await asyncio.to_thread(screen.scroll_to, arg.split()[0])
                if not r.get("found"):
                    return False
                tr.mark("action_done")
                await self.assist("done", "Scrolled to", ascii_text(r["text"], 60))
                if not rest:
                    self.speak(f"Here's {r['text'][:40]}.")
            elif kind == "persist":
                before = await asyncio.to_thread(screen.form_state)
                if not before:
                    self.speak("There's nothing editable on this page to check.")
                    return True
                if not await self.ask_approval(title="Reload to check what's saved?",
                                               detail="Anything this page hasn't saved will reset.",
                                               approve_label="Reload", deny_label="Cancel", kicker="Page check"):
                    self.speak("Okay, I'll leave the page as it is.")
                    return True
                url = (await asyncio.to_thread(screen.location))["url"]
                await asyncio.to_thread(screen.reload_page)
                await asyncio.to_thread(screen.wait_ready)
                after = await asyncio.to_thread(screen.form_state)
                tr.mark("action_done")
                changed = [(k, v, after.get(k, "gone")) for k, v in before.items() if after.get(k) != v]
                audit.record("page.persist_check", url=url, fields=len(before), changed=changed[:10])
                if changed:
                    k, was, now = changed[0]
                    more = f", plus {len(changed) - 1} other setting{'s' if len(changed) > 2 else ''}" if len(changed) > 1 else ""
                    await self.assist("done", "Not saved", ascii_text(f"{k}: {was} -> {now}", 60))
                    self.speak(f"It didn't stick. After a reload, {k.lower()} went from {was} back to {now}{more}. "
                               "So this page doesn't save those changes; they only last until the tab reloads.")
                else:
                    await self.assist("done", "Same after reload", f"{len(before)} fields checked")
                    self.speak(f"After a reload, all {len(before)} settings read the same as before, so either they're "
                               "saved or they were already the defaults.")
                return True
            elif kind == "delay":
                n = int(arg) if str(arg).isdigit() else 3
                btn = await asyncio.to_thread(screen.find_element, f"+{n} days")
                how = ""
                if btn.get("found") and btn["text"].strip().lower() == f"+{n} days":
                    await asyncio.to_thread(screen.click, f"+{n} days")
                    await asyncio.sleep(0.3)
                    if await asyncio.to_thread(screen.field_value, "Delay in business days") == str(n):
                        how = f"pressed +{n} days"
                if not how:   # no preset button for n (or it didn't take): move the slider itself
                    r = await asyncio.to_thread(screen.set_value, "delay in business days", n)
                    if not r.get("found"):
                        return False
                    if await asyncio.to_thread(screen.field_value, "Delay in business days") != str(n):
                        await self.assist("error", "Scenario didn't change", "")
                        self.speak("I tried to set the delay, but the page didn't take it.")
                        return True
                    how = f"set the delay slider to {n}"
                await asyncio.sleep(0.3)
                tr.mark("action_done")
                audit.record("page.scenario", delay_days=n, how=how)
                await self.assist("done", "Scenario", f"{n}-day delay applied")
                rest = rest or (f"I just {how} in the scenario simulator. From the scenario result on the page: which milestone "
                                f"is slipping, and what does a {n}-day delay do to the launch date and the plan?")
            if rest:
                nxt = page_command(rest)
                if nxt and depth < 3 and await self.page_nav(nxt, tr, depth + 1):
                    return True
                await self.brain.screen_answer(rest, tr)
            return True
        except screen.PageError as e:
            await self.assist("error", "Can't do that", str(e)[:80])
            self.speak(f"I can't do that yet: {e}.")
            return True

    async def show_results(self, rid: str, data: dict, open_page: bool):
        items, self.card_urls = [], []
        for it in data.get("items", [])[:3]:
            price = (it.get("price") or "").strip()
            items.append({"title": ascii_text(it.get("title", ""), 60), "value": ascii_text(price, 12),
                          "unit": "CAD" if price.startswith("$") else "",
                          "meta": ascii_text(f"{it.get('store', '')} - {it.get('availability', '')}", 70)})
            self.card_urls.append(it.get("url", ""))
        await self.device_send({"t": "card", "header": ascii_text(data.get("header", "Answer"), 40), "items": items,
                                "text": ascii_text(data.get("text", ""), 240)})
        if self.trace:
            self.trace.mark("device_updated")
        audit.record("research.result", question=data.get("question"), items=data.get("items", []), checked=data.get("checked"))
        self.broadcast({"type": "card", "question": data.get("question"), "data": data, "rid": rid})
        if open_page:
            mac.chrome_open_url(f"http://127.0.0.1:{self.port}/results/{rid}?t={self.token}")

    async def claude_tool(self, op: str, text: str, session: str) -> str:
        if op == "status":
            return json.dumps(self.sessions.list()[:5])
        if op == "stop":
            s, _ = self.sessions.find(session.lower() or "session")
            if not s:
                return "no matching managed session"
            await self.stop_session(s.id, confirmed=False)
            return f"stop requested for {s.name}"
        if op == "start":
            s = await self.sessions.start("Sabrina project", SABRINA_PROJECT)
            return f"started {s.name}"
        await self.ask_claude(text)
        return "sent to Claude Code; progress shows on the device"

    async def vscode_claude_session(self):
        """Open VS Code on the project and start a real managed Claude Code session whose live
        transcript is open in an editor tab (the extension has no supported external API)."""
        await self.assist("working", "Opening VS Code", "Sabrina project")
        res = await mac.run("vscode_open", {"project": "Sabrina"})
        if not self.perms.get("claude_sessions"):
            return await self.assist("error", "Not allowed", "Claude sessions are off in the dashboard")
        s = await self.sessions.start("Sabrina project", SABRINA_PROJECT)
        await asyncio.to_thread(mac.code_cli, "-r", str(self.sessions.transcript_path(s)))
        await self.assist("done", "Claude Code ready", "Live session open in VS Code")
        self.speak("VS Code's open, and a fresh Claude Code session is ready. What should it work on?")

    async def about_me(self):
        """From the full local profile (background sections only) + things he asked her to remember."""
        from . import profile
        if not self.perms.get("profile_summary"):
            await self.assist("done", "Not much!", "Personal context is off in the dashboard")
            return self.speak("Honestly, not much. Personal context is switched off on the dashboard.")
        facts = [f["text"] for f in profile.about_me()] + [m["text"] for m in load_memory()]
        tr = self.trace or self.new_trace("voice")
        blocks = [{"type": "text", "text": "Facts Caleb approved for Sabrina (his private profile; use only these):\n- " + "\n- ".join(facts)}]
        await self.assist("thinking", "About you", f"{len(facts)} things I know")
        self.broadcast({"type": "about_me", "facts": facts})
        await self.brain.chat("What do you know about me? Give a warm, accurate 3-4 sentence summary from those facts only, "
                              "then say I can ask you to forget anything.", tr, context_blocks=blocks, effort="low")

    async def change_theme(self, theme: str):
        await self.set_device_config({"theme": theme})
        label = theme.capitalize()
        await self.assist("done", f"Theme: {label}", "Runtime setting - no reflash needed")
        await self.say(f"Done! I'm {label.lower()} now. Cute, right?")

    async def claude_status(self):
        items = self.sessions.list()
        await self.push_sessions()
        await self.device_send({"t": "page", "page": "sessions"})
        await self.assist("idle")
        if not items:
            await self.say("I'm not running any Claude Code sessions right now. Sessions you started yourself "
                           "in Terminal or VS Code aren't managed by me, so I can't see them.")
            return
        parts = []
        for s in items[:3]:
            state = {"running": "is working", "awaiting_approval": "needs your OK", "idle": "is idle",
                     "stopped": "is stopped", "error": "hit an error", "starting": "is starting"}.get(s["state"], s["state"])
            parts.append(f"{s['name']} {state}: {s['last']}")
        await self.say(". ".join(parts))

    async def stop_session_by_words(self, words: str):
        s, options = self.sessions.find(words)
        if not s:
            await self.device_send({"t": "page", "page": "sessions"})
            names = ", ".join(x.name for x in (options or [])) or "none"
            await self.say(f"Which session? I manage: {names}." if options else "I'm not running any Claude sessions.")
            return
        await self.stop_session(s.id, confirmed=False)

    async def stop_session(self, sid: str, confirmed: bool):
        s = self.sessions.get(sid)
        if not s:
            return
        if s.state not in ("running", "awaiting_approval"):
            await self.assist("done", f"{s.name}", "Already not running")
            await self.say(f"{s.name} isn't running right now.")
            return
        if not confirmed and not await self.ask_approval(title=f'Stop "{s.name}"?',
                                                         detail="Interrupts only this Claude Code session. Its history is kept.",
                                                         approve_label="Stop", deny_label="Keep", danger=True,
                                                         kicker="Claude Code"):
            await self.assist("idle")
            return
        await self.assist("working", "Stopping", s.name)
        ok = await self.sessions.interrupt(sid)
        if ok:
            await self.assist("done", "Stopped", s.name)
            await self.say(f"Stopped {s.name}. Its history is kept.")
        else:
            await self.assist("error", "Couldn't confirm the stop", s.name)

    async def start_session_by_words(self, text: str):
        if not self.perms.get("claude_sessions"):
            await self.assist("error", "Not allowed", "Claude sessions are off in the dashboard")
            return
        s = await self.sessions.start("Sabrina project", SABRINA_PROJECT)
        await self.assist("done", "Claude Code ready", s.name)
        await self.say("I started a Claude Code session on the Sabrina project. What should it do?")

    async def ask_claude(self, instruction: str):
        if not self.perms.get("claude_sessions"):
            await self.assist("error", "Not allowed", "Claude sessions are off in the dashboard")
            return
        s = next((x for x in self.sessions.sessions.values()
                  if x.cwd == SABRINA_PROJECT and x.state in ("idle", "stopped")), None)
        if not s:
            await self.assist("working", "Starting Claude Code", "Sabrina project")
            s = await self.sessions.start("Sabrina project", SABRINA_PROJECT)
        prompt = (f"Caleb asked by voice, through Sabrina: \"{instruction}\"\n\n"
                  "This is the Sabrina firmware project (see CLAUDE.md, including the note on colour changes). "
                  "Make the change in the source code with the Edit tool. "
                  "Run ./sabrina build to check it compiles. If the change should appear on the device, run "
                  "./sabrina deploy (that asks Caleb for approval on the device before flashing). Finish with one "
                  "short plain sentence saying what changed.")
        self.followed = s.id
        await self.assist("working", "Claude is coding", ascii_text(instruction, 80))
        await self.say("On it! I've handed that to Claude Code. Watch my screen for progress.")
        await self.sessions.prompt(s.id, prompt)

    async def open_result(self, index: int):
        if not (0 <= index < len(self.card_urls)) or not self.card_urls[index].startswith(("https://", "http://")):
            return
        if not self.perms.get("open_result_links"):
            await self.device_send({"t": "toast", "text": "Opening links is off in the dashboard"})
            return
        subprocess.run(["open", self.card_urls[index]], check=False)
        audit.record("action.open_url", url=self.card_urls[index])
        await self.device_send({"t": "toast", "text": "Opened on your Mac"})

    # ------------------------------------------------------------------ approvals
    async def ask_approval(self, title, detail="", approve_label="Approve", deny_label="Deny", danger=False,
                           kicker="Needs your OK", timeout=180):
        if self.locked:
            return False
        aid = uuid.uuid4().hex[:8]
        fut = asyncio.get_event_loop().create_future()
        self.approvals[aid] = {"id": aid, "title": title, "detail": detail, "kicker": kicker, "danger": danger,
                               "approve": approve_label, "deny": deny_label, "future": fut, "since": time.time()}
        audit.record("approval.request", id=aid, title=title, detail=detail)
        self.broadcast({"type": "approvals"})
        await self.device_send({"t": "approval", "id": aid, "kicker": ascii_text(kicker, 32), "title": ascii_text(title, 60),
                                "detail": ascii_text(detail, 150), "approve": approve_label, "deny": deny_label,
                                "danger": danger})
        await self.say(title)
        try:
            ok = await asyncio.wait_for(asyncio.shield(fut), timeout)
        except asyncio.TimeoutError:
            ok = False
        finally:
            a = self.approvals.pop(aid, {})
            await self.device_send({"t": "approval.close", "id": aid})
            self.broadcast({"type": "approvals"})
        audit.record("approval.answer", id=aid, approved=ok, via=a.get("answered_via", "timeout"))
        if not self.followed and not (self.request_task and not self.request_task.done()):
            await self.assist("done", "Approved" if ok else "Denied", "Claude Code carries on" if ok else "Nothing was run")
        return ok

    # ------------------------------------------------------------------ sessions -> device
    def on_session_change(self, s):
        self.broadcast({"type": "session", "session": s.public()})
        asyncio.get_event_loop().create_task(self._session_to_device(s))

    async def _session_to_device(self, s):
        await self.push_sessions()
        if s.id != self.followed:
            return
        if s.state == "running":
            await self.assist("working", "Claude is coding", s.last)
        elif s.state == "awaiting_approval":
            pass  # the approval card is already on the device
        elif s.state in ("idle", "stopped", "error"):
            self.followed = None
            if s.state == "idle":
                await self.assist("done", "Claude finished", s.last)
                await self.say(s.last)
            elif s.state == "stopped":
                await self.assist("done", "Stopped", s.name)
            else:
                await self.assist("error", "Claude hit a problem", s.last)

    async def push_sessions(self):
        def short_model(m):
            m = (m or "").replace("claude-", "").replace("-", " ")
            return m.replace("opus", "Opus").replace("sonnet", "Sonnet").replace("haiku", "Haiku").replace(" 5 5", " 5.5")
        items = [{"id": s["id"], "name": ascii_text(s["name"], 28), "state": s["state"], "last": ascii_text(s["last"], 80),
                  "model": short_model(s.get("model")), "ctx": (s.get("context") or {}).get("percent")}
                 for s in self.sessions.list()]
        await self.device_send({"t": "sessions", "items": items})

    # ------------------------------------------------------------------ safety
    async def emergency_stop(self, via: str):
        self.locked = True
        audit.record("emergency_stop", via=via)
        self.tts.stop()
        if self.request_task and not self.request_task.done():
            self.request_task.cancel()
        for a in list(self.approvals.values()):
            if not a["future"].done():
                a["future"].set_result(False)
        await self.sessions.interrupt_all()
        if self.link:
            await self.device_send({"t": "assist", "state": "error", "title": "Paused", "detail": "Emergency stop on the Mac"})
            await self.link.close()
        self.broadcast({"type": "locked", "locked": True})

    async def resume(self):
        self.locked = False
        audit.record("resume")
        self.broadcast({"type": "locked", "locked": False})

    # ------------------------------------------------------------------ dashboard / local API
    def _origin_ok(self, request):
        origin = request.headers.get("Origin")
        return origin is None or origin in (f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}")

    @web.middleware
    async def guard(self, request, handler):
        if request.host not in (f"127.0.0.1:{self.port}", f"localhost:{self.port}"):
            return web.json_response({"error": "bad host"}, status=403)  # DNS-rebinding guard
        if request.query.get("t") and request.method == "GET":
            if not hmac.compare_digest(request.query["t"], self.token):
                return web.json_response({"error": "bad token"}, status=401)
            resp = web.HTTPFound(request.path)
            resp.set_cookie("sabrina", self.token, httponly=True, samesite="Strict")
            raise resp
        auth = request.headers.get("Authorization", "")
        given = auth[7:] if auth.startswith("Bearer ") else request.cookies.get("sabrina", "")
        if not given or not hmac.compare_digest(given, self.token):
            return web.Response(status=401, text="Open the dashboard from the link the companion printed.")
        if request.method != "GET" and not self._origin_ok(request):
            return web.json_response({"error": "cross-origin request refused"}, status=403)
        return await handler(request)

    async def h_index(self, request):
        return web.FileResponse(Path(__file__).parent / "dashboard.html")

    async def h_ws(self, request):
        if not self._origin_ok(request):
            return web.Response(status=403)
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        self.ws_clients.add(ws)
        await ws.send_json({"type": "snapshot", "state": self.snapshot()})
        async for msg in ws:
            if msg.type == WSMsgType.ERROR:
                break
        self.ws_clients.discard(ws)
        return ws

    async def h_state(self, request):
        return web.json_response(self.snapshot())

    async def h_device(self, request):
        if self.link_state != "linked":
            return web.json_response({"error": "Sabrina isn't connected over Wi-Fi"}, status=503)
        return web.json_response(self.device_status)

    async def h_config(self, request):
        try:
            return web.json_response(await self.set_device_config(await request.json()))
        except (ValueError, RuntimeError, asyncio.TimeoutError) as e:
            return web.json_response({"error": str(e) or "timed out"}, status=400)

    async def h_ui(self, request):
        ok = await self.device_send(await request.json())
        return web.json_response({"ok": ok}, status=200 if ok else 503)

    async def h_ask(self, request):
        text = (await request.json()).get("text", "").strip()
        if text:
            self.broadcast({"type": "heard", "text": text, "typed": True})
            self.start_request(self.handle_request(text, "dashboard"))
        return web.json_response({"ok": bool(text)}, status=202)

    async def h_approval(self, request):
        body = await request.json()
        a = self.approvals.get(body.get("id"))
        if not a:
            return web.json_response({"error": "no such approval"}, status=404)
        if not a["future"].done():
            a["answered_via"] = "dashboard"
            a["future"].set_result(bool(body.get("approve")))
        return web.json_response({"ok": True})

    async def h_session_start(self, request):
        body = await request.json()
        try:
            s = await self.sessions.start(body.get("name") or "Sabrina project", body.get("cwd") or SABRINA_PROJECT,
                                          body.get("prompt") or None)
        except PermissionError as e:
            return web.json_response({"error": str(e)}, status=403)
        return web.json_response(s.public())

    async def h_session_action(self, request):
        sid, action = request.match_info["sid"], request.match_info["action"]
        s = self.sessions.get(sid)
        if not s:
            return web.json_response({"error": "no such session"}, status=404)
        try:
            if action == "prompt":
                await self.sessions.prompt(sid, (await request.json()).get("text", ""))
            elif action == "interrupt":
                ok = await self.sessions.interrupt(sid)
                return web.json_response({"stopped": ok, "session": s.public()})
            elif action == "close":
                await self.sessions.close(sid)
            elif action == "follow":
                self.followed = sid
        except RuntimeError as e:
            return web.json_response({"error": str(e)}, status=409)
        return web.json_response(s.public())

    async def h_session_get(self, request):
        s = self.sessions.get(request.match_info["sid"])
        return web.json_response(s.public(with_log=True)) if s else web.json_response({"error": "no such session"}, status=404)

    async def h_perms(self, request):
        self.perms = permissions.save({**self.perms, **(await request.json())})
        audit.record("permissions.changed", perms=self.perms)
        self.broadcast({"type": "perms", "perms": self.perms})
        return web.json_response(self.perms)

    async def h_kill(self, request):
        await self.emergency_stop("dashboard")
        return web.json_response({"locked": True})

    async def h_resume(self, request):
        await self.resume()
        return web.json_response({"locked": False})

    async def h_firmware(self, request):
        body = await request.json()
        stage = body.get("stage")
        self.firmware = {"stage": stage, **{k: v for k, v in body.items() if k != "stage"}}
        self.broadcast({"type": "firmware", **self.firmware})
        if stage == "flashing":
            audit.record("firmware.flash_start")
            await self.device_send({"t": "assist", "state": "updating", "title": "Updating",
                                    "detail": "Flashing new firmware - keep the cable in"})
        return web.json_response({"ok": True})

    async def h_usage(self, request):
        return web.json_response(usage.summary(self.sessions))

    async def device_feeds(self):
        """Keeps the device's MacBook and Usage screens current (only while linked)."""
        n = 0
        while True:
            await asyncio.sleep(5)
            if self.link_state != "linked":
                continue
            n += 1
            try:
                info = (await asyncio.to_thread(mac.system_info)).data
                await self.device_send({"t": "mac.status", "app": ascii_text(info.get("front_app", ""), 24),
                                        "battery": info.get("battery"), "charging": "charg" in (info.get("battery_state") or ""),
                                        "cpu": round(info.get("cpu", 0)), "mem": round(info.get("mem", 0))})
                if n % 3 == 1:
                    await self.device_send(usage.device_summary(self.sessions))
            except Exception as e:
                audit.record("feed.error", error=str(e))

    async def h_latency(self, request):
        return web.json_response(recent_traces())

    async def h_mac_tools(self, request):
        return web.json_response({"tools": mac.describe(), "recent": list(self.mac_recent), "front_app": mac.front_app()})

    async def h_mac_run(self, request):
        body = await request.json()
        tr = self.new_trace("dashboard", f"[{body.get('tool')}]")
        tr.route = "mac." + str(body.get("tool"))
        res = await self.run_mac(body.get("tool", ""), body.get("args") or {}, tr)
        tr.close()
        return web.json_response({"ok": res.ok, "say": res.say, "title": res.title, "detail": res.detail, "data": res.data})

    async def h_memory(self, request):
        if request.method == "POST":
            body = await request.json()
            if body.get("text"):
                remember(body["text"])
            elif body.get("forget"):
                forget(body["forget"])
        return web.json_response(load_memory())

    async def h_profile(self, request):
        from . import profile
        body = await request.json()
        profile.set_hidden(body.get("id", ""), bool(body.get("hidden")))
        audit.record("profile.visibility", id=body.get("id"), hidden=bool(body.get("hidden")))
        return web.json_response(profile.facts(include_hidden=True))

    async def h_api_conf(self, request):
        conf = llm.save_conf(await request.json())
        audit.record("api.settings", conf=conf)
        return web.json_response(conf)

    async def h_results(self, request):
        data = self.brain.results.get(request.match_info["rid"])
        if not data:
            return web.Response(status=404, text="Result not found (the companion restarted?)")
        esc = lambda x: (str(x or "")).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
        cards = "".join(f'''<a class="card" href="{esc(i.get('url'))}" rel="noopener noreferrer"><div class="price">{esc(i.get('price'))}</div>
            <div class="title">{esc(i.get('title'))}</div><div class="meta">{esc(i.get('store'))} &middot; {esc(i.get('availability'))}</div>
            <div class="url">{esc(i.get('url'))}</div></a>''' for i in data.get("items", []))
        html = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sabrina: {esc(data.get('header'))}</title><style>
:root{{--bg:#090D13;--s:#121923;--l:#1E2733;--t:#F5F7FA;--m:#8792A2;--a:#39D7CF}}
body{{margin:0;background:var(--bg);color:var(--t);font:16px/1.5 -apple-system,BlinkMacSystemFont,system-ui,sans-serif;padding:48px 24px}}
main{{max-width:880px;margin:0 auto}} .k{{color:var(--a);font-size:13px;letter-spacing:.12em;text-transform:uppercase}}
h1{{font-size:34px;font-weight:600;margin:6px 0 4px}} .q{{color:var(--m);margin-bottom:28px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px}}
.card{{display:block;background:var(--s);border:1px solid var(--l);border-radius:16px;padding:20px;color:inherit;text-decoration:none}}
.card:hover{{border-color:var(--a)}} .price{{font-size:30px;font-weight:300;color:var(--a)}} .title{{font-weight:600;margin:6px 0}}
.meta{{color:var(--m);font-size:14px}} .url{{color:var(--m);font-size:12px;margin-top:10px;word-break:break-all}}
.note{{color:var(--m);font-size:13px;margin-top:28px}} p.text{{font-size:18px}}</style></head><body><main>
<div class="k">Sabrina found</div><h1>{esc(data.get('header'))}</h1><div class="q">&ldquo;{esc(data.get('question'))}&rdquo; &middot; checked {esc(data.get('checked', '').replace('T', ' '))}</div>
{f'<div class="grid">{cards}</div>' if cards else f'<p class="text">{esc(data.get("text"))}</p>'}
<p class="note">Prices in CAD as shown on each store's page when checked; tax and shipping extra. Sabrina never buys anything.</p>
</main></body></html>'''
        return web.Response(text=html, content_type="text/html")

    async def serve(self):
        app = web.Application(middlewares=[self.guard])
        app.add_routes([web.get("/", self.h_index), web.get("/ws", self.h_ws), web.get("/api/state", self.h_state),
                        web.get("/api/device", self.h_device), web.post("/api/config", self.h_config),
                        web.post("/api/ui", self.h_ui), web.post("/api/ask", self.h_ask),
                        web.post("/api/approval", self.h_approval), web.post("/api/sessions", self.h_session_start),
                        web.get("/api/sessions/{sid}", self.h_session_get),
                        web.post("/api/sessions/{sid}/{action}", self.h_session_action),
                        web.post("/api/permissions", self.h_perms), web.post("/api/kill", self.h_kill),
                        web.post("/api/resume", self.h_resume), web.post("/api/firmware-status", self.h_firmware),
                        web.get("/api/latency", self.h_latency), web.get("/api/usage", self.h_usage), web.get("/api/mac", self.h_mac_tools),
                        web.post("/api/mac/run", self.h_mac_run), web.get("/api/memory", self.h_memory),
                        web.post("/api/memory", self.h_memory), web.post("/api/api-conf", self.h_api_conf), web.post("/api/profile", self.h_profile),
                        web.get("/results/{rid}", self.h_results)])
        runner = web.AppRunner(app, access_log=None, shutdown_timeout=2.0)
        await runner.setup()
        for port in PORTS:
            try:
                self.port = port
                await web.TCPSite(runner, "127.0.0.1", port).start()
                break
            except OSError:
                continue
        else:
            raise SystemExit("No free local port for the dashboard (8765-8770).")
        keystore.CONF_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = keystore.CONF_DIR / "companion.json"
        fd = os.open(info, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"port": self.port, "token": self.token, "pid": os.getpid()}, f)
        return runner

    async def run(self, open_browser=True):
        self.loop = asyncio.get_running_loop()
        audit.prune()
        runner = await self.serve()
        url = f"http://127.0.0.1:{self.port}/?t={self.token}"
        print(f"Sabrina companion running. Dashboard (this Mac only): http://127.0.0.1:{self.port}")
        audit.record("companion.start", port=self.port)
        if open_browser:
            subprocess.run(["open", url])
        else:
            print("Open the dashboard with: ./sabrina dashboard")
        asyncio.create_task(self.warm_models())
        asyncio.create_task(self.watch_loop_lag())
        stop = asyncio.Event()
        loop = asyncio.get_event_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)
        dev_task = asyncio.create_task(self.device_loop())
        asyncio.create_task(self.device_feeds())
        await stop.wait()
        print("\nStopping: interrupting managed Claude sessions and closing the link...")
        self.tts.stop()
        dev_task.cancel()
        for sid in list(self.sessions.sessions):
            try:
                await asyncio.wait_for(self.sessions.close(sid), 15)
            except Exception:
                pass
        if self.link:
            await self.link.close()
        for ws in list(self.ws_clients):  # open dashboard tabs would otherwise hold shutdown for 60 s
            await ws.close()
        await runner.cleanup()
        info = keystore.CONF_DIR / "companion.json"
        try:
            if json.loads(info.read_text()).get("pid") == os.getpid():
                info.unlink()
        except (OSError, ValueError):
            pass
        audit.record("companion.stop")
        print("Stopped.")

    async def watch_loop_lag(self):
        while True:
            t = time.perf_counter()
            await asyncio.sleep(0.5)
            lag = (time.perf_counter() - t - 0.5) * 1000
            self.loop_lag_ms = max(lag, self.loop_lag_ms * 0.9)

    async def warm_models(self):
        """One model at a time, so start-up never competes with the device link for long."""
        await asyncio.sleep(2)
        self.speech = {"stt": "loading", "tts": "waiting"}
        await self.warm_stt()
        self.speech["stt"] = "ready"
        self.speech["tts"] = "loading" if self.tts.configured else "macOS say (no voice reference)"
        await asyncio.to_thread(self.tts.warm)
        if self.tts.configured:
            self.speech["tts"] = "error: " + self.tts.error if self.tts.error else "ready (Sabrina's voice)"
        self.broadcast({"type": "speech", **self.speech})

    async def warm_stt(self):
        """Loads Whisper and runs it once on real speech so the first spoken request isn't slow."""
        try:
            await voice.transcribe_pcm(voice.warm_clip())
            self.broadcast({"type": "stt", "ready": True, "model": voice.STT_MODEL})
        except Exception as e:
            self.broadcast({"type": "stt", "ready": False, "error": str(e)})


def single_instance():
    """Only one companion may run: the device accepts one Mac session at a time, and two companions
    fighting over it caused refused connections. The lock is released automatically if we die."""
    import fcntl
    keystore.CONF_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(LOCK_FILE, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        try:
            info = json.loads((keystore.CONF_DIR / "companion.json").read_text())
            where = f" (PID {info['pid']}, dashboard port {info['port']})"
        except (OSError, ValueError, KeyError):
            where = ""
        raise SystemExit(f"Sabrina's companion is already running{where}.\n"
                         "  Open its dashboard with ./sabrina dashboard, or stop it (Ctrl+C in its Terminal) first.")
    return fd


def main(args=None):
    _lock = single_instance()  # noqa: F841 (held for the life of the process)
    try:
        asyncio.run(Companion().run(open_browser=not getattr(args, "no_open", False)))
    except KeyboardInterrupt:
        pass
