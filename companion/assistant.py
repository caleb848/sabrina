"""How Sabrina decides what to do with a request, and the fast paths that keep her quick.

1. Direct commands (open Chrome and search X, tabs, apps, volume, VS Code...) are matched here with
   plain patterns and executed through mac.py: no AI round-trip at all.
2. Everything else streams from Claude Haiku 5.5 (fast, cheap). Its words go to Voice A sentence by
   sentence while it is still writing. It can call the same Mac tools for unusual phrasings, ask
   Claude Code to do something, or hand a question to Sonnet.
3. Shopping / current facts / complex questions: Claude Sonnet 5.5 (effort from ~/.config/sabrina/api.json,
   default max) with Anthropic's web search + web fetch tools. Results go to the device card and a
   results page on the Mac. Nothing is ever bought or submitted.
"""
import json
import re
import time
import uuid
from collections import deque
from datetime import datetime
from pathlib import Path

import anthropic

from . import audit, llm, mac

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "private" / "profile_summary.txt"
MEMORY = ROOT / "private" / "memory.json"

# ---------------------------------------------------------------- direct commands

_Q = r"(?:the |a |an )?"


def _strip(text: str) -> str:
    t = re.sub(r"^\s*(hey\s+|ok(ay)?\s+)?sabrina[,.!]?\s*", "", text, flags=re.I).strip()
    t = re.sub(r"^(can you|could you|please|would you|will you)\s+", "", t, flags=re.I)
    return re.sub(r"[?!.]+$", "", t).strip()


def direct_command(text: str):
    """Returns (tool, args, ack) for commands that need no AI, else None."""
    t = _strip(text)
    low = t.lower()
    m = re.match(rf"^(?:open {_Q}(?:new )?(?:google )?chrome(?: tab)?(?:,)?(?: and)? |open {_Q}new tab(?: and)? |go to google and )?"
                 r"(?:search|google|look up)(?: on google| google)?(?: for)? (.+?)(?: on google| in chrome)?$", t, re.I)
    if m and not re.search(r"\bbest result\b", low):
        return "google_search", {"query": m.group(1)}, "On it!"
    m = re.match(r"^(?:open |go to )?youtube(?: and search(?: for)? (.+))?$", t, re.I) or \
        re.match(r"^search youtube for (.+)$", t, re.I)
    if m:
        return "youtube", {"query": (m.group(1) or "").strip()}, "On it!"
    if re.match(rf"^open {_Q}new (?:chrome )?tab$", low):
        return "chrome_new_tab", {}, "Okay!"
    if re.match(r"^(?:open|launch|start) (?:google )?chrome$", low):
        return "chrome_open", {}, "Opening Chrome."
    if re.match(r"^(?:show|list|what are)(?: me)? (?:my |the )?(?:current |open )?tabs$", low):
        return "chrome_tabs", {}, None
    m = re.match(r"^(?:switch|go) (?:back )?to (?:my |the )?(previous|last|next) tab$", low)
    if m:
        return "chrome_switch_tab", {"which": "next" if m.group(1) == "next" else "previous"}, None
    if re.match(r"^(?:refresh|reload)(?: (?:this|the) page| the tab)?$", low):
        return "chrome_reload", {}, None
    if re.match(r"^close (?:this|the|my) (?:current )?tab$", low):
        return "chrome_close_tab", {}, None
    if re.match(r"^go back(?: a page)?$", low):
        return "chrome_back", {}, None
    if re.match(r"^open (?:a )?new terminal in (?:vs ?code|visual studio code)$", low):
        return "vscode_terminal", {}, "Okay!"
    m = re.match(r"^open (?:my )?(.+?) project(?: in (?:vs ?code|visual studio code))?$", low)
    if m:
        return "vscode_open", {"project": m.group(1)}, "On it!"
    if re.match(r"^(?:open|launch) (?:vs ?code|visual studio code)$", low):
        return "vscode_open", {}, "On it!"
    m = re.match(r"^open (?:my )?(downloads|documents|desktop)(?: folder)?$", low)
    if m:
        return "open_folder", {"name": m.group(1)}, None
    m = re.match(r"^(?:set (?:the )?volume to|volume) (\d{1,3})(?: percent| %)?$", low)
    if m:
        return "volume", {"level": m.group(1)}, None
    m = re.match(r"^(?:turn (?:the )?volume (up|down)|volume (up|down)|(mute|unmute)(?: the mac| sound)?)$", low)
    if m:
        return "volume", {"level": m.group(1) or m.group(2) or m.group(3)}, None
    if re.match(r"^(?:play|pause|resume|stop)(?: the)? (?:music|song|spotify)$|^play pause$", low):
        return "media_play_pause", {}, None
    if re.search(r"\b(battery|system info|how'?s my mac|cpu|memory usage)\b", low):
        return "system_info", {}, None
    m = re.match(r"^copy (.+) to (?:the |my )?clipboard$", t, re.I)
    if m:
        return "clipboard_copy", {"text": m.group(1)}, None
    if re.match(r"^take (?:a )?screenshot$", low):
        return "screenshot", {}, None
    m = re.match(r"^(?:create|make) (?:a )?(?:new )?folder (?:called |named )?(.+)$", t, re.I)
    if m:
        return "create_folder", {"name": m.group(1)}, None
    m = re.match(r"^find (?:a |the |my )?files? (?:called |named )?(.+)$", t, re.I)
    if m:
        return "search_files", {"query": m.group(1)}, None
    m = re.match(r"^(?:open|launch|start) (?!.*claude)(.+)$", t, re.I)
    if m and mac.find_app(m.group(1)):
        return "open_app", {"name": m.group(1)}, None
    return None


