#!/usr/bin/env python3
"""Times each stage of Sabrina's reply pipeline in isolation (Mac side).

Usage: .venv/bin/python -I scripts/bench_latency.py [stt] [sdk] [tts]
Results print as a table and are appended to logs/latency_bench.jsonl.
"""
import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "logs" / "latency_bench.jsonl"
results = {}


def mark(name, seconds):
    results[name] = round(seconds, 3)
    print(f"{name:<44} {seconds * 1000:8.0f} ms", flush=True)


def bench_stt():
    import mlx_whisper
    from companion import voice
    clip = str(ROOT / "voices" / "sabrina_ref.wav")  # 6.2 s of speech
    t = time.time(); voice.transcribe(clip); mark("stt whisper-large-v3-turbo (first, loads model)", time.time() - t)
    for _ in range(2):
        t = time.time(); voice.transcribe(clip); mark("stt whisper-large-v3-turbo (warm, 6.2 s clip)", time.time() - t)


async def bench_sdk():
    from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ResultMessage, query
    opts = ClaudeAgentOptions(tools=["WebSearch", "WebFetch"], allowed_tools=["WebSearch", "WebFetch"], setting_sources=[],
                              system_prompt="You are Sabrina. Reply in one short friendly sentence.", max_turns=3, model="sonnet")
    t = time.time(); first = None
    async for m in query(prompt="Yo, how are you?", options=opts):
        if isinstance(m, AssistantMessage) and first is None:
            first = time.time() - t
        if isinstance(m, ResultMessage):
            mark("ai: Agent SDK + CLI spawn, first text", first or 0)
            mark("ai: Agent SDK + CLI spawn, done", time.time() - t)


def bench_tts():
    import numpy as np
    from companion.tts import REF_TXT, REF_WAV, SabrinaVoice
    v = SabrinaVoice()
    t = time.time(); v._load(); mark("tts load Qwen3 1.7B Base 8-bit", time.time() - t)
    v._synth("Hi.")
    line = "On it! Opening Chrome now."
    t = time.time(); a, sr = v._synth(line); mark(f"tts full sentence ({len(a) / sr:.1f} s audio)", time.time() - t)
    t = time.time(); first = None; n = 0
    for r in v.model.generate(text=line, ref_audio=str(REF_WAV), ref_text=REF_TXT.read_text().strip(), stream=True,
                              streaming_interval=0.32):
        n += len(np.array(r.audio))
        if first is None:
            first = time.time() - t
    mark("tts streaming: first audio chunk", first)
    mark("tts streaming: all chunks", time.time() - t)


def main():
    which = set(sys.argv[1:]) or {"stt", "sdk", "tts"}
    if "stt" in which:
        bench_stt()
    if "sdk" in which:
        asyncio.run(bench_sdk())
    if "tts" in which:
        bench_tts()
    OUT.parent.mkdir(exist_ok=True)
    with open(OUT, "a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **results}) + "\n")


if __name__ == "__main__":
    main()
