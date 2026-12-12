# Sabrina: Phase A audit (2026-12-11)

Everything below was checked on this Mac and this device. "Source" says how.

## Verified

| Item | Finding | Source |
|---|---|---|
| Mac | MacBook Pro Mac15,6, Apple M3 Pro (11 cores), 18 GB, macOS 14.7.1 (23H222) | `system_profiler`, `sw_vers` |
| Mac audio | Output: MacBook Pro Speakers (default; volume was 13% at test time). Input: MacBook Pro Microphone | `system_profiler SPAudioDataType` |
| Claude Code | CLI 2.1.326 at `~/.local/bin/claude`. Agent SDK (Python) `claude-agent-sdk` 0.2.193, which bundles CLI 2.1.346 (used for managed sessions) | `claude --version`, package files |
| Toolchain | arduino-cli 1.6.0, ESP32 Arduino core 3.3.12 (ESP-IDF 5.5), esptool 5.3.1, Node 24.22.1, Python 3.13 venv (uv), ffmpeg | version commands |
| Device model | Waveshare **ESP32-S3-Knob-Touch-LCD-1.8** (not the 1.85/2.1 models): matches Waveshare's 1.8 demo package pin map, panel init and touch address; confirmed working with Waveshare's `08_LVGL_Test` on 2026-12-11 | earlier session + schematic |
| Main MCU (flash target) | ESP32-S3 (QFN56) rev 0.2, MAC `44:bd:8d:79:c4:64`, 16 MB flash, 8 MB octal PSRAM | `esptool chip-id`, firmware status |
| Secondary MCU (never flashed) | ESP32-U4WDH rev 3.1, MAC `48:3f:da:d4:95:a0`, 4 MB | `esptool chip-id` (earlier session) |
| USB orientation | One way: S3 native USB-Serial/JTAG `/dev/cu.usbmodem101` (0x303A:0x1001). Upside down: CH340 `/dev/cu.usbserial-10` to the secondary chip | USB tree logger + chip-id |
| Screen | 360x360 round, SH8601 over QSPI (GPIO 13-18, reset 21), backlight PWM on GPIO 47 | Waveshare `lcd_config.h`, schematic sheet 1 |
| Touch | CST816 at I2C 0x15 (SDA 11, SCL 12): answers at boot; the knob pages and screen respond (Caleb, 2026-12-11) | firmware status + Caleb |
| Knob | Two pulse lines, GPIO 8 (clockwise) / 7; no push switch. Page changes confirmed by Caleb | `04_Encoder_Test`, Caleb |
| Haptics | DRV2605 at 0x5A answers | firmware status |
| Microphone | MSM261D4030H1CPM PDM mic, CLK GPIO 45, DATA GPIO 46 (I2S0 PDM RX). Records audio over USB (`./sabrina mic-test`) | schematic sheets 2 + 4, test recordings |
| Audio out | PCM5100A DAC on GPIO 39/40/41; GPIO 0 drives the CH445P switch that gives the DAC to the S3. Output goes to a **3.5 mm headphone jack** and speaker pads (OUTL/OUTR/SPKL/SPKR) on the base board. **No speaker is fitted.** | schematic sheet 5, Waveshare wiki |
| Supply sense | GPIO 1 "BATT_ADC" is the **5 V rail through 10k/10k**, not a cell voltage. Reads 4.8-4.86 V on USB | schematic sheet 4, firmware |
| Backups | Three verified full-flash images in `backups/` (SHA-256 in `backups/SHA256SUMS.txt`): S3 factory firmware (16 MB, 2026-12-11 01:45), S3 with Caleb Smart Knob 1.0.0 (16 MB, 2026-12-11 23:08), secondary ESP32 (4 MB). Each was checked against the chip's own MD5 | esptool verify-flash |
| Recovery | `./sabrina restore <image> --yes` (checks it's an ESP32-S3 image and that the port is the recorded S3). Waveshare's factory BIN is also in `~/Downloads/ESP32-S3-Knob-Touch-LCD-1.8-Demo/Firmware/` | docs/RECOVERY.md |

## Uncertain

| Item | Why | What would settle it |
|---|---|---|
| Battery fitted? | Waveshare sells this board with and without a 3.7 V 102035 (800 mAh) cell on an MX1.25/PH1.25 socket. The charger and power-path circuit are on the base board, which isn't in Waveshare's published schematic. The screen going dark instantly when USB is pulled points to **no battery fitted** (or a flat one) | Look inside the back cover for a flat pouch cell on a 2-pin plug; check which variant was ordered (the `-EN` / `B-EN` names ship without a battery) |
| Power button behaviour on battery | The wiki lists a power button but doesn't describe a latch | Test once a battery is confirmed |
| Mic level for speech | Room-noise recordings are clean; a speech test needs someone talking at the device | `./sabrina mic-test --transcribe` while speaking |

## Blockers (need Caleb)

1. **Wi-Fi + pairing**: `./sabrina setup` in Terminal (Wi-Fi password typed by Caleb, code from the screen).
2. **Speech test**: hold the screen and talk once the companion links.
3. **Battery**: physical look inside the case (see docs/POWER.md). Don't buy or fit a cell before that.

## Existing project state

- `~/Projects/waveshare-smart-knob`: last night's Caleb Smart Knob firmware + tools (left intact; its image is backed up).
- `~/Projects/Sabrina` (this project): new. Local git initialised, no commits yet. The brief folder in `~/Documents/Claude Code/Experiments/Sabrina_Claude_Code_Build` is untouched (it was copied here; that path contains spaces, which the ESP32 toolchain handles badly).
- Waveshare's download in `~/Downloads/ESP32-S3-Knob-Touch-LCD-1.8-Demo` untouched.

## Limits found

- While our firmware runs, esptool's USB reset doesn't put the S3 into download mode; the tools ask the firmware to do it (`@bootloader`). If the firmware ever doesn't answer, unplug/replug or hold BOOT while plugging in.
- The reference screenshot in the brief (`references/user_ui_reference.png`) is the Caleb Smart Knob contact sheet from 2026-12-11, i.e. what was already on the device, not a separate design.
- The Muse Charm video couldn't be watched automatically; the design follows the written brief and Meta's published overview (personal character, press-and-talk, playful reactions) without copying its look.
