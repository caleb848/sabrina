# SABRINA — Product Requirements and Technical Specification

**Project:** Sabrina, a physical AI companion for Caleb's Waveshare / MacBook
**Platform:** Waveshare **ESP32-S3-Knob-Touch-LCD-1.8** + local MacBook companion + user-approved AI services
**Design North Star:** Muse Charm's delightful personal-assistant simplicity, expressed as an **original Sabrina interface**. The hardware is circular, not square; build for its actual 360×360 display.
**User's video:** https://www.youtube.com/watch?v=RXbSkQphDos
**User's screenshot:** `references/user_ui_reference.png` — minimalist black background, cyan circular accents, clock/volume/brightness/settings illustrations. It is a design cue, not proof of the user's currently flashed firmware.

## 1. First: interrogate the hardware and software; do not guess

Prior notes identify the physical device as the Waveshare **ESP32-S3-Knob-Touch-LCD-1.8**, NOT a similar 1.85/2.1/AMOLED model. Verify with serial logs, board ID, markings, or Waveshare documentation before flash. Verify exact PCB revision, screen driver and touch wiring. Product descriptions report:

- **ESP32-S3 + secondary ESP32**, dual MCU; the **USB-C plug orientation can affect which MCU/serial interface is visible**. Detect which chip the cable is accessing before flashing.
- **1.8-inch round 360×360 capacitive touchscreen**, rotary encoder around screen, microphone, 2.4 GHz Wi-Fi and Bluetooth, vibration/haptics, microSD/TF, audio decoder + **3.5-mm audio jack**, 16 MB flash / 8 MB PSRAM in common revisions (verify).
- Optional **3.7 V lithium battery** with charger management, not guaranteed installed or functional. **User confirmed display goes dark immediately if USB-C is unplugged.** Do not promise unplugged operation before investigating battery.
- Board may **lack an integrated loudspeaker**; test 3.5-mm audio output with compatible headphones or powered speaker, or use MacBook audio initially. Do not make the UI depend on a speaker if absent.
- Use Waveshare's model-specific `08_LVGL_Test`, `05_WIFI_AP`, `06_WIFI_STA`, `07_Audio_Test` and device examples as references. Do not mix with unrelated screen drivers or chip pins.
- Look for original BIN / recovery method, take backup of applicable flash **before replacing the user's current UI** if possible, and record a restoration recipe. Avoid destructive flash/erase without an approved fallback.

Official documentation: https://www.waveshare.com/wiki/ESP32-S3-Knob-Touch-LCD-1.8
Product: https://www.waveshare.com/esp32-s3-knob-touch-lcd-1.8.htm

## 2. Desired finished experience

Sabrina is **one personal assistant**, not a complicated multi-app launcher. When the device wakes, show her original animated identity in the center, a small status indicator, and a single hint for how to speak. Interaction is direct: touch/knob -> voice/request -> visible progress -> short helpful answer -> optionally take an authorized Mac action.

Sabrina should be available 24/7 **when powered and connected**, subject to Mac sleeping, Wi-Fi and app availability. "Always available" does **not** mean secretly recording 24/7. Start with push-to-talk and obvious recording indicators. Optional wake word only after proven local feasibility and explicit opt-in.

### Visual language

- Aesthetic: elegant, premium, quiet, warm, original, minimal. **No default white screens**, excessive widgets, dashboard clutter, or dense miniature text.
- Background: near-black `#090D13`, secondary charcoal `#121923`, soft off-white `#F5F7FA` typography.
- Accent: soft luminous teal `#39D7CF` with restrained lilac/violet `#A69BFF`; user-selectable themes (teal, violet, warm coral, monochrome).
- Big central element: **Sabrina's original character**, designed for crisp silhouette and expressive motion at 360×360. Suggested concept: small glowing floating orb/persona with two expressive eyes, subtle smile, and a translucent ribbon/hair-like trail; not an imitation of Muse's cuddly white mascot or its trademark shape.
- Circular screens: generous safe margins (~24–30 px for text), centered composition, unobtrusive top arc (Wi-Fi/Mac/battery), 1–2 lines of legible text at a time. Use readable type, icons and LVGL assets. Avoid long scrolling paragraphs on a 1.8-inch display.
- Motion: gentle breathing/bobbing at idle, audio-reactive wave while listening, orbit/pulse while thinking, purposeful micro-animation while working, subtle delight on completion. Aim smooth but respect CPU/RAM and battery. Prioritize responsiveness over decorative animation.
- Inspiration: Muse Charm user interaction patterns (personality, tap/voice, progress feedback) + uploaded dark/cyan circular screenshot. Do not download/copy Muse source files, mascot, fonts, brand marks, sound packs or proprietary assets.

