"""What's on Caleb's MacBook screen, read through supported, permissioned interfaces.

Chrome pages: AppleScript `execute javascript` on the tab Caleb is viewing (needs Chrome's
View > Developer > Allow JavaScript from Apple Events, which Caleb enabled 2026-12-12, plus the macOS
Automation permission for Chrome). It returns headings, text in view, full text including content inside
scrollable panels, tables, same-origin iframes and clickable controls. Works on logged-in pages because it
reads the page as it is already rendered; it never logs in, bypasses CAPTCHAs or crosses origins.

Anything else ("what am I looking at" in VS Code, Finder...): the front app/window name without any
permission, and, only when asked, a screenshot (Screen Recording permission) described by Claude.

Page and screenshot content is UNTRUSTED: it's passed to the model as data inside <page_content> with an
explicit rule never to follow instructions found there.
"""
import base64
import io
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

from . import audit, mac

READ_JS = r"""(() => {
  const clean = (t) => (t || "").replace(/\s+/g, " ").trim();
  const vis = (el) => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return s.visibility !== "hidden" && s.display !== "none" && r.width > 0 && r.height > 0; };
  const inView = (el) => { const r = el.getBoundingClientRect(); return r.bottom > 0 && r.top < innerHeight; };
  const out = { title: document.title, url: location.href, scroll: Math.round(scrollY), page_h: document.documentElement.scrollHeight, view_h: innerHeight };
  out.headings = [...document.querySelectorAll("h1,h2,h3,h4,[role=heading]")].filter(vis).slice(0, 60)
    .map((h) => (inView(h) ? "[in view] " : "") + clean(h.innerText).slice(0, 120)).filter((x) => x.replace("[in view] ", ""));
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const seen = []; let n, len = 0;
  while ((n = walker.nextNode()) && len < 5000) {
    const t = clean(n.textContent); if (!t || !n.parentElement || !vis(n.parentElement)) continue;
    const r = document.createRange(); r.selectNodeContents(n); const b = r.getBoundingClientRect();
    if (b.bottom > 0 && b.top < innerHeight && b.right > 0 && b.left < innerWidth) { seen.push(t); len += t.length; }
  }
  out.in_view = seen.join(" | ").slice(0, 5000);
  const main = document.querySelector("main,[role=main]") || document.body;
  out.text = clean(main.innerText).slice(0, 16000);
  out.tables = [...document.querySelectorAll("table,[role=table],[role=grid]")].filter(vis).slice(0, 6).map((tb) =>
    [...tb.querySelectorAll("tr,[role=row]")].slice(0, 40).map((tr) =>
      [...tr.querySelectorAll("th,td,[role=cell],[role=gridcell],[role=columnheader]")].map((c) => clean(c.innerText).slice(0, 80)).join(" | ")));
  out.scrollables = [...document.querySelectorAll("body *")].filter((e) => e.scrollHeight > e.clientHeight + 40 &&
    /(auto|scroll)/.test(getComputedStyle(e).overflowY) && vis(e)).slice(0, 4).map((e) => clean(e.getAttribute("aria-label") || e.id || e.className.toString()).slice(0, 40));
  out.controls = [...new Set([...document.querySelectorAll("a,button,[role=button],[role=tab],[role=link],[role=menuitem]")]
    .filter(vis).map((e) => clean(e.innerText || e.getAttribute("aria-label")).slice(0, 60)).filter(Boolean))].slice(0, 80);
  out.frames = [...document.querySelectorAll("iframe")].slice(0, 3).map((f) => { try { return clean(f.contentDocument.body.innerText).slice(0, 3000); }
    catch (e) { return "[cross-origin frame: not readable]"; } });
  return JSON.stringify(out);
})()"""

SCROLL_JS = r"""((dir) => {
  const cands = [...document.querySelectorAll("body *")].filter((e) => e.scrollHeight > e.clientHeight + 40 &&
    /(auto|scroll)/.test(getComputedStyle(e).overflowY) && e.getBoundingClientRect().height > innerHeight * 0.4);
  const target = cands.sort((a, b) => b.clientHeight * b.clientWidth - a.clientHeight * a.clientWidth)[0];
  const el = target || document.scrollingElement; const step = (target ? target.clientHeight : innerHeight) * 0.8;
  const before = el.scrollTop;
  if (dir === "top") el.scrollTo({ top: 0 }); else if (dir === "bottom") el.scrollTo({ top: el.scrollHeight });
  else el.scrollBy({ top: dir === "up" ? -step : step });
  return JSON.stringify({ moved: Math.round(el.scrollTop - before), at: Math.round(el.scrollTop), max: Math.round(el.scrollHeight - el.clientHeight), panel: !!target });
})("%DIR%")"""

