"""Speech in and out, both on this Mac.

- Speech-to-text: Whisper running locally on Apple Silicon (mlx-whisper). Audio never leaves the Mac.
  The model (~1.6 GB) downloads from Hugging Face on first use into ~/.cache/huggingface.
- Text-to-speech: macOS `say` with a selectable voice, played on the Mac's speakers. (The knob has a
  3.5 mm jack + speaker pads but no speaker; device audio is a later milestone.)
"""
import array
import asyncio
import math
import os
import tempfile
import wave
from pathlib import Path

# small.en: ~350 ms per command vs ~720 ms for large-v3-turbo, same accuracy on Caleb's commands (bench 2026-12-12)
STT_MODEL = os.environ.get("SABRINA_STT_MODEL", "mlx-community/whisper-small.en-mlx")
_say_proc = None


STT_PROMPT = "Sabrina, Claude Code, ProjectSignal, Cedar, Arsenal, Nike Canada, Caleb."   # spelling hints for names

def pcm_stats(pcm: bytes):
    a = array.array("h", pcm)
    if not a:
        return 0.0, 0
    rms = math.sqrt(sum(x * x for x in a) / len(a))
    return rms, max(abs(x) for x in a)


def write_wav(path: str, pcm: bytes, rate: int = 16000):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)


def transcribe(wav_path: str) -> str:
    import mlx_whisper
    r = mlx_whisper.transcribe(wav_path, path_or_hf_repo=STT_MODEL, language="en",
                               condition_on_previous_text=False, no_speech_threshold=0.6,
                               initial_prompt=STT_PROMPT)
    text = (r.get("text") or "").strip()
    # Whisper invents these on near-silence.
    if text.lower().strip(" .!") in {"thank you", "thanks for watching", "you", "bye", ""}:
        return ""
    return text


def trim_silence(pcm: bytes, rate: int = 16000) -> bytes:
    """Drops silence before and after the words (a long hold is mostly silence)."""
    import numpy as np
    x = np.frombuffer(pcm, np.int16).astype(np.float32)
    if len(x) < rate // 2:
        return pcm
    frame = rate // 50
    e = np.sqrt(np.convolve(x * x, np.ones(frame) / frame, "same"))
    idx = np.where(e > max(60.0, float(np.percentile(e, 20)) * 3.5))[0]  # relative to the room's noise floor (the device mic is quiet)
    if not len(idx):
        return pcm
    s, t = max(0, idx[0] - rate // 4), min(len(x), idx[-1] + int(rate * 0.35))
    return x[s:t].astype(np.int16).tobytes()


def warm_clip() -> bytes:
    """Real speech for warming Whisper up (silence skips the decoder, leaving it cold)."""
    import numpy as np
    import soundfile as sf
    from scipy.signal import resample_poly
    a, sr = sf.read(str(Path(__file__).resolve().parent.parent / "voices" / "sabrina_ref.wav"))
    return (resample_poly(a, 2, 3) * 20000).astype(np.int16).tobytes()


def transcribe_quick(pcm: bytes, model: str, rate: int = 16000) -> str:
    """Fast check with a small model (wake phrase / "stop"). No prompt: a hint like "Hey Sabrina" would make
    Whisper hallucinate the name on noise. The audio is never written to disk."""
    import mlx_whisper
    import numpy as np
    a = np.frombuffer(trim_silence(pcm, rate), np.int16).astype(np.float32) / 32768.0
    if len(a) < rate // 4:
        return ""
    r = mlx_whisper.transcribe(a, path_or_hf_repo=model, language="en", condition_on_previous_text=False,
                               no_speech_threshold=0.6)
    return (r.get("text") or "").strip()


async def transcribe_pcm(pcm: bytes, rate: int = 16000) -> str:
    pcm = trim_silence(pcm, rate)
    fd, path = tempfile.mkstemp(suffix=".wav", prefix="sabrina-")
    os.close(fd)
    try:
        write_wav(path, pcm, rate)
        return await asyncio.to_thread(transcribe, path)
    finally:
        os.unlink(path)  # no recordings are kept


async def speak(text: str, voice: str = "Samantha", rate: int = 185):
    global _say_proc
    stop_speaking()
    if not text:
        return
    _say_proc = await asyncio.create_subprocess_exec("say", "-v", voice, "-r", str(rate), text)
    await _say_proc.wait()


def stop_speaking():
    global _say_proc
    if _say_proc and _say_proc.returncode is None:
        _say_proc.terminate()
    _say_proc = None
