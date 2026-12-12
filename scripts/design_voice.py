#!/usr/bin/env python3
"""Designs candidate voices for Sabrina with Qwen3-TTS VoiceDesign (local, Apache-2.0).

Each take is a new voice generated from a text description. Caleb picks one by ear; that take
becomes the reference Sabrina's everyday voice is cloned from (companion/tts.py), so she sounds
like the same person every time.

Usage: .venv/bin/python -I scripts/design_voice.py            -> voices/candidates/take_*.wav
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "voices" / "candidates"
MODEL = "mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit"

LINE = ("Hey Caleb! Okay, so I found three Nike sneakers under a hundred bucks on Nike Canada. "
        "The Tennis Classic is on sale for fifty-nine ninety-nine, which is honestly kind of a steal.")

DESCRIPTIONS = {
    "a": "A young Canadian woman in her mid-twenties. Bright, energetic and warm, smiling while she talks, "
         "natural casual conversational pace, clear standard Canadian English accent.",
    "b": "Upbeat female voice, about twenty-five years old, from Toronto. Friendly, playful and confident, "
         "lively intonation, chatting with a good friend, not like an announcer or a narrator.",
    "c": "Cheerful, expressive young woman in her mid-twenties from Canada, slightly husky warm tone. "
         "Bubbly and genuine, quick natural rhythm with small relaxed pauses, sounds like a real person talking.",
}
TAKES = [("a", 1), ("a", 2), ("b", 1), ("b", 2), ("c", 1)]


def main():
    from mlx_audio.tts.utils import load_model
    OUT.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    model = load_model(MODEL)
    print(f"model loaded in {time.time() - t0:.0f}s", flush=True)
    meta = {}
    for desc, n in TAKES:
        name = f"take_{desc}{n}"
        t = time.time()
        res = list(model.generate_voice_design(text=LINE, language="English", instruct=DESCRIPTIONS[desc]))
        audio = np.concatenate([np.array(r.audio) for r in res])
        sr = res[0].sample_rate if hasattr(res[0], "sample_rate") else 24000
        sf.write(OUT / f"{name}.wav", audio, sr)
        meta[name] = {"description": DESCRIPTIONS[desc], "seconds": round(len(audio) / sr, 2), "sample_rate": sr}
        print(f"{name}: {len(audio) / sr:.1f}s audio in {time.time() - t:.0f}s", flush=True)
    (OUT / "takes.json").write_text(json.dumps({"line": LINE, "model": MODEL, "takes": meta}, indent=2))


if __name__ == "__main__":
    sys.exit(main())