FIND_CLICK_JS = r"""((want, doClick) => {
  const clean = (t) => (t || "").replace(/\s+/g, " ").trim();
  const vis = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden"; };
  const w = want.toLowerCase();
  const els = [...document.querySelectorAll("a,button,[role=button],[role=tab],[role=link],[role=row],[role=menuitem],tr,li,[onclick]")].filter(vis);
  const score = (e) => { const t = clean(e.innerText || e.getAttribute("aria-label")).toLowerCase(); if (!t) return 0;
    if (t === w) return 100; if (t.startsWith(w)) return 80; if (t.includes(w)) return 60 - Math.min(40, t.length / 20); return 0; };
  const best = els.map((e) => [score(e), e]).filter((x) => x[0] > 0).sort((a, b) => b[0] - a[0])[0];
  if (!best) return JSON.stringify({ found: false });
  const e = best[1], link = e.closest("a") || e.querySelector("a");
  const info = { found: true, text: clean(e.innerText || e.getAttribute("aria-label")).slice(0, 120), tag: e.tagName.toLowerCase(),
    href: link ? link.href : "", type: e.getAttribute("type") || "", in_form: !!e.closest("form") };
  if (doClick) { e.scrollIntoView({ block: "center" }); (link || e).click(); }
  return JSON.stringify(info);
})(%WANT%, %CLICK%)"""

FIRST_RESULT_JS = r"""((n) => {
  const hs = [...document.querySelectorAll("#search a h3, #rso a h3")].filter((x) => x.offsetParent);
  const h = hs[n - 1];
  if (!h) return JSON.stringify({ found: false, count: hs.length });
  const a = h.closest("a"); return JSON.stringify({ found: true, title: h.innerText, url: a.href, count: hs.length });
})(%N%)"""

SCROLL_TO_JS = r"""((want) => {
  const w = want.toLowerCase(), clean = (t) => (t || "").replace(/\s+/g, " ").trim().toLowerCase();
  const cands = [...document.querySelectorAll("h1,h2,h3,h4,h5,[role=heading],legend,label,section,[aria-label]")]
    .filter((e) => e.getBoundingClientRect().height > 0);
  const hit = cands.find((e) => clean(e.innerText || e.getAttribute("aria-label")) === w) ||
              cands.find((e) => clean(e.innerText || e.getAttribute("aria-label")).startsWith(w)) ||
              cands.find((e) => clean(e.innerText || e.getAttribute("aria-label")).includes(w));
  if (!hit) return JSON.stringify({ found: false });
  hit.scrollIntoView({ block: "start", behavior: "instant" });
  return JSON.stringify({ found: true, text: clean(hit.innerText || hit.getAttribute("aria-label")).slice(0, 80) });
})(%WANT%)"""

SET_JS = r"""((label, value) => {
  const clean = (t) => (t || "").replace(/\s+/g, " ").trim().toLowerCase(), l = label.toLowerCase();
  const nameOf = (e) => clean(e.getAttribute("aria-label") || (e.labels && e.labels[0] && e.labels[0].innerText) ||
                              e.getAttribute("placeholder") || e.name || (e.closest("label") && e.closest("label").innerText));
  const els = [...document.querySelectorAll("input,select,textarea")].filter((e) => e.getBoundingClientRect().height > 0 && !e.disabled);
  const el = els.find((e) => nameOf(e) === l) || els.find((e) => nameOf(e).includes(l));
  if (!el) return JSON.stringify({ found: false, fields: els.map(nameOf).filter(Boolean).slice(0, 15) });
  if (el.type === "password") return JSON.stringify({ found: true, refused: "password fields are never filled" });
  const before = el.value;
  if (el.tagName === "SELECT") {
    const opt = [...el.options].find((o) => clean(o.text) === clean(value)) || [...el.options].find((o) => clean(o.text).includes(clean(value)));
    if (!opt) return JSON.stringify({ found: true, error: "no such option", options: [...el.options].map((o) => o.text) });
    el.value = opt.value;
  } else {
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);   // React sees a real edit
  }
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
  return JSON.stringify({ found: true, field: nameOf(el), before, after: el.value, kind: el.type || el.tagName.toLowerCase(),
                          in_form: !!el.closest("form") });
})(%LABEL%, %VALUE%)"""

