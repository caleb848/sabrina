"""Per-request latency traces: every stage of a voice/typed request, in ms since it started.

Stages (when they apply): device_audio (seconds of speech), transfer_lag, stt, routed, ack_audio,
llm_first_token, llm_done, action_done, first_audio, speech_done, device_updated.
Kept in memory for the dashboard and appended to logs/latency.jsonl.
"""
import json
import time
import uuid
from collections import deque
from pathlib import Path

LOG = Path(__file__).resolve().parent.parent / "logs" / "latency.jsonl"
RECENT: deque = deque(maxlen=40)


class Trace:
    def __init__(self, source: str, text: str = ""):
        self.id = uuid.uuid4().hex[:6]
        self.source, self.text, self.route = source, text, ""
        self.t0 = time.perf_counter()
        self.ts = time.strftime("%H:%M:%S")
        self.marks: dict[str, float] = {}
        self.facts: dict = {}
        self.closed = False
        RECENT.append(self)

    def mark(self, stage: str, only_first=True):
        if only_first and stage in self.marks:
            return
        self.marks[stage] = round((time.perf_counter() - self.t0) * 1000)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.mark("done")
        LOG.parent.mkdir(exist_ok=True)
        with open(LOG, "a") as f:
            f.write(json.dumps(self.public()) + "\n")

    def public(self):
        return {"id": self.id, "ts": self.ts, "source": self.source, "text": self.text[:120], "route": self.route,
                "marks": self.marks, "facts": self.facts}


def recent():
    return [t.public() for t in list(RECENT)[::-1]]
