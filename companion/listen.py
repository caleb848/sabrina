"""Hands-free listening: "Hey Sabrina" standby and phone-call style conversation.

Audio comes from the knob's own microphone (hands-free stream, link kind 3) and stays on this Mac.
  standby  Voice-activity detection (webrtcvad) on 20 ms frames. Each speech segment is checked locally by a
           small Whisper model (~80 ms) for "Hey Sabrina" / "Sabrina ..." at the start. Anything else is
           dropped at once: nothing is saved, logged or sent anywhere.
  call     After the wake phrase, every spoken turn is transcribed (Whisper large-v3-turbo, local) and handled
           like a request; she answers in Voice A and listens again. No touching, no repeating her name.
           Ends on "end our call" / "go to sleep" / "thanks, that's all", or after the follow-up window
           (default 30 s after she finishes speaking; "stay on the call" keeps it open until ended).
  echo     While she speaks (and ~0.4 s after), segments are assumed to be her own voice coming back
           through the knob's mic, EXCEPT a clear "stop"/"wait" or her name, which interrupts her.
"""
import asyncio
import re
import time
from collections import deque

import numpy as np
import webrtcvad

from . import audit, voice

FRAME = 640               # 20 ms of 16 kHz 16-bit mono
WAKE_MODEL = "mlx-community/whisper-base.en-mlx"
WAKE = re.compile(r"^\W*(?:(?:um+|uh+|so|and)\W+)?(?:(?:hey|hi|hello|okay|ok|yo|oh)\W+)?"
                  r"(sabrina|sabreena|sabrena|sabrinna|sabrine|zabrina|sabrinah)\b\W*", re.I)
END_CALL = re.compile(r"\b(end (?:our|the) call|hang up|go to sleep|that'?s all|that is all|goodbye|bye sabrina|"
                      r"talk (?:to you )?later|we'?re done|thanks?,? (?:sabrina,? )?that'?s (?:it|all)|thank you,? that'?s (?:it|all))\b", re.I)
FILLER = {"ugh", "uh", "um", "umm", "hmm", "mm", "mhm", "huh", "oh", "ah", "eh", "hm", "ahem", "cough", "coughing", "sigh"}
# Whisper "hears" these in noise or silence: subtitle credits, and its own prompt word list read back.
HALLUCINATION = re.compile(r"\b(subs|subtitles|captions) by\b|amara\.org|www\.|thanks? (?:you )?for watching|please subscribe|"
                           r"^\W*[\[(][^\])]*[\])]\W*$", re.I)
PROMPT_WORDS = set(re.findall(r"[a-z]+", voice.STT_PROMPT.lower()))
SHORT_REPLY = {"okay", "ok", "yeah", "yes", "no", "yep", "nope", "sure", "alright", "right"}
STOP_TALK = re.compile(r"^\W*(?:sabrina\W+)?(stop|stop talking|wait|hold on|be quiet|shh+|enough|okay stop|pause)\W*$", re.I)


def _rms(frame: bytes) -> float:
    a = np.frombuffer(frame, np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(a * a))) if len(a) else 0.0


