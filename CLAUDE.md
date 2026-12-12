# Sabrina: instructions for Claude Code

Sabrina is Caleb's desk assistant. The **device** (Waveshare ESP32-S3-Knob-Touch-LCD-1.8) is her face, ears and knob; the **Mac companion** (`companion/`) is her brain. Caleb is a beginner with embedded work: explain results in plain English and only ask him for a physical action, a password or a real decision.

You may be running as a **managed session started by Sabrina** (voice request from the device). Then keep status lines short, do the change, build, and deploy only when the change should show on the device. Deploying asks Caleb on the device first; if he says "Not now", stop and say so.

## Hardware (verified, not assumed; details in docs/HARDWARE.md)

- Two chips. All firmware goes to the **ESP32-S3** (MAC `44:bd:8d:79:c4:64`, 16 MB flash, 8 MB PSRAM). **Never write to the secondary ESP32-U4WDH.**
- USB-C plug orientation picks the chip: ESP32-S3 = `/dev/cu.usbmodem*`; upside down = CH340 `/dev/cu.usbserial-*` (secondary). `./sabrina` refuses anything but the recorded S3.
- Opening the S3's USB port with the wrong DTR/RTS resets it; always use `./sabrina`. Esptool's USB reset doesn't reach the chip while our firmware runs, so `./sabrina` asks the firmware to jump to download mode (`@bootloader`).
- 360x360 round QSPI panel (SH8601), CST816 touch, DRV2605 haptics, knob on GPIO 8/7 (no push switch), PDM mic on GPIO 45/46, PCM5100A DAC to a 3.5 mm jack (no speaker fitted). GPIO 1 reads the 5 V rail, not a battery.

## Commands (project root)

| Goal | Command |
|---|---|
| Compile | `./sabrina build` |
| Build + flash + boot check (needs approval when run by a managed session) | `./sabrina deploy` |
| Live status | `./sabrina status` |
| Runtime setting, no reflash | `./sabrina set theme=violet` (`teal`, `violet`, `coral`, `mono`; also `brightness`, `haptics`, `reduce_motion`, `mic`, `name`, `clock_24h`) |
| Screenshot of what LVGL draws (USB) | `./sabrina shot` then read the PNG in `screenshots/` |
| Drive a screen for testing | `./sabrina ui '{"t":"assist","state":"thinking"}'` |
| Mic check | `./sabrina mic-test --transcribe` |
| Backup / restore whole flash | `./sabrina backup`, `./sabrina restore <file> --yes` |
| Companion (dashboard, voice, sessions) | `./sabrina companion` |

## Runtime setting vs firmware change (keep these distinct)

- **Runtime** ("change your accent to violet"): `theme` setting, instant, stored on the device, no build.
- **Firmware** ("ask Claude Code to change your UI"): edit C++ under `firmware/sabrina/src/`, `./sabrina build`, then `./sabrina deploy`. Colours of each theme live in `firmware/sabrina/src/ui/theme.cpp` (`THEMES[]`, `PAL`). Character geometry: `src/ui/character.cpp`; artwork masks: `scripts/gen_assets.py` (then rebuild). Layout and screens: `src/ui/ui.cpp`.
- **Colour changes:** the device keeps a saved theme *name* (`theme`, default "teal") and draws that palette from `THEMES[]` in `src/ui/theme.cpp`. To change how Sabrina looks after a flash, edit the colours of the palette in use (e.g. the `"teal"` entry's accent, or the ring/edge colours in `ui.cpp`). Changing the default theme name in `config.h` does nothing on a device that already saved a theme.
- Use the Read/Grep/Glob tools to search and the Edit tool to change source (pre-approved). Shell edits (`sed -i`) trigger approval cards.
- After a visual firmware change, take `./sabrina shot` and look at it. A screenshot is LVGL's rendering, not proof the panel looks right; say so.

## Firmware layout (`firmware/sabrina/`)

- `sabrina.ino` setup order; `lv_conf.h` (LVGL 8.4.0 settings, passed via LV_CONF_PATH).
- `src/board/`: Waveshare drivers (verbatim) + `display.c`, `input.cpp`, `haptics.c`, `mic.cpp`, `board.h` (pins).
- `src/app/`: `config.*` (runtime settings JSON in NVS, validated), `vault.*` (Wi-Fi + link key, pairing code), `net.*` (Wi-Fi, mDNS sabrina.local, NTP Toronto), `link.*` (encrypted TCP link, push-to-talk audio), `serial_cmd.*` (USB `@` commands), `status.*`, `screenshot.*`, `app_state.*` (queues).
- `src/ui/`: `ui.cpp` (pages, states, cards, input), `character.*` (Sabrina), `theme.*`, `icons.h`; `src/fonts/` (scripts/gen_fonts.sh); `src/assets/` (scripts/gen_assets.py).
- Threading rule: only the LVGL task touches LVGL; others post a `UiCmd` (`ui_post`) or update `NetState`.

## Rules

- Flash only through `./sabrina flash|deploy` (identity check + verified backup in `backups/`). Never erase the whole flash, never use `--skip-backup-check`/`--new-device` without Caleb's say-so, never touch the secondary chip.
- Pinned toolchain: ESP32 Arduino core 3.3.12, arduino-cli 1.6.0, Waveshare's LVGL 8.4.0 in `libraries/lvgl` (has their even-height patch), ArduinoJson 7.4.2. Don't upgrade.
- Secrets: Wi-Fi password and link key live only on the device (NVS) and in the macOS Keychain. Never print, log or commit them. `private/` (Caleb's profile) is off limits and git-ignored.
- No pushing to GitHub, no cloud deploys, no purchases, no account changes without Caleb's permission.
- UI text is English and ASCII (the fonts have no curly quotes or em dashes). Time is Toronto.