### Required interface states

| State | Display | Interaction |
|---|---|---|
| Boot | Tiny Sabrina mark + 'Connecting…' | Nonblocking recovery path |
| Idle/Ready | Original Sabrina character; 'Ask me anything'; Wi-Fi/Mac status | Touch-hold or mapped hardware button to talk; knob selects quick action |
| Listening | Large animated mic waveform + visible 'Listening' | Release to send; cancel gesture |
| Thinking | Sabrina pulse, 'Thinking…' | Cancel request |
| Working | 'Searching Nike Canada…' / 'Claude is coding…' + progress | Tap for details; knob scroll |
| Approval needed | Short explanation of intended action | Deliberate approve/deny; destructive actions may require Mac confirmation |
| Result | Small readable card, short summary and next action | Swipe/tap to expand, send to Mac for full info |
| Session controls | List of owned Claude Code sessions and state | Choose project, start, resume, interrupt, see last activity |
| Settings | Wi-Fi, Mac pairing, voice, display theme, brightness, volume, privacy | Knob/touch navigation |
| Offline/error | Clear reason ('Mac offline', 'Wi-Fi lost', etc.) and retry | Never claim action succeeded until verified |
| OTA update | Current version, download/build/flash progress | Safe rollback and recovery instructions |

### Input mapping

- Short tap: select/acknowledge.
- Press-and-hold screen: push-to-talk; release sends audio.
- Rotate knob: navigate items, change volume or brightness contextually; affordance must show what rotates.
- Long press (screen/physical button if supported): quick settings; avoid collision with voice gesture.
- Haptic short buzz: accepted command; double buzz: needs approval/error. Reduce-motion and haptic-off options.
- Accessible alternative: all core requests available from Mac companion text input even before voice works.

## 3. Architecture — Mac is the brain, Waveshare is the face

```text
  Waveshare ESP32-S3 (LVGL touch + knob + microphone + Wi-Fi)
                  |  Authenticated local connection
                  v
  Sabrina Mac Companion (local app/service, launched with user consent)
       |            |               |                |
  Audio/STT/TTS  AI task router    Mac actions      Claude session manager
       |            |               |                |
  optional voice  web/browser      Finder/files     managed PTY/tmux/SDK
  service         shopping/tools   macOS APIs       start/status/interrupt
       \______________________ results __________________/
                  |
                  v
        Small response card + spoken answer on device
```

### Firmware (ESP32 side)

- Use a project-appropriate, reproducible **ESP-IDF / Arduino with LVGL** stack, maintaining compatibility with the exact hardware demo and known drivers. Do not upgrade LVGL randomly before first boot; pin versions.
- Modules: display/UI state machine, touch, rotary encoder, haptics, audio capture, audio output if supported, Wi-Fi provisioning, authenticated messaging, settings, OTA, power management, debug logs.
- Wi-Fi: support **2.4 GHz** (not 5 GHz-only SSIDs); secure initial provisioning on the device via temporary AP and local setup interface, or another supported mechanism. Avoid storing SSIDs/passwords in source control. Recover from router/IP changes, power loss and network outages.
- Network: prefer authenticated WebSocket/event protocol to companion, mDNS discovery and approved local transport; TLS where feasible and certificate/pin validation for production. If local-network plaintext is used only for a temporary demo, explicitly label limitations; never expose it to the public Internet.
- Pair with a temporary code/QR or equivalent explicit one-time approval at the Mac. Persist minimal credentials securely; provide unpair/reset.
- Messages: `device.hello`, `device.health`, `voice.start/chunk/end`, `request.create`, `request.cancel`, `approval.request/response`, `session.list`, `session.start`, `session.interrupt`, `session.status`, `result.card`, `ui.theme`, `firmware.update_status` (exact schema to be documented and tested).
- Never report `done` before a verifiable Mac-side acknowledgement.

### Mac companion

- Build a **local user-level service**, not an unexplained privileged daemon. Prefer existing stack after inspecting project; small Node.js/TypeScript or Python app are acceptable.
- Provide simple localhost dashboard with device connection state, active Claude sessions, transcript/request history, permissions, queued approvals, firmware build/update progress and a text box for testing without voice.
- Optional menu-bar status and `launchd` user LaunchAgent for auto-start **only with user approval**. Handle Mac sleep, locked screen and reconnection truthfully.
- Tool adapters: web research/browser, approved folders and file search, opening files/apps/URLs, AppleScript/Shortcuts (where safe), clipboard, optional macOS Accessibility + Screen Recording for visible UI interaction, and Claude Code session control. Check permissions explicitly. Never promise unrestricted Mac access without macOS authorizations.
- The app should support **broad functionality through narrowly scoped, visible, revocable user permissions**. Include a local kill switch, audit log, and deny-by-default policies for actions with external effects.
- Do not publish a server endpoint to WAN or use a cloud tunnel automatically. Never set an agent to unrestricted shell execution with no confirmation.