class Listener:
    def __init__(self, comp):
        self.c = comp
        self.vad = webrtcvad.Vad(2)
        self.mode = "standby"                 # standby | call
        self.pending = bytearray()
        self.preroll: deque = deque(maxlen=15)  # 300 ms before speech starts
        self.utt: bytearray | None = None
        self.voiced = 0
        self.silence_ms = 0
        self.noise = 40.0                     # adaptive noise floor (RMS)
        self.t_speech_start = 0.0
        self.last_speech = time.time()
        self.call_started = 0.0
        self.stay = False                     # "stay on the call": no inactivity timeout
        self.tts_idle_at = 0.0
        self.busy = False
        self.stats = {"segments": 0, "wakes": 0, "rejected": 0, "echo_dropped": 0, "barge_in": 0}
        self.enabled_stream = False

    # ------------------------------------------------------------ settings
    def end_silence_ms(self):
        return int(self.c.perms.get("end_silence_ms", 700)) if self.mode == "call" else 450

    def follow_up_s(self):
        return 0 if self.stay else int(self.c.perms.get("handsfree_follow_up_s", 30))

    def public(self):
        return {"mode": self.mode, "stream": self.enabled_stream, "stay": self.stay, "follow_up_s": self.follow_up_s(),
                "end_silence_ms": int(self.c.perms.get("end_silence_ms", 700)), "stats": self.stats,
                "noise": round(self.noise, 1)}

    # ------------------------------------------------------------ audio in (event-loop thread)
    def feed(self, pcm: bytes):
        self.enabled_stream = True
        self.pending += pcm
        while len(self.pending) >= FRAME:
            frame = bytes(self.pending[:FRAME])
            del self.pending[:FRAME]
            self._frame(frame)
        if self.mode == "call" and not self.busy and not self.c.tts.speaking and self.utt is None:
            fu = self.follow_up_s()
            quiet_since = max(self.last_speech, self.tts_idle_at, self.call_started)
            if fu and time.time() - quiet_since > fu:
                asyncio.ensure_future(self.end_call("timeout"))

    def _frame(self, frame: bytes):
        rms = _rms(frame)
        try:
            vad = self.vad.is_speech(frame, 16000)
        except Exception:
            vad = False
        speech = vad and rms > max(60.0, self.noise * 2.5)
        if not speech and self.utt is None:
            self.noise = 0.98 * self.noise + 0.02 * rms if rms < self.noise * 3 else self.noise
        if self.utt is None:
            self.preroll.append(frame)
            self.voiced = self.voiced + 1 if speech else max(0, self.voiced - 1)
            if self.voiced >= 3:
                self.utt = bytearray(b"".join(self.preroll))
                self.silence_ms = 0
                self.t_speech_start = time.time()
                self._on_speech_start()
            return
        self.utt += frame
        self.silence_ms = 0 if speech else self.silence_ms + 20
        too_long = len(self.utt) > 16000 * 2 * 20
        if self.silence_ms >= self.end_silence_ms() or too_long:
            pcm, self.utt, self.voiced = bytes(self.utt), None, 0
            self.preroll.clear()
            self.last_speech = time.time()
            dur = len(pcm) / 32000
            if dur >= 0.35:
                self.stats["segments"] += 1
                asyncio.ensure_future(self._segment(pcm, endpoint_ms=self.end_silence_ms()))

    def _on_speech_start(self):
        if self.mode == "call" and not self.c.tts.speaking:
            asyncio.ensure_future(self.c.device_send({"t": "assist", "state": "listening", "title": "Listening", "detail": ""}))

    def echo_window(self) -> bool:
        return self.c.tts.speaking or time.time() - self.tts_idle_at < 0.4

    # ------------------------------------------------------------ segments
    async def _segment(self, pcm: bytes, endpoint_ms: int):
        t_end = time.time()
        if self.echo_window():
            if len(pcm) > 32000 * 3:   # a spoken "stop" is short; longer segments are her own voice
                self.stats["echo_dropped"] += 1
                return
            text = await asyncio.to_thread(voice.transcribe_quick, pcm, WAKE_MODEL)
            if text and (STOP_TALK.match(text) or WAKE.match(text)):
                self.stats["barge_in"] += 1
                self.c.tts.stop()
                audit.record("voice.barge_in", heard=text[:60])
                if WAKE.match(text) and len(WAKE.sub("", text).split()) >= 2:
                    return await self._turn(pcm, t_end, endpoint_ms, strip_wake=True)
                await self.c.assist("listening", "Listening", "Go ahead")
            else:
                self.stats["echo_dropped"] += 1
            return
        if self.mode == "standby":
            text = await asyncio.to_thread(voice.transcribe_quick, pcm, WAKE_MODEL)
            m = WAKE.match(text or "")
            if not m:
                self.stats["rejected"] += 1   # not for her: dropped, nothing kept
                return
            self.stats["wakes"] += 1
            rest = WAKE.sub("", text, count=1).strip(" ,.!?")
            await self.start_call(t_end, quiet=len(rest.split()) >= 2)
            if len(rest.split()) >= 2:
                return await self._turn(pcm, t_end, endpoint_ms, strip_wake=True)
            return
        await self._turn(pcm, t_end, endpoint_ms)

    async def start_call(self, t_end=None, quiet=False, via="voice"):
        was = self.mode
        self.mode, self.call_started, self.stay = "call", time.time(), self.stay if was == "call" else False
        if was != "call":
            audit.record("voice.call_start", via=via)
            tr = self.c.new_trace("wake")
            tr.t0 = t_end and (time.perf_counter() - (time.time() - t_end)) or tr.t0
            tr.route = "wake"
            tr.mark("wake_detected")
            await self.c.device_send({"t": "convo", "on": True})
            await self.c.assist("listening", "Hey!", "I'm listening")
            if not quiet:
                self.c.speak("Hey! What's up?")
            tr.mark("device_updated")
            self.c.broadcast({"type": "listen", **self.public()})

    async def end_call(self, why="ended"):
        if self.mode != "call":
            return
        self.mode, self.stay = "standby", False
        audit.record("voice.call_end", why=why)
        await self.c.device_send({"t": "convo", "on": False})
        await self.c.assist("idle")
        self.c.broadcast({"type": "listen", **self.public()})

    async def _turn(self, pcm: bytes, t_end: float, endpoint_ms: int, strip_wake=False):
        tr = self.c.new_trace("voice")
        tr.t0 = time.perf_counter() - (time.time() - t_end)  # measure from the end of speech
        tr.facts.update({"audio_s": round(len(pcm) / 32000, 2), "endpoint_ms": endpoint_ms, "mode": self.mode})
        await self.c.assist("thinking", "Thinking", "")
        text = await voice.transcribe_pcm(pcm)
        tr.mark("stt")
        if strip_wake:
            text = WAKE.sub("", text or "", count=1).strip(" ,.!?")
        tr.text = text or ""
        if not text:
            await self.c.assist("listening" if self.mode == "call" else "idle", "Listening", "")
            tr.close()
            return
        bare = text.lower().strip(" .!?,")
        words = re.findall(r"[a-z]+", bare)
        if HALLUCINATION.search(text) or (len(words) >= 3 and set(words) <= PROMPT_WORDS):
            tr.route = "voice.ignored_noise"    # not something he said
            await self.c.assist("listening" if self.mode == "call" else "idle", "I'm listening", "")
            return tr.close()
        if bare in FILLER or (bare in SHORT_REPLY and not self.c.brain.last_reply.rstrip().endswith("?")):
            tr.route = "voice.ignored_filler"   # a cough or a lone "okay" isn't a request
            await self.c.assist("listening", "I'm listening", "")
            return tr.close()
        audit.record("voice.transcript", seconds=round(len(pcm) / 32000, 1), text=text, mode=self.mode)
        await self.c.device_send({"t": "voice.ack", "text": text[:80]})
        self.c.broadcast({"type": "heard", "text": text})
        low = text.lower()
        if STOP_TALK.match(text):
            self.c.tts.stop()
            tr.route = "voice.stop_talking"
            await self.c.assist("listening", "Listening", "")
            return tr.close()
        if re.search(r"\b(stop listening|mute (?:the )?mic|turn off (?:the )?mic)\b", low):
            tr.route = "voice.mute"
            self.c.speak("Okay, I'll stop listening. Turn hands-free back on in Settings or the dashboard.")
            await self.end_call("muted")
            await self.c.set_device_config({"handsfree": False})
            return tr.close()
        if re.search(r"\b(stay on (?:the )?(?:call|line)|keep listening|don'?t hang up)\b", low):
            self.stay = True
            tr.route = "voice.stay"
            self.c.speak("Sure, I'll stay on until you end the call.")
            return tr.close()
        if re.search(r"^\W*(?:let'?s )?(?:start|have) a conversation\W*$", low):
            tr.route = "voice.start_call"
            self.c.speak("I'm all ears.")
            return tr.close()
        if END_CALL.search(low):
            tr.route = "voice.end_call"
            self.c.speak("Talk soon!" if "sleep" not in low else "Okay, going to sleep. Say hey Sabrina when you need me.")
            await self.end_call("asked")
            return tr.close()
        self.busy = True
        try:
            await self.c.handle_request(text, "voice", tr)
        finally:
            self.busy = False
            self.last_speech = time.time()

    def note_tts_idle(self):
        self.tts_idle_at = time.time()
        if self.mode == "call":
            asyncio.ensure_future(self.c.assist("listening", "I'm listening", "Just keep talking"))
