# Sabrina architecture

```
  Waveshare ESP32-S3 knob (firmware/sabrina)              MacBook companion (companion/, one process)
  ┌───────────────────────────────┐   Wi-Fi, TCP 4520   ┌──────────────────────────────────────────────────┐
  │ LVGL UI: Home/Talk, MacBook,  │  HMAC handshake +   │ link.py      encrypted link, reconnect, heartbeat │
  │ Claude Code, Usage, Settings  │  AES-256-GCM frames │ main.py      routing, approvals, device feeds,    │
  │ character + moods, haptics    │ <─────────────────> │              dashboard API (127.0.0.1 only)       │
  │ push-to-talk mic (PDM 16 kHz) │  JSON + PCM audio   │ voice.py     Whisper STT (local, warmed, trimmed) │
  │ settings (NVS), vault (key)   │                     │ tts.py       Voice A: Qwen3-TTS clone, streamed   │
  │ USB @commands (setup, flash)  │                     │ assistant.py direct commands / Haiku chat+tools / │
  └───────────────────────────────┘                     │              Sonnet research (web) / memory       │
                                                         │ mac.py       fixed tool registry (Chrome, apps,   │
                                                         │              VS Code, volume...), risk levels     │
                                                         │ sessions.py  managed Claude Code sessions (SDK),  │
                                                         │              live transcripts, interrupt, usage   │
                                                         │ usage.py     API ledger + managed + read-only     │
                                                         │              external session summaries          │
                                                         │ llm.py       API key (Keychain), routing, ledger, │
                                                         │              monthly limit                        │
                                                         │ trace.py     per-request stage timings            │
                                                         │ audit.py     audit log (redacted, 30-day prune)   │
                                                         └──────────────────────────────────────────────────┘
```

## A request, end to end

1. You hold the screen. The device shows Listening, streams 16 kHz PCM to the Mac as encrypted frames, and sends `voice.end` on release.
2. `voice.py` trims silence and transcribes with Whisper (warm, about 0.9 s). The device gets `voice.ack` (your words).
3. `main._route` picks, in order:
   - Claude Code requests (ask/tell Claude, start, stop, status)
   - theme
   - memory ("remember", "forget", "what do you know about me")
   - repeat
   - refusals (delete...)
   - dashboard
   - **direct Mac commands** (`assistant.direct_command`)
   - "best result"
   - research words (Sonnet with web)
   - everything else: Haiku chat with tools
4. Mac actions run through `mac.run()`, with an approval card for "confirm" tools. The device gets `assist` done/error with what happened, and her voice confirms.
5. Replies stream into `tts.py`: cached phrases play instantly, and other sentences are generated and played in parallel. The device shows the Speaking face and the reply text.
6. Everything is traced (`trace.py`) and audited (`audit.py`). The dashboard updates over a WebSocket.

## Claude Code

- `sessions.py` runs **managed** sessions with `ClaudeSDKClient` in `~/Projects/Sabrina`.
- Each session loads the project's CLAUDE.md and `.claude/settings.json` (a tight allowlist).
- Anything else, including every flash, goes through `can_use_tool`. That raises an approval card on Sabrina and the dashboard, with Deny preselected.
- **Interrupt** uses the SDK's `interrupt()` on exactly one session and waits for its final `ResultMessage` to confirm the stop. History is kept.
- Live transcripts go to `logs/sessions/*.md`, opened in VS Code.
- Sessions you start yourself are discovered read-only from `~/.claude/projects` and never touched.
- **Firmware changes:** Claude edits `firmware/sabrina/src`, runs `./sabrina build`, then `./sabrina deploy`. That needs your approval on the device. The deploy:
  1. tells the companion "flashing" (the device shows Updating)
  2. identifies the ESP32-S3 and checks for a verified backup
  3. flashes over USB
  4. watches the boot

  The companion then relinks and reports the new build stamp.

## Security boundaries

- **Device link:** LAN only, the Mac connects outward, mutual authentication with the pairing key, encrypted frames with replay protection, and a "busy" reply for a second Mac.
- **Secrets:** the link key and API key live in the macOS Keychain. The Wi-Fi password and link key are also on the device (NVS). Nothing secret is in the project, git or logs.
- **Dashboard:** 127.0.0.1 only, a per-run token, and Host and Origin checks.
- **Mac actions:** a fixed allowlist with risk levels. There is no shell tool, and no delete/send/buy tools.
- **Emergency stop:** interrupts every managed session, denies approvals, stops speech, cancels requests and disconnects the device until you press Resume.

See also: `docs/PROTOCOL.md`, `docs/SECURITY.md`, `docs/MAC_AUTOMATION.md`, `docs/VOICE_PERFORMANCE.md`, `docs/CLAUDE_USAGE.md`, `docs/RECOVERY.md`, `docs/POWER.md`.