### Claude Code session management — crucial demo

- First inspect installed **Claude Code CLI**, SDK and supported session features. Consult current docs; do not assume unsupported commands like `claude stop <id>` or `claude agents --json` exist.
- Implement **managed sessions** started by companion using a persistent PTY/tmux or a supported Agent SDK. Store stable IDs, cwd, project, start/last activity time, running/awaiting approval/idle/completed/error and safe summarized output.
- `Start session`: launch a new managed Claude Code session in selected authorized project and report real state.
- `Send prompt`: queue the user's text/voice prompt into selected managed session, with permission controls inherited from actual Claude Code config.
- `What is Claude doing?`: show sessions the companion can accurately observe; mark external VS Code/desktop sessions 'not managed' rather than inventing their status.
- `Stop session`: gracefully interrupt **only the selected managed process**, e.g. PTY Ctrl+C/manager-specific cancel, and verify stopped state. Do not kill unrelated terminals or other Claude jobs. Use confirmation for destructive interruptions if unsaved work is likely.
- `Pause`: offer only if a meaningful supported mechanism exists; otherwise explain 'interrupt/resume' distinction. Resumption should use officially supported session options and documented stored context.
- Real code output must stream to local logs and small readable device statuses, with sensitive content redacted.
- The user should be able to **watch Claude Code visibly edit and build on Mac while the screen reports progress**. For code changes, show changes/diff, tests, build result, flash/OTA result, verification.

### AI tasks and capabilities (incremental)

1. **Shopping research** — "Find me a Nike sneaker in Canada under $100": browse real pages or available browser/search connectors, show retailer, price in CAD, source URL, stock uncertainty, date checked, and up to 3 recommendations. Do not buy without final confirmation. Handle website automation restrictions and captchas honestly.
2. **Personalized assistant** — consult `SABRINA_USER_PROFILE.md` for tone, Ontario location, work interests, preferences and common tools. Maintain an editable opt-in local memory store separate from system prompts.
3. **Mac tasks** — open approved app/folder, search approved local documents, summarize selected files, generate a draft email/message, operate user-approved browser workflows, open related results on Mac for full detail.
4. **Claude Code operations** — start, send instruction, query status, interrupt/continue a managed session, show failures and allow selecting a project.
5. **Dynamic hardware UI** — user asks "change Sabrina's theme to purple" (instant local theme setting) vs "ask Claude to change Sabrina's UI code to purple and deploy it" (actual code modification, build, authorized firmware flash/OTA). **Keep these two demo paths distinguishable.**
6. **Marketing help** — project status/draft updates, creative QA, media reporting/ads work, dashboard summaries through explicitly connected local/project files.
7. **Optional integrations** — calendar, email, reminders, GitHub, Google Ads, GA4 etc. These need separately authorized accounts/scopes and should not be silently activated.
8. **Long-term** — local wake word if viable; battery; durable notifications; robust over-the-air updates; potentially more sensors and a standalone hub/mini-server if the user wants the Mac off. Mark these as extensions, not launch blockers.

### Voice and audio

- Start with **push-to-talk**, visible mic-active state, transcription on Mac, a fast answer returned as text.
- Prefer streaming microphone audio to the Mac over authenticated Wi-Fi. Test sample rate, buffering, latency, disconnections and privacy.
- Use appropriate STT: local transcription first if feasible, or external service only if approved. Configure TTS with a warm feminine voice and let Caleb change voice/speed. **Do not presume the Waveshare has an onboard speaker**: use known 3.5-mm jack/headphones or Mac speaker until tested.
- Provide mute, privacy toggle, no always-on recording as default, optional wake-word only with consent and credible resource measurements.
- Keep errors explicit: 'I heard nothing', 'Mac is asleep', 'Microphone unavailable' rather than fabricated responses.

## 4. Power: answer the actual question with tests

- Current observation: **screen goes black instantly on unplugging USB-C**.
- Determine which product variant was purchased, whether the optional correctly specified **3.7 V battery** is present, connected, charged and in good condition, and whether firmware enables battery operation.
- Distinguish: (A) no data cable to Mac = **possible using Wi-Fi**; (B) no USB cable at all = **requires battery or other external source**; (C) no power source of any kind = **impossible**.
- If battery is missing, give safe part/model compatibility and installation guidance **after inspecting official board connector, polarity and enclosure**. Do not improvise cell wiring or suggest bypassing charge/protection circuitry.
- Meanwhile use a **USB-C power bank** for portable powered testing; it doesn't need to stay connected to the Mac for data once Wi-Fi is stable.
- Document measured uptime/battery estimate and available power options; don't guess.

