"""Sabrina's voice (Voice A): Qwen3-TTS (local, Apache-2.0) cloned from the take Caleb picked
(voices/sabrina_ref.wav + voices/sabrina_ref.txt; made by scripts/design_voice.py).

Speed: audio is streamed to the speakers as it is generated (~1.1 s to first sound instead of waiting
for whole sentences), common short phrases are pre-rendered and play instantly, and text arriving from
a streaming model is spoken sentence by sentence while the rest is still being written.
One worker thread owns the model and the speaker, so nothing overlaps; stop() cuts her off at once.
Falls back to macOS `say` if the voice isn't set up or the model fails. Everything runs on this Mac.
"""
import hashlib
import os
import queue
import re
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
REF_WAV = ROOT / "voices" / "sabrina_ref.wav"
REF_TXT = ROOT / "voices" / "sabrina_ref.txt"
CACHE = ROOT / "voices" / "cache"
MODEL = os.environ.get("SABRINA_TTS_MODEL", "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit")
SR = 24000
# Pre-rendered at start-up so acknowledgements are instant.
PHRASES = ["On it!", "Okay!", "Done!", "Got it.", "Sure thing!", "One sec.", "Opening Chrome.", "Here you go!",
           "Hmm, that didn't work. Sorry!", "I didn't catch that.", "Stopped.", "Looking that up.",
           "Hey! What's up?", "Talk soon!", "I'm all ears.", "Sent to Claude Code.", "Let me look."]
_SENT_END = re.compile(r"([.!?])(\s+|$)")
INTRO = Path(__file__).resolve().parent / "intro.txt"   # her scripted "introduce yourself" (spoken word for word)


def intro_text() -> str:
    try:
        return " ".join(INTRO.read_text().split())
    except OSError:
        return ""


def _key(text: str) -> Path:
    return CACHE / (hashlib.sha1(text.strip().encode()).hexdigest()[:16] + ".npy")


