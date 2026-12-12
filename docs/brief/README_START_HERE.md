# Sabrina — Physical AI Companion for Waveshare + MacBook

Sabrina is a personal, voice-first AI companion built around the **Waveshare ESP32-S3-Knob-Touch-LCD-1.8** and a local MacBook companion application. Inspired by Muse Charm's *simplicity and personality*, not by any proprietary assets or copied character.

## How to use this package

1. Unzip the whole package into a local project directory, for example `~/Projects/Sabrina`.
2. Connect the Waveshare to the Mac with a **data-capable USB-C cable** (during development/flashing). Keep the Mac on a trusted Wi-Fi network.
3. Open that project directory with **Claude Code** on your Mac, with Opus 5.5 if available in your account.
4. Paste the contents of **`CLAUDE_CODE_MASTER_PROMPT.md`** into Claude Code. Tell Claude to read **every file in this directory**, particularly `SABRINA_PRODUCT_SPEC.md` and `SABRINA_USER_PROFILE.md`.
5. Give Claude the required Mac permissions **only when prompted**, after reviewing the scope. Pair Wi-Fi securely; do not paste passwords or tokens into committed code or chat transcripts.
6. Keep the device plugged in for the initial build/flash. Wireless data and battery-powered operation are separate milestones.

## Contents

- `CLAUDE_CODE_MASTER_PROMPT.md` — complete executable coding-agent brief and work plan.
- `SABRINA_PRODUCT_SPEC.md` — UI details, features, system architecture, security, and acceptance tests.
- `SABRINA_USER_PROFILE.md` — curated personal context, tone and preferences for Sabrina. **Private: do not commit publicly.**
- `SABRINA_DEMO_SCRIPT.md` — real-world demonstration script and test checklist.
- `references/user_ui_reference.png` — uploaded reference screenshot (black/cyan circular display sample).

## References

- Waveshare official wiki: https://www.waveshare.com/wiki/ESP32-S3-Knob-Touch-LCD-1.8
- Waveshare product: https://www.waveshare.com/esp32-s3-knob-touch-lcd-1.8.htm
- Muse Charm inspiration video: https://www.youtube.com/watch?v=RXbSkQphDos
- Muse official overview: https://about.fb.com/news/2026/12/meet-muse-charm-the-on-the-go-device-made-just-for-your-muse/
- Claude Code docs: https://code.claude.com/docs/en/overview

## Ground rules

This package is a build specification. **It has not flashed the device, installed software, paired Wi-Fi, or granted Mac access.** The coding agent must inspect and verify the real environment.

The tiny ESP32 is a device interface. AI inference, internet research, browser automation, permission management and Claude Code session management run on the **MacBook** and/or connected AI service.

**Do not commit `SABRINA_USER_PROFILE.md`, `.env`, API keys, private logs, Wi-Fi secrets or personal data to public GitHub.**
