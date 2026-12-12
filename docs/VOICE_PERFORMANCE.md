# Voice and response performance

All numbers below were measured on this MacBook Pro (M3 Pro, 18 GB) and the real device on 2026-12-12. Every request is traced (`companion/trace.py`). The dashboard's **Speed** panel shows each stage, and `logs/latency.jsonl` keeps the history.

## Where the time went (before)

| Stage | Measured | Finding |
|---|---|---|
| Device audio to Mac | 0 to 2 ms after release | Not a bottleneck. Audio streams while you talk. |
| Speech-to-text (Whisper large-v3-turbo) | **3,951 ms** for a 9.3 s hold | The warm-up used silence, so the first real request paid the decoder's start-up cost. Silence in long holds also cost time. |
| "Thinking" for every request | 1.7 to 4 s+ | Every request went through the Claude Agent SDK, which starts a Claude Code process each time, often with web search. One question cost **$4.72**. |
| Voice A, before playback started | 3.0 s for a 1.8 s sentence | Each sentence was fully generated before playing. The next sentence waited for the previous one to finish playing. |

## What changed

1. **Direct commands skip the AI.** "Open Chrome and search X", tabs, apps, volume and VS Code are matched by pattern in about 0.01 to 2 ms and run immediately (`companion/assistant.py: direct_command`).
2. **Instant acknowledgement.** "On it!" and other stock phrases are pre-rendered in Voice A at start-up and play from cache in under 40 ms.
3. **Whisper is warmed up on real speech**, and silence is trimmed relative to the room's noise floor before transcription.
4. **Chat uses Claude Haiku 5.5 over the API with streaming.** Sentences are spoken while the rest is still being written.
5. **Voice A streams to the speakers** (Qwen3-TTS `stream=True`). A generator thread and a player thread run in parallel, so the next sentence is generated while the current one plays.
6. **Shorter replies.** Usually one sentence for quick chat.
7. **Research caps.** Sonnet 5.5 web fetches are capped at 6,000 tokens and 3 pages, with prompt caching on.

## After (measured)

| Request | Stage timings |
|---|---|
| Typed "open a new Chrome tab and search Arsenal" | Routed **1 ms**. "On it!" starts at **7 to 38 ms**. Chrome search done **227 to 666 ms**. Device updated at the same moment. |
| Voice, same command (before the STT fix) | STT 3,951 ms, then Chrome **420 ms** after the transcript. |
| Voice chat after the fixes ("how are you doing today") | STT **896 ms**, Haiku first words **1.4 s**, Voice A starts **2.7 s** (all from release). |
| Typed chat | Haiku first token **579 to 615 ms**. Voice A starts **0.64 s** (cached first sentence) or **1.9 s** (streamed). A 3-sentence reply finished speaking at 13.6 s before the pipeline and 6.7 s after. |
| Shopping research, Sonnet 5.5 at **max** effort (Caleb's choice) | Before caps: 177 s, about $2.04 (897K input tokens). After caps and caching: **188 s, about $0.42**. Almost all of that time is max-effort thinking (23.6K output tokens). |

Component benchmarks (`scripts/bench_latency.py`, `logs/latency_bench.jsonl`):

- **Whisper turbo:** 0.75 to 0.86 s warm for 6 to 11 s of audio; 2.3 s cold.
- **Voice A on the 1.7B model:** first sound 1.1 to 1.8 s, about 1.3× real time.
- **The 0.6B model:** 1.74× real time, first sound about 0.7 s sooner. Caleb compared both by ear and **kept 1.7B (Voice A as he chose it)**.

## Constraints and options

- **Research at max effort takes about 3 minutes.** Setting Sonnet effort to `high` (dashboard > Usage) should cut that substantially. Not measured yet.
- **Voice A's first sound is bounded by the model** (about 1.1 s or more for uncached text). Stock phrases are instant. Every short line she says is cached, so it's instant next time.
- **The Mac's output volume was 6 to 13%** during testing; turn it up to hear her.