## 5. Security, consent and privacy (non-negotiable)

- Treat a spoken or touch command as a *request* for an action, not blanket authorization to access the entire MacBook.
- Read-only operations can be pre-authorized per folder/domain; external communication, purchases, changes to accounts, posting, spending, deleting/moving files, code deployment, running shell commands beyond the allowlist, software installation and security-setting changes must have explicit contextual approval.
- Use macOS permission prompts for Accessibility/Screen Recording/Files/Automation as appropriate; never bypass TCC/System Integrity Protection, disable macOS security controls or harvest credentials.
- Never store passwords, API keys, access tokens, employer documents or full transcripts in source code. Keep `.env`, private profile and pairing secrets out of Git; require `.gitignore` and a sample config.
- Process local by default where reasonable; show when data would go to external AI/search services. Redact logs, set a modest retention policy, provide data export/delete.
- Require visible pairing, token rotation/revocation, rate limits and authorization/audit logs. Encrypt channels where feasible.
- Device loss/revocation workflow: one-click revoke Mac pairing, disable new commands, and clear device access.
- Do not make an unauthenticated shell listener; do not open arbitrary incoming public network connections.

## 6. Recommended delivery phases

### Phase 0 — Audit, baseline and backup

Inspect actual Mac hardware/OS, Claude Code/install tools, USB ports/chip identity, current firmware/demo sources, audio, battery and project folder. Save current flash/firmware where technically possible and establish USB recovery. Write brief `AUDIT.md` with verified / uncertain / blocker columns.

### Phase 1 — UI running on the real Waveshare

A beautiful, full-screen, responsive Sabrina character with at least Idle, Listening, Working, Result, Offline and Settings. Knob and touchscreen really work. Include local theme switch and animation. Capture a photo or serial proof. **Do not stop at Figma, HTML, CSS mocks or a Mac simulator.**

### Phase 2 — Wi-Fi + Mac companion

Pair real device, authenticated bidirectional heartbeat, handle outages and reconnection. Show live status on screen and localhost dashboard. Confirm Wi-Fi works even though USB still provides power.

### Phase 3 — Voice + AI shopping research

Recorded microphone input routed to Mac -> text -> authorized browser/search -> grounded Nike Canada result. Add TTS via the verified supported output.

### Phase 4 — Claude sessions and Mac actions

Start/monitor/interrupt companion-managed Claude Code session, prompt it from device, show live status on screen and visible Mac terminal, operate approved Mac tasks. Test safeguards.

### Phase 5 — Real code-change demo + OTA if safe

Automated or guided build/flash that visibly changes the actual Waveshare UI after Claude edits code; OTA only after dual-slot/rollback strategy, recovery and test. Provide demonstration recording/checklist.

### Phase 6 — Polish and optional autonomy

Battery investigation, optional local wake word, optional user-approved auto-start, better animations, memory management, icons, durable events, accessibility.

## 7. Acceptance criteria

- [ ] Device model and chip/USB orientation positively identified.
- [ ] Existing firmware backed up, or inability/risks explained before flashing; recovery tested/documented.
- [ ] Sabrina original interface physically displays and responds to rotary/touch.
- [ ] Real **2.4 GHz Wi-Fi** connection and paired Mac companion; verified disconnect/reconnect.
- [ ] No need for USB **data** connection after Wi-Fi pairing; clarify continued need for **power**.
- [ ] Mic push-to-talk or documented hardware limitation, spoken replies via confirmed output or Mac fallback.
- [ ] Nike Canada under CAD $100 query returns verified real result and source; no fake data.
- [ ] Companion shows real Claude-managed session state and selective graceful interruption.
- [ ] Spoken instruction can trigger actual approved Mac actions; high-impact requests require confirmation.
- [ ] Actual Claude-edited firmware/UI changes visibly applied with user approval and a recovery plan.
- [ ] Privacy, revocation, audit log, secure pairing and no secrets in repo.
- [ ] Setup, troubleshooting, update/recovery, limitations and demo evidence delivered.

## 8. Explicit non-goals / distinctions

- Not a full independent Claude model on the ESP32; Mac/cloud does the heavy computing.
- Not permissionless remote control of macOS or every third-party account; access requires specific integration and approval.
- Not 24/7 audio recording without informed opt-in.
- Not a clone of Meta Muse Charm's proprietary art, firmware or exact UI.
- Not a 'simulation only' prototype. The goal is working physical hardware, implemented in stages.