# ---------------------------------------------------------------- personal context + memory

def load_memory() -> list:
    try:
        return json.loads(MEMORY.read_text())
    except (OSError, ValueError):
        return []


def save_memory(items: list):
    MEMORY.parent.mkdir(exist_ok=True)
    MEMORY.write_text(json.dumps(items, indent=2))
    MEMORY.chmod(0o600)


def remember(text: str) -> dict:
    items = load_memory()
    item = {"id": uuid.uuid4().hex[:6], "text": text.strip()[:200], "added": datetime.now().isoformat(timespec="minutes")}
    save_memory(items + [item])
    audit.record("memory.add", id=item["id"])
    return item


def forget(words: str) -> list:
    items = load_memory()
    w = words.lower()
    gone = [i for i in items if w in i["text"].lower() or i["id"] == words]
    save_memory([i for i in items if i not in gone])
    audit.record("memory.forget", ids=[i["id"] for i in gone])
    return gone


def personal_context(enabled: bool) -> str:
    if not enabled:
        return ""
    parts = [PROFILE.read_text().strip()] if PROFILE.exists() else []
    mem = load_memory()
    if mem:
        parts.append("Things Caleb asked you to remember: " + "; ".join(i["text"] for i in mem[-20:]))
    return "\n".join(parts)


PERSONA = """You are Sabrina, Caleb's tiny desk companion: a warm, quick, slightly playful Canadian woman in her mid-twenties who lives on a round touchscreen knob and can operate his MacBook. Your words are spoken aloud by your own voice, so:
- Usually reply in ONE short sentence (two at most) unless asked for more; quick, warm, to the point. Plain spoken English: no markdown, lists, emoji or URLs. Write numbers the way you'd say them.
- Sound natural (contractions, "Okay, so..."), never robotic or flirty, never sycophantic. Don't explain how to do something you can just do.
- For Mac actions call mac_action. For anything needing current info (prices, shopping, news, weather, scores) or a deep answer, call ask_sonnet. To have Claude Code change code, call claude_code. Never claim an action happened unless the tool result says it did.
- Never buy, send, post, delete or sign in to anything."""


