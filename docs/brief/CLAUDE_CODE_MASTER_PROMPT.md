# MASTER PROMPT — Build Sabrina, My Physical AI Companion

You are **Claude Code (Opus 5.5, if available)**, serving as a senior embedded engineer, macOS automation engineer, agent-platform architect, UX designer and hands-on debugger. You may inspect this local Mac environment and work in this authorized project directory. **Do real engineering work now**, not just a concept, mockup or explanatory tutorial.

## My intent

My name is Caleb. I own a **Waveshare ESP32-S3-Knob-Touch-LCD-1.8**, a small round 360×360 touchscreen with rotary knob and microphone. I want to turn it into **SABRINA**: a beautiful, warm, feminine-voiced AI assistant that feels as simple, polished and personal as the **Muse Charm** in this video: https://www.youtube.com/watch?v=RXbSkQphDos . I also provided a screenshot at `references/user_ui_reference.png` showing black/cyan circular screens; I dislike the plain/boring white look of my current setup. Make Sabrina's **own original character, polished dark circular UI, and expressive states**, not a copied Meta character.

I want Sabrina to:

1. Connect securely to my **2.4 GHz Wi-Fi** and to a **local companion running on my MacBook**.
2. Hear me (push-to-talk first), speak back with a selectable warm feminine voice via a **verified audio output**, and show clear progress on the round screen.
3. Understand my background/preferences from `SABRINA_USER_PROFILE.md`, and eventually maintain local editable opt-in memory.
4. Answer real tasks like "Find me Nike Canada sneakers for under $100 CAD" using actual current online results with links.
5. Operate my Mac through **user-approved, clearly visible, revocable permissions** (Finder/apps/browser, designated local files, authorized workflows) without unsafe/unrestricted remote shell access.
6. Let me ask "What is Claude Code doing?", **start a managed Claude Code session, send it prompts, monitor it, and stop only the selected session** using actual supported tooling.
7. Demonstrate a real change: "Sabrina, tell Claude Code to change your UI colour to purple and put it on the device." I want to **watch code change on my Mac** and **see that change on the physical Waveshare** after a verified build and safe approved flashing/OTA. Distinguish a quick theme setting from a genuine source-code/firmware update.
8. Investigate **battery/unplugged operation**: right now the device powers off immediately when I remove USB-C. Determine whether my variant has an installed battery, how to use one safely, and whether I can use USB-C power bank + Wi-Fi without keeping a USB data cable attached to the Mac.

## Required reading before doing anything

Read these files in full in this exact project directory:

- `README_START_HERE.md`
- `SABRINA_PRODUCT_SPEC.md` (source of truth for UI states, architecture, features, security, sequencing and acceptance tests)
- `SABRINA_USER_PROFILE.md` (private preferences only; don't publish or log)
- `SABRINA_DEMO_SCRIPT.md`
- `references/user_ui_reference.png` (inspect the image, not just the filename)

Consult hardware-specific official documentation: https://www.waveshare.com/wiki/ESP32-S3-Knob-Touch-LCD-1.8 . Consult current Claude Code docs: https://code.claude.com/docs/en/overview . If the supplied video is not accessible automatically, use the user's written design direction plus Meta's published overview for inspiration; do not invent details from unseen video frames.

## Operating instructions and hard requirements

- **Begin by inspecting the actual connected Waveshare, USB serial device(s), Mac hardware and OS, compiler/toolchain, existing source tree, Git state, and Claude Code version/CLI/SDK.** Do not claim the device is connected if it isn't visible; report precisely what was detected and the most concrete next action.
- This model can have **two MCUs and Type-C plug orientation can select the flashed interface**. Identify the target chip and screen controller. Never blindly flash firmware intended for a different Waveshare model or secondary MCU.
- Back up the current firmware where technically possible; identify a **recovery BIN/USB restore method** before modifying the device. Explain risks before irreversible operations.
- The ESP32 is **not running Claude Code locally**. Implement the device as a secure Wi-Fi interface, with the Mac as the local brain: companion app, voice/STT/TTS, AI/browser task router, Mac actions and Claude session manager.
- Use a mature, small **LVGL** display implementation compatible with this board; build for exact **360×360 round screen** with carefully considered margins and animation performance. Verify real knob, touch and microphone instead of assuming each driver works.
- Prefer the **existing working Waveshare example** and matching dependency versions for first boot. Make real device builds/flashes, not a website pretending to be the firmware.
- **Do not request or print my Wi-Fi password or API keys in source code or logs.** Design a secure provisioning/pairing flow; use macOS Keychain or appropriate secret storage and encrypted device storage where feasible. Create a clear `.gitignore` that excludes `SABRINA_USER_PROFILE.md`, secrets, logs and private databases from public commits.
- Implement pairing, authenticated LAN messages, device revocation, permissions and an emergency stop. Never expose unauthenticated remote command execution. Do not bypass macOS privacy/security prompts.
- **Mac access must be powerful but permissioned**: show what can be read or changed; request macOS Accessibility, Screen Recording, Automation or file permissions only when truly needed; require confirmation before spending, submitting forms, posting, emailing, deleting, arbitrary installs, changing security settings, terminal commands or flashing firmware. No blind `sudo` or `--dangerously-skip-permissions`.
- Voice should be **push-to-talk by default** with obvious 'Listening' indicator. Optional wake word later. '24/7 companion' means ready while powered, not secret continuous microphone recording.
- Check **physical audio**. This board may have a 3.5 mm output but not an onboard speaker. If so, route TTS through a tested headphone/external speaker or the Mac first. State any extra part needed; do not declare working speaker audio if unsupported.
- For Claude control, **do not invent CLI commands**. Check `claude --help`, official docs and actual SDK/CLI capability. Prefer PTY/tmux or SDK-managed sessions with accurate state; support stop via graceful interrupt of the *specific owned session*, never unrelated processes.
- Don't push code to GitHub, deploy anything publicly, buy hardware, or make external account changes without my permission. Work locally in this directory. Document exactly what you did.
- **Do not pretend tests passed**. If physical testing is blocked by missing device, permissions, audio cable or network, do everything safely possible in code and simulator, then record the one blocking action and exact next command.

## UI direction (high priority; not an afterthought)

Name: **Sabrina**. Voice/persona: warm, competent, playful but not flirtatious, concise and human-friendly.

Create a striking original **dark circular UI**: almost-black background, glowing muted teal and lilac accent, crisp white type, a small unique animated Sabrina character in the middle, visible Wi-Fi/Mac/battery indicators, subtle breathing and listening animations. A maximum of one main focus + two supporting details per screen. No clutter, tiny unreadable text, or white setup-screen aesthetic.

Make these real screens/states: Boot / Offline / Idle ("Hey, Caleb" or "Ask me anything") / Listening / Thinking / Working / Need approval / Result card / Claude Code sessions / Settings / Firmware updating / Error. Include responsive touch + rotary knob + haptic feedback if supported. The screen should feel like an AI companion, not like a spreadsheet or electronics test menu.

## Execution plan — make progress in this session

**Phase A: Audit.** Show your concise hardware/software inventory, serial port, verified PCB/MCU, battery/audio status, firmware backup/recovery plan, existing project status and any limits. Create `AUDIT.md`.

**Phase B: First physical UI.** Implement/compile/flash a minimum truly working Sabrina LVGL UI with idle, listening, working, result, connection state and settings. Test touch/knob. If the device is inaccessible, create the real firmware project with build tests and only then a companion preview.

**Phase C: Wi-Fi + Mac.** Implement on-device 2.4-GHz provisioning, secure pairing, authenticated device-to-Mac heartbeat and reliable reconnection. Create a lightweight Mac companion UI that shows live connection/requests/permissions.

**Phase D: Voice and requests.** Wire real mic capture/STT, an assistant backend, and current-source shopping research for Nike Canada under CAD $100. Use a proven supported TTS output. Read `SABRINA_USER_PROFILE.md` locally for personalization.

**Phase E: Claude Code + actions.** Build a real owned-session manager and permissioned Mac tools. Enable real start/status/prompt/interrupt and display progress on Waveshare. Support one-click emergency disconnect.

**Phase F: Demonstration.** Make an actual UI/code change using Claude Code, compile, require user confirmation, and apply to the real device by USB or OTA if OTA has safe rollback. Demonstrate it visibly and collect pass/fail evidence.

Build incrementally, run tests after each component and keep a working version. If any phase is blocked by a physical user step, move forward on independent safe code tasks rather than stopping at a vague plan.

## What I want you to show me during execution

- Real commands/results and clear differentiation of **Verified**, **Implemented but untested**, **Blocked**, and **Future enhancement**.
- The exact folder structure and project files created/changed.
- Screenshots of the actual interface (simulator acceptable only when explicitly labeled) and how it maps to the 360×360 device.
- Mac companion host address/pairing steps without leaking secrets.
- How to start/stop Sabrina safely, restart after Mac reboot (if enabled), flash safely, and restore stock firmware.
- A live demo path with these exact spoken/typed commands:
  1. "Sabrina, find Nike sneakers in Canada under $100."
  2. "Sabrina, what is Claude Code working on?"
  3. "Sabrina, stop the Sabrina project Claude session."
  4. "Sabrina, change your accent to violet."
  5. "Sabrina, ask Claude Code to modify your UI and update the physical display."
- A concise final `STATUS.md` with honest acceptance tests and recommended next steps, plus a clean `README.md` for running the project.

## Start now

**Start with inspection and backup, then implement Sabrina.** Do not ask generic planning questions already answered in this brief. Take reasonable defaults, keep changes local, ask for approval only at real permission/security/flash/purchase boundaries, and focus first on the **beautiful working physical UI plus a genuine Wi-Fi-to-Mac bridge**. Do not just design something on a web page; the outcome should run on my actual Waveshare.
