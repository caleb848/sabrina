"""Sabrina's own voice: Qwen3-TTS (local, Apache-2.0) cloned from the reference take Caleb picked
(voices/sabrina_ref.wav + its transcript in voices/sabrina_ref.txt; made by scripts/design_voice.py).

Replies are spoken sentence by sentence: the next sentence is generated while the current one plays,
so she starts talking after the first sentence is ready. Falls back to macOS `say` if the voice
isn't set up or the model fails. Everything runs on this Mac.
"""
import asyncio
import os
import re
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
REF_WAV = ROOT / "voices" / "sabrina_ref.wav"
REF_TXT = ROOT / "voices" / "sabrina_ref.txt"
MODEL = os.environ.get("SABRINA_TTS_MODEL", "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit")


class SabrinaVoice:
    def __init__(self):
        self.model = None
        self.error = None
        self._lock = asyncio.Lock()
        self._player = None
        self._current = None

    @property
    def configured(self) -> bool:
        return REF_WAV.exists() and REF_TXT.exists()

    def _load(self):
        from mlx_audio.tts.utils import load_model
        self.model = load_model(MODEL)

    async def warm(self):
        if not self.configured or self.model:
            return
        try:
            await asyncio.to_thread(self._load)
            await asyncio.to_thread(self._synth, "Hi.")
        except Exception as e:
            self.error = str(e)

    def _synth(self, text: str):
        res = list(self.model.generate(text=text, ref_audio=str(REF_WAV), ref_text=REF_TXT.read_text().strip()))
        audio = np.concatenate([np.array(r.audio) for r in res])
        sr = getattr(res[0], "sample_rate", 24000)
        return audio, sr

    @staticmethod
    def sentences(text: str):
        parts = re.split(r"(?<=[.!?])\s+", text.strip())
        out, buf = [], ""
        for p in parts:  # keep very short bits attached so the rhythm stays natural
            buf = f"{buf} {p}".strip()
            if len(buf) > 40:
                out.append(buf)
                buf = ""
        if buf:
            out.append(buf)
        return out

    async def speak(self, text: str, volume: float = 1.0, fallback_voice: str = "Samantha"):
        self.stop()
        self._current = asyncio.current_task()
        if not text:
            return
        if not self.configured or self.error:
            await self._play_say(text, fallback_voice)
            return
        async with self._lock:
            if not self.model:
                await asyncio.to_thread(self._load)
            import soundfile as sf
            queue = self.sentences(text)
            nxt = asyncio.create_task(asyncio.to_thread(self._synth, queue[0]))
            for i in range(len(queue)):
                audio, sr = await nxt
                if i + 1 < len(queue):
                    nxt = asyncio.create_task(asyncio.to_thread(self._synth, queue[i + 1]))
                fd, path = tempfile.mkstemp(suffix=".wav", prefix="sabrina-say-")
                os.close(fd)
                try:
                    sf.write(path, audio, sr)
                    self._player = await asyncio.create_subprocess_exec("afplay", "-v", f"{volume:.2f}", path)
                    await self._player.wait()
                finally:
                    os.unlink(path)

    async def _play_say(self, text, voice):
        self._player = await asyncio.create_subprocess_exec("say", "-v", voice, text)
        await self._player.wait()

    def stop(self):
        if self._player and self._player.returncode is None:
            self._player.terminate()
        if self._current and not self._current.done() and self._current is not asyncio.current_task():
            self._current.cancel()
        self._player = None