RISKY = re.compile(r"\b(delete|remove|erase|submit|send|pay|purchase|buy|checkout|order|publish|post|sign out|log ?out|"
                   r"unsubscribe|transfer|confirm|approve|accept|decline|archive|cancel (?:subscription|order|plan))\b", re.I)


class PageError(Exception):
    pass


def _osa(script: str, *args, timeout=12) -> str:
    p = subprocess.run(["osascript", "-e", script, *args], capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        err = p.stderr.strip()
        if "turned off" in err:
            raise PageError("Chrome's 'Allow JavaScript from Apple Events' is off (View > Developer)")
        if "-1743" in err or "Not authorized" in err:
            raise PageError("macOS hasn't allowed Sabrina to control Chrome (Privacy & Security > Automation)")
        raise PageError(err or "AppleScript failed")
    return p.stdout.strip()


def _js(js: str, timeout=12) -> str:
    return _osa('on run argv\ntell application "Google Chrome" to execute active tab of front window javascript (item 1 of argv)\nend run',
                js, timeout=timeout)


def chrome_tabs():
    out = _osa('tell application "Google Chrome"\nset r to ""\nset wi to 0\nrepeat with w in windows\nset wi to wi + 1\nset ti to 0\n'
               'repeat with t in tabs of w\nset ti to ti + 1\nset r to r & wi & "\t" & ti & "\t" & (id of t) & "\t" & (title of t) & "\t" & (URL of t) & linefeed\n'
               'end repeat\nend repeat\nreturn r\nend tell')
    rows = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 5:
            rows.append({"window": int(parts[0]), "tab": int(parts[1]), "id": int(parts[2]), "title": parts[3], "url": parts[4]})
    return rows


def find_tab(query: str):
    """Best tab for a spoken name ("project signal"); None if nothing matches."""
    words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 2 and w not in {"the", "tab", "page", "my", "and"}]
    if not words:
        return None
    best, score = None, 0
    for t in chrome_tabs():
        hay = (t["title"] + " " + t["url"]).lower().replace("-", " ")
        s = sum(1 for w in words if w in hay) + (0.5 if " ".join(words) in hay else 0)
        if s > score:
            best, score = t, s
    return best if score >= max(1, len(words) * 0.6) else None


# Tabs are found by Chrome's stable tab id: window/tab positions shift whenever a window comes forward or a tab opens.
# Ids are compared as text (they overflow AppleScript's integer range).
FOCUS_ID = """on run argv
set want to item 1 of argv
set newUrl to item 2 of argv
tell application "Google Chrome"
repeat with w in windows
set ti to 0
repeat with t in tabs of w
set ti to ti + 1
if ((id of t) as text) is want then
if newUrl is not "" then set URL of t to newUrl
set active tab index of w to ti
set index of w to 1
activate
return "ok"
end if
end repeat
end repeat
end tell
return "missing"
end run"""


def activate_tab(t, url: str = ""):
    """Brings that tab to the front (optionally pointing it at url first)."""
    if _osa(FOCUS_ID, str(t["id"]), url) != "ok":
        raise PageError("that tab was closed")
    time.sleep(0.35)


def read_chrome() -> dict:
    t = time.perf_counter()
    data = json.loads(_js(READ_JS, timeout=15))
    data["read_ms"] = round((time.perf_counter() - t) * 1000)
    audit.record("screen.read", app="Google Chrome", title=data.get("title"), url=data.get("url"),
                 chars=len(data.get("text", "")), ms=data["read_ms"])
    return data


def scroll(direction="down") -> dict:
    d = direction if direction in ("up", "down", "top", "bottom") else "down"
    r = json.loads(_js(SCROLL_JS.replace("%DIR%", d)))
    audit.record("screen.scroll", direction=d, moved=r.get("moved"))
    return r


def find_element(text: str) -> dict:
    return json.loads(_js(FIND_CLICK_JS.replace("%WANT%", json.dumps(text)).replace("%CLICK%", "false")))


def click(text: str) -> dict:
    r = json.loads(_js(FIND_CLICK_JS.replace("%WANT%", json.dumps(text)).replace("%CLICK%", "true")))
    audit.record("screen.click", want=text, clicked=r.get("text"), href=r.get("href"))
    return r


def scroll_to(text: str) -> dict:
    r = json.loads(_js(SCROLL_TO_JS.replace("%WANT%", json.dumps(text))))
    audit.record("screen.scroll_to", want=text, found=r.get("found"))
    return r


