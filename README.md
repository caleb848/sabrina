# Sabrina

Sabrina is a personal desk assistant built on a **Waveshare ESP32-S3-Knob-Touch-LCD-1.8**: a 1.8-inch round touchscreen with a rotary knob and a microphone.

- **The device is her face, ears and knob.** Her original animated character and status show on the screen. You hold the screen to talk, the knob moves between pages, and haptics give feedback.
- **The Mac is her brain.** It turns your speech into text (Whisper, running locally), finds real web answers (Claude with web search), and runs and stops Claude Code sessions with approvals. It also speaks her replies in her own voice (Qwen3-TTS, running locally).
- The device and the Mac talk over Wi-Fi through an encrypted, mutually authenticated link. USB is only needed for power, flashing and setup.

## Hardware I used

- **Waveshare ESP32-S3-Knob-Touch-LCD-1.8** (listed on Amazon as "Waveshare ESP32-S3 1.8inch Knob Display Development Board"): [buy on Amazon.ca](https://www.amazon.ca/dp/B0FDL4FJ13)

## Quick start

```sh
cd ~/Projects/Sabrina
./sabrina status          # device over USB: firmware, Wi-Fi, pairing, hardware
./sabrina setup           # once: Wi-Fi (2.4 GHz) + pair this Mac. Type the password and the code shown on Sabrina
./sabrina companion       # the brain: opens the dashboard at http://127.0.0.1:8765 (this Mac only)
```

Then hold Sabrina's screen and talk. Release to send; drag your finger away to cancel. You can also type into "Ask Sabrina" on the dashboard.

Things to try:

- "Find Nike sneakers in Canada under $100."
- "What is Claude Code working on?"
- "Stop the Sabrina project Claude session."
- "Change your accent to violet." This is a runtime setting: instant, no reflash.
- "Ask Claude Code to make your accent ring violet and put it on the device." This is a real firmware change: Claude edits the code, builds, asks you on the device, flashes over USB, and Sabrina reconnects with the new build.

To stop, press Ctrl+C in the companion's Terminal. To stop everything at once, use **Emergency stop** on the dashboard.

## The device

| Control | What it does |
|---|---|
| Hold the screen (Home) | Push to talk. "Listening" shows with a live waveform |
| Tap | Select, confirm, dismiss. During "Thinking"/"Working", tap twice to cancel |
| Turn the knob | Home, then Claude Code, then Settings. Also scrolls lists and result cards, and changes values while editing |
| Long-press on a list page | Back to Home |
| Swipe left/right | Change page. Swipe down closes a result card |

**Screens:** boot, offline (with the reason), idle, listening, thinking, working (with a progress ring), done, error, firmware updating, result card, approval (Deny preselected), pairing code, Claude Code sessions, Settings (theme, brightness, haptics, motion, microphone, Wi-Fi, Mac, About).

## Commands (`./sabrina -h`)

| | |
|---|---|
| `build`, `deploy` | compile; build + flash + boot check (flashes only the recorded ESP32-S3, and only with a verified backup) |
| `status`, `set theme=violet`, `ui '<json>'`, `shot` | live status; runtime settings; drive a screen; screenshot (LVGL's rendering) |
| `setup`, `unpair` | Wi-Fi + pairing; revoke |
| `mic-test --transcribe` | record from the device mic and transcribe it |
| `backup`, `restore <img> --yes`, `ports`, `monitor` | recovery and diagnostics (docs/RECOVERY.md) |
| `companion`, `dashboard` | run the brain; reopen its dashboard |

## Layout

```
firmware/sabrina/        ESP32-S3 firmware (Arduino + LVGL 8.4): board drivers, link, UI, character
companion/               Mac companion (Python): link, voice, research, Claude sessions, dashboard
tools/sabrina.py         the ./sabrina CLI
scripts/                 build, fonts, character art, voice design, screenshots of every state
voices/                  Sabrina's chosen voice reference (made by scripts/design_voice.py)
docs/                    HARDWARE, PROTOCOL, SECURITY, RECOVERY, POWER; docs/brief = the original brief
private/                 Caleb's profile (git-ignored)
backups/                 verified full-flash images (git-ignored)
AUDIT.md, STATUS.md      what was checked; what works, with evidence
```

## Rebuilding from scratch

- The toolchain is pinned: arduino-cli 1.6.0, ESP32 Arduino core 3.3.12, ArduinoJson 7.4.2, and **Waveshare's LVGL 8.4.0**.
- `libraries/` isn't in git because it's 157 MB. Restore it from `~/Downloads/ESP32-S3-Knob-Touch-LCD-1.8-Demo/Arduino/libraries/lvgl` (plus ArduinoJson 7.4.2) or from `~/Projects/waveshare-smart-knob/libraries`.
- Python dependencies are in `requirements.txt`. `./sabrina` creates `.venv` on first run.
- Models download on first use into `~/.cache/huggingface`: Whisper large-v3-turbo (about 1.6 GB) and Qwen3-TTS 1.7B Base 8-bit (about 2.4 GB). The VoiceDesign model (about 2.4 GB) is only needed to design a new voice.

## Status

See **STATUS.md** for what's verified on the hardware, what's implemented but untested, and what's blocked.