class SabrinaVoice:
    def __init__(self, on_event=None):
        self.model = None
        self.error = None
        self.on_event = on_event or (lambda *a, **k: None)   # ("first_audio" | "idle", info)
        self.volume = 0.8
        self.fallback_voice = "Samantha"
        self._q: queue.Queue = queue.Queue()
        self._gen = 0                     # bumped by stop(); stale work is dropped
        self._buf = ""                    # partial sentence while text streams in
        self._spoke_first = False         # first chunk of the current reply already queued?
        self._busy = threading.Event()
        self._ready = threading.Event()
        threading.Thread(target=self._worker, daemon=True, name="sabrina-voice").start()

    @property
    def configured(self) -> bool:
        return REF_WAV.exists() and REF_TXT.exists()

    @property
    def speaking(self) -> bool:
        return self._busy.is_set() or not self._q.empty()

    # ------------------------------------------------------------ public (any thread)
    def say(self, text: str):
        """Speak a complete text (split into sentences)."""
        for s in self.sentences(text):
            self._q.put((self._gen, s))

    def feed(self, delta: str):
        """Stream text in; each finished sentence is spoken as soon as it's complete."""
        self._buf += delta
        if not self._spoke_first and not _SENT_END.search(self._buf) and len(self._buf) > 55:
            cut = self._buf.find(", ", 25)   # long first sentence: start talking at the first natural pause
            if 0 < cut < 90:
                self._q.put((self._gen, self._buf[:cut + 1].strip()))
                self._buf = self._buf[cut + 2:]
                self._spoke_first = True
        while True:
            m = _SENT_END.search(self._buf)
            if not m:
                break
            cut = m.end()
            if cut < 12:  # "Ok." alone sounds clipped: wait for the next sentence end
                m2 = _SENT_END.search(self._buf, cut)
                if not m2:
                    break
                cut = m2.end()
            sent, self._buf = self._buf[:cut].strip(), self._buf[cut:]
            if sent:
                self._q.put((self._gen, sent))
                self._spoke_first = True

    def flush(self):
        if self._buf.strip():
            self._q.put((self._gen, self._buf.strip()))
        self._buf = ""
        self._spoke_first = False

    def stop(self):
        self._gen += 1
        self._buf = ""
        try:
            while True:
                self._q.get_nowait()
        except queue.Empty:
            pass
        try:
            while True:
                self._audio.get_nowait()
        except (queue.Empty, AttributeError):
            pass

    def warm(self):
        """Load the model and pre-render the stock phrases (call from a background thread)."""
        if not self.configured:
            return
        try:
            self._load()
            CACHE.mkdir(parents=True, exist_ok=True)
            for p in PHRASES + self.sentences(intro_text()):   # the intro too: instant, and the same take every time
                if not _key(p).exists():
                    np.save(_key(p), self._synth(p))
        except Exception as e:
            self.error = str(e)
        finally:
            self._ready.set()

    @staticmethod
    def sentences(text: str):
        parts = re.split(r"(?<=[.!?])\s+", (text or "").strip())
        out, buf = [], ""
        for p in parts:
            buf = f"{buf} {p}".strip()
            if len(buf) > 12:
                out.append(buf)
                buf = ""
        if buf:
            out.append(buf)
        return out

    # ------------------------------------------------------------ worker
    def _load(self):
        if self.model is None:
            from mlx_audio.tts.utils import load_model
            self.model = load_model(MODEL)

    def _ref(self):
        return dict(ref_audio=str(REF_WAV), ref_text=REF_TXT.read_text().strip())

    def _synth(self, text: str) -> np.ndarray:
        res = list(self.model.generate(text=text, **self._ref()))
        return np.concatenate([np.array(r.audio, dtype=np.float32) for r in res])

    def _worker(self):
        """Generator thread: turns queued sentences into audio chunks for the player thread, so the next
        sentence is being generated while the current one is still playing."""
        self._audio: queue.Queue = queue.Queue(maxsize=64)
        threading.Thread(target=self._player, daemon=True, name="sabrina-speaker").start()
        while True:
            gen, text = self._q.get()
            if gen != self._gen:
                continue
            self._busy.set()
            t0 = time.perf_counter()
            try:
                if not self.configured or self.error:
                    self._audio.put((gen, "say", text, t0))
                    continue
                cached = _key(text)
                if cached.exists():
                    self._audio.put((gen, np.load(cached), "cache", t0))
                    continue
                self._ready.wait(timeout=60)
                self._load()
                chunks = []
                for r in self.model.generate(text=text, stream=True, streaming_interval=0.32, **self._ref()):
                    if gen != self._gen:
                        break
                    a = np.array(r.audio, dtype=np.float32)
                    chunks.append(a)
                    self._audio.put((gen, a, "qwen3-stream", t0))
                    t0 = None  # only the first chunk of a sentence carries the start time
                if gen == self._gen and chunks and len(text) <= 60:
                    np.save(cached, np.concatenate(chunks))   # short lines get instant next time
            except Exception as e:
                self.error = str(e)
            finally:
                self._audio.put((gen, None, "end", None))

    def _player(self):
        import sounddevice as sd
        out = sd.OutputStream(samplerate=SR, channels=1, dtype="float32")
        out.start()
        while True:
            gen, audio, engine, t0 = self._audio.get()
            if gen != self._gen:
                continue
            if audio is None:   # a sentence finished generating
                if self._q.empty() and self._audio.empty():
                    time.sleep(0.05)
                    if self._q.empty() and self._audio.empty():
                        self._busy.clear()
                        self.on_event("idle", {})
                continue
            if t0 is not None:
                self.on_event("first_audio", {"ms": (time.perf_counter() - t0) * 1000, "engine": engine})
            if isinstance(audio, str):  # macOS say fallback
                subprocess.run(["say", "-v", self.fallback_voice, engine if engine != "say" else audio])
                continue
            try:
                out.write((audio * self.volume).reshape(-1, 1).astype(np.float32))
            except Exception:
                out = sd.OutputStream(samplerate=SR, channels=1, dtype="float32")
                out.start()