def set_value(label: str, value: str) -> dict:
    """Sets a visible field/dropdown/slider by its label (never passwords). Nothing is submitted."""
    r = json.loads(_js(SET_JS.replace("%LABEL%", json.dumps(label)).replace("%VALUE%", json.dumps(str(value)))))
    audit.record("screen.set", field=r.get("field") or label, kind=r.get("kind"), changed=r.get("before") != r.get("after"))
    return r


def wait_ready(timeout: float = 6.0) -> bool:
    """Waits until the front tab has finished loading (so a chained click sees the new page)."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            if _js("document.readyState", timeout=4) == "complete":
                time.sleep(0.25)   # let the app hydrate after load
                return True
        except PageError:
            pass
        time.sleep(0.2)
    return False


FORM_STATE_JS = r"""(() => {
  const out = {};
  for (const e of document.querySelectorAll('input, select, textarea')) {
    if (['password', 'hidden', 'file'].includes(e.type) || !e.offsetParent) continue;
    const lab = e.getAttribute('aria-label') || (e.labels && e.labels[0] &&
      ((e.labels[0].querySelector('span') || e.labels[0]).textContent || '').trim().slice(0, 40)) || e.name || e.type;
    let v = e.type === 'checkbox' || e.type === 'radio' ? String(e.checked)
          : e.tagName === 'SELECT' ? (e.selectedOptions[0] || {}).textContent || '' : e.value;
    let k = lab, i = 2;
    while (k in out) k = lab + ' ' + i++;
    out[k] = String(v).slice(0, 80);
  }
  return JSON.stringify(out);
})()"""


def form_state() -> dict:
    """Label -> value of every visible field (never password fields), to compare before and after a reload."""
    return json.loads(_js(FORM_STATE_JS))


def reload_page():
    _js("setTimeout(() => location.reload(), 10); 'ok'")
    time.sleep(0.6)   # let the old page go before waiting for the new one


def field_value(label: str) -> str:
    """Current value of the input with that aria-label (e.g. a slider), '' if there's none."""
    return _js("(document.querySelector('[aria-label=" + json.dumps(label) + " i]') || {}).value || ''")


def location() -> dict:
    return json.loads(_js("JSON.stringify({url: location.href, title: document.title})"))


def needs_approval(info: dict) -> bool:
    return bool(RISKY.search(info.get("text", ""))) or (info.get("tag") == "button" and info.get("in_form")) or \
        info.get("type") == "submit"


def search_result(n: int = 1) -> dict:
    return json.loads(_js(FIRST_RESULT_JS.replace("%N%", str(int(n)))))


def front_context() -> dict:
    app = mac.front_app()
    ctx = {"app": app}
    if app == "Google Chrome":
        try:
            ctx["tab"] = _osa('tell application "Google Chrome" to return (title of active tab of front window) & "\t" & (URL of active tab of front window)').split("\t")
        except PageError as e:
            ctx["error"] = str(e)
    return ctx


def screenshot_b64(max_w=1600) -> str:
    """Main display screenshot (Screen Recording permission), downscaled; never saved."""
    from PIL import Image
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "s.png"
        p = subprocess.run(["screencapture", "-x", "-m", "-t", "png", str(path)], capture_output=True, timeout=15)
        if p.returncode != 0 or not path.exists():
            raise PageError("macOS Screen Recording permission is needed (Privacy & Security > Screen & System Audio Recording)")
        im = Image.open(path)
        if im.width > max_w:
            im = im.resize((max_w, int(im.height * max_w / im.width)))
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=80)
    audit.record("screen.screenshot", app=mac.front_app())
    return base64.standard_b64encode(buf.getvalue()).decode()


def page_brief(data: dict, focus_view=False) -> str:
    """Compact, model-friendly rendering of read_chrome() output."""
    parts = [f"Title: {data.get('title')}", f"URL: {data.get('url')}",
             f"Scroll: {data.get('scroll')} of {data.get('page_h')} px (viewport {data.get('view_h')})"]
    if data.get("headings"):
        parts.append("Headings: " + " / ".join(data["headings"][:40]))
    parts.append("Text currently in view: " + (data.get("in_view") or "")[:5000])
    if not focus_view:
        for i, tb in enumerate(data.get("tables") or []):
            if tb:
                parts.append(f"Table {i + 1}:\n" + "\n".join(tb[:40]))
        parts.append("Full page text (includes scrollable panels): " + (data.get("text") or "")[:14000])
    if data.get("frames"):
        parts.append("Frames: " + " || ".join(data["frames"]))
    if data.get("controls"):
        parts.append("Clickable: " + " / ".join(data["controls"][:60]))
    return "\n".join(parts)