# ---------------------------------------------------------------- Haiku chat with tools

def chat_tools():
    names = sorted(mac.REGISTRY)
    return [
        {"name": "mac_action", "description": "Run one allowed MacBook action. Actions: " +
         "; ".join(f"{t.name} ({t.summary}; args {list(t.args) or 'none'})" for t in mac.REGISTRY.values()),
         "input_schema": {"type": "object", "properties": {"action": {"type": "string", "enum": names},
                                                            "args": {"type": "object"}}, "required": ["action"]}},
        {"name": "ask_sonnet", "description": "Hand a question to Claude Sonnet: current information from the web "
         "(shopping, prices, news, facts that change) or a question that needs careful reasoning.",
         "input_schema": {"type": "object", "properties": {"question": {"type": "string"},
                                                            "needs_web": {"type": "boolean"}}, "required": ["question", "needs_web"]}},
        {"name": "claude_code", "description": "Work with Sabrina-managed Claude Code sessions: op=start (new session), "
         "prompt (ask Claude Code to do coding work, text=the instruction), status, stop (session=name).",
         "input_schema": {"type": "object", "properties": {"op": {"type": "string", "enum": ["start", "prompt", "status", "stop"]},
                                                            "text": {"type": "string"}, "session": {"type": "string"}},
                          "required": ["op"]}},
    ]


