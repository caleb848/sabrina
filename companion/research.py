"""Answering questions with Claude + live web search (sent to Anthropic; see the dashboard).

The model must ground every product and price in a page it actually fetched; anything it can't
verify is left out. The reply comes back as structured JSON for the device's result card.
"""
import json
import tempfile
from datetime import datetime
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, AssistantMessage, ToolUseBlock, query

ROOT = Path(__file__).resolve().parent.parent
PROFILE_SUMMARY = ROOT / "private" / "profile_summary.txt"

SCHEMA = {
    "type": "object",
    "properties": {
        "say": {"type": "string", "description": "One or two short spoken sentences (no URLs)."},
        "header": {"type": "string", "description": "3-6 word card header, e.g. 'Nike Canada under $100'."},
        "text": {"type": "string", "description": "Short plain answer when there are no items (max 250 chars)."},
        "items": {
            "type": "array", "maxItems": 3,
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "price": {"type": "string", "description": "e.g. '$89.99' (CAD) or '' if not a product"},
                    "store": {"type": "string", "description": "retailer or site name"},
                    "url": {"type": "string", "description": "the exact page that showed this price"},
                    "availability": {"type": "string", "description": "what the page said about stock/sizes, or 'not shown'"},
                },
                "required": ["title", "price", "store", "url", "availability"],
            },
        },
    },
    "required": ["say", "header", "text", "items"],
}


def system_prompt(use_profile: bool) -> str:
    now = datetime.now().strftime("%A %B %d %Y, %I:%M %p")
    rules = f"""You are Sabrina, a warm, competent and concise voice assistant on Caleb's desk. It is {now} (Toronto).
Answer the request using live web results. Rules:
- Only report products, prices and facts you saw on a page you fetched in this conversation. Never guess or invent a price, product, stock level or URL. If you couldn't verify something, say so.
- Prices in CAD from Canadian storefronts (e.g. nike.com/ca, Canadian retailers). Product price only; note that tax/shipping are extra.
- Up to 3 items, best matches first; each needs the exact page URL where you saw the price.
- 'say' is what Sabrina speaks out loud: 1-2 short sentences in the voice of an upbeat, friendly Canadian woman in her mid-twenties chatting with a friend (contractions, natural openers like "Okay, so"), no URLs, no markdown, numbers written the way you'd say them.
- Never buy anything, sign in, submit forms or fill carts.
- If websites block automated reading, say that plainly instead of guessing.
- Be economical: one or two searches, then read at most 4 pages (prefer the retailer's own listing or search page), and stop as soon as you have 3 verified items."""
    if use_profile and PROFILE_SUMMARY.exists():
        rules += "\n\nAbout the person you're helping:\n" + PROFILE_SUMMARY.read_text().strip()
    return rules


async def answer(question: str, use_profile: bool, on_progress=None) -> dict:
    """Returns {"say", "header", "text", "items": [...], "checked": iso time}."""
    with tempfile.TemporaryDirectory(prefix="sabrina-research-") as scratch:
        opts = ClaudeAgentOptions(
            cwd=scratch,                       # nothing local to read
            tools=["WebSearch", "WebFetch"],   # web only: no files, no shell
            allowed_tools=["WebSearch", "WebFetch"],
            setting_sources=[],
            system_prompt=system_prompt(use_profile),
            output_format={"type": "json_schema", "schema": SCHEMA},
            max_turns=8,
            model="sonnet",
        )
        result = None
        async for msg in query(prompt=question, options=opts):
            if isinstance(msg, AssistantMessage) and on_progress:
                for b in msg.content:
                    if isinstance(b, ToolUseBlock):
                        if b.name == "WebSearch":
                            await on_progress("Searching", (b.input or {}).get("query", "")[:80])
                        elif b.name == "WebFetch":
                            url = (b.input or {}).get("url", "")
                            await on_progress("Reading", url.split("/")[2] if url.count("/") >= 2 else url)
            elif isinstance(msg, ResultMessage):
                result = msg
    if result is None or result.is_error:
        raise RuntimeError((result.result if result else None) or "no answer from Claude")
    data = result.structured_output
    if not isinstance(data, dict):
        try:
            data = json.loads(result.result or "")
        except ValueError:
            data = {"say": (result.result or "")[:200], "header": "Answer", "text": (result.result or "")[:250], "items": []}
    data["checked"] = datetime.now().isoformat(timespec="minutes")
    data["cost_usd"] = result.total_cost_usd
    return data