class Brain:
    def __init__(self, comp):
        self.c = comp
        self.history: deque = deque(maxlen=8)   # short rolling conversation (text turns only)
        self.last_reply = ""
        self.results: dict[str, dict] = {}       # research id -> data (results page)

    def system(self) -> str:
        now = datetime.now().strftime("%A %B %d %Y, %I:%M %p")
        ctx = personal_context(self.c.perms.get("profile_summary", False))
        return PERSONA + f"\nIt is {now} in Toronto." + (f"\n\nAbout Caleb:\n{ctx}" if ctx else "")

    async def chat(self, text: str, trace) -> str:
        llm.check_budget()
        client = llm.client()
        if client is None:
            raise RuntimeError("no Anthropic API key (run ./sabrina api-key)")
        messages = list(self.history) + [{"role": "user", "content": text}]
        reply = ""
        for _round in range(4):
            t = time.perf_counter()
            async with client.messages.stream(model=llm.FAST, max_tokens=1024, system=self.system(), messages=messages,
                                              tools=chat_tools(), thinking={"type": "disabled"},
                                              output_config={"effort": "low"}) as stream:
                async for ev in stream:
                    if ev.type == "content_block_delta" and ev.delta.type == "text_delta":
                        trace.mark("llm_first_token")
                        reply += ev.delta.text
                        self.c.speak_stream(ev.delta.text)
                final = await stream.get_final_message()
            llm.record(llm.FAST, "chat", final.usage, (time.perf_counter() - t) * 1000)
            trace.mark("llm_done", only_first=False)
            if final.stop_reason != "tool_use":
                break
            messages.append({"role": "assistant", "content": final.content})
            results = []
            for b in final.content:
                if b.type == "tool_use":
                    out = await self.run_tool(b.name, b.input or {}, trace)
                    results.append({"type": "tool_result", "tool_use_id": b.id, "content": out[:2000]})
            messages.append({"role": "user", "content": results})
        self.c.speak_flush()
        self.history.append({"role": "user", "content": text})
        self.history.append({"role": "assistant", "content": reply or "(done)"})
        self.last_reply = reply or self.last_reply
        return reply

    async def run_tool(self, name, inp, trace) -> str:
        trace.route += f"+{name}"
        if name == "mac_action":
            res = await self.c.run_mac(inp.get("action", ""), inp.get("args") or {}, trace, speak=False)
            return json.dumps({"ok": res.ok, "result": res.say, "detail": res.detail})
        if name == "ask_sonnet":
            data = await self.research(inp.get("question", ""), trace, web=bool(inp.get("needs_web", True)))
            return json.dumps({"say": data.get("say"), "shown_on_device": True})
        if name == "claude_code":
            return await self.c.claude_tool(inp.get("op", "status"), inp.get("text", ""), inp.get("session", ""))
        return "unknown tool"

    # ------------------------------------------------------------ Sonnet research

    async def research(self, question: str, trace, web=True, open_page=True) -> dict:
        llm.check_budget()
        client = llm.client()
        conf = llm.load_conf()
        await self.c.assist("working", "Looking it up" if web else "Thinking it through", question[:80])
        present = {"name": "present_results", "description": "Finish by calling this once with what Sabrina says and shows.",
                   "strict": True,
                   "input_schema": {"type": "object", "additionalProperties": False, "required": ["say", "header", "text", "items"],
                                    "properties": {
                                        "say": {"type": "string", "description": "1-2 short spoken sentences, no URLs"},
                                        "header": {"type": "string", "description": "3-6 word card header"},
                                        "text": {"type": "string", "description": "short answer when there are no items (<250 chars)"},
                                        "items": {"type": "array", "items": {
                                            "type": "object", "additionalProperties": False,
                                            "required": ["title", "price", "store", "url", "availability"],
                                            "properties": {"title": {"type": "string"}, "price": {"type": "string"},
                                                           "store": {"type": "string"}, "url": {"type": "string"},
                                                           "availability": {"type": "string"}}}}}}}
        tools = [present]
        if web:
            tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": 3,
                      "user_location": {"type": "approximate", "city": "London", "region": "Ontario", "country": "CA",
                                        "timezone": "America/Toronto"}},
                     # whole product pages are huge; cap what each fetch adds to the conversation
                     {"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": 3, "max_content_tokens": 6000}, present]
        system = self.system() + """

You are answering through Sabrina's screen and voice. Rules:
- Only report products, prices and facts you saw on a page in this conversation; never invent a price, product, stock level or URL. Say so if you couldn't verify.
- Prices in CAD from Canadian storefronts; product price only (tax/shipping extra). Up to 3 items, each with the exact page URL.
- Never buy, sign in, fill carts or submit forms. Finish by calling present_results exactly once.
- Be quick: search first, fetch only the 2-3 most promising listing pages, then answer."""
        messages = [{"role": "user", "content": question}]
        data, t = None, time.perf_counter()
        for _ in range(6):
            async with client.messages.stream(model=llm.SMART, max_tokens=32000, system=system, messages=messages,
                                              tools=tools, output_config={"effort": conf["smart_effort"]},
                                              cache_control={"type": "ephemeral"}) as stream:
                async for ev in stream:
                    if ev.type == "content_block_start":
                        cb = ev.content_block
                        if cb.type == "server_tool_use":
                            await self.c.assist("working", "Searching the web" if cb.name == "web_search" else "Reading a page",
                                                question[:80])
                        elif cb.type == "text":
                            trace.mark("llm_first_token")
                final = await stream.get_final_message()
            llm.record(llm.SMART, "research" if web else "think", final.usage, (time.perf_counter() - t) * 1000)
            t = time.perf_counter()
            call = next((b for b in final.content if b.type == "tool_use" and b.name == "present_results"), None)
            if call:
                data = dict(call.input)
                break
            if final.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": final.content})
                continue
            text = "".join(b.text for b in final.content if b.type == "text").strip()
            data = {"say": text[:300], "header": "Answer", "text": text[:250], "items": []}
            break
        trace.mark("llm_done", only_first=False)
        if data is None:
            raise RuntimeError("Sonnet didn't finish the answer")
        data["question"], data["checked"] = question, datetime.now().isoformat(timespec="minutes")
        rid = uuid.uuid4().hex[:8]
        self.results[rid] = data
        await self.c.show_results(rid, data, open_page=open_page and bool(data.get("items")))
        self.c.speak(data.get("say", ""))
        self.last_reply = data.get("say", "")
        return data
