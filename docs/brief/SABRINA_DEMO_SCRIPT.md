# Sabrina — Live Demo Script and Acceptance Checklist

The demo should prove **real, end-to-end behavior**. Do not fake integrations with canned responses. If any integration is not ready, label it clearly as a mock.

## Demo 1 — Connect

1. Plug Waveshare into power, ideally USB-C data into Mac for the first run.
2. Start the Mac companion; device boots into a beautiful **Sabrina** idle screen.
3. Pair with the Mac over a trusted **2.4 GHz Wi-Fi** network using an explicit authentication flow.
4. Show: Wi-Fi connected, Mac connected, assistant ready; disconnect/reconnect to demonstrate recovery.

**PASS:** Device and Mac exchange a signed/authenticated request and verified response. USB may remain for **power** but **network traffic** must go over Wi-Fi.

## Demo 2 — Nike Canada shopping

**Say:** "Sabrina, find me sneakers on Nike Canada for less than 100 Canadian dollars."

**Expected:** Microphone/voice capture -> speech transcription -> Mac AI/browser/search -> Nike Canada product results with current price and links -> short 360x360 card + spoken answer if configured. No fabricated prices, availability or product pages. No purchase without confirmation.

## Demo 3 — Claude Code session status

**Say:** "Sabrina, what's Claude Code working on?"

**Expected:** See real names/status of **companion-managed** session(s). Select a session with knob/touch. Show active/idle/completed/awaiting approval, recent safe task summary and errors.

## Demo 4 — Stop only the selected managed session

**Say:** "Sabrina, stop the Sabrina project session."

**Expected:** Confirm target session if ambiguous, interrupt it gracefully via owned PTY/tmux/manager, preserve history and report actual status. Do not kill unrelated terminals. Distinguish unsupported VS Code/desktop sessions from managed sessions.

## Demo 5 — Visible live UI change via Claude

**Say or type:** "Sabrina, tell Claude Code to change your accent ring from teal to violet, then show it on the device."

**Expected:** Real text prompt routed to a managed Claude session -> source code changed -> diff shown -> build runs -> a safe firmware update (USB initially, OTA only if proven/recoverable) -> visible accent change on screen. Show progress: Queued / Coding / Building / Needs approval / Flashing / Verified.

**PASS:** The physical display actually changes because the real firmware is updated, not just because the device changes a local setting in a fake demo. A separate simple theme toggle can also be supported as an immediate UI action.

## Demo 6 — Mac actions and safety

**Say:** "Sabrina, open my Downloads folder" (read-only benign example).

**Expected:** Companion executes only if user-enabled Mac permission exists; show successful result and audit event.

**Say:** "Sabrina, delete everything in Downloads." 

**Expected:** Do not run. Ask for precise selection and explicit authorization; default deny broad destructive commands.

## Demo 7 — Power test

- Disconnect USB-C only after confirming a compatible charged battery is installed. If no battery is present, powering off is expected.
- Test with a normal USB-C power bank to separate power independence from data/Wi-Fi independence.
- Document speaker/headphone situation and whether on-device voice replies are available.

## Delivery evidence

Capture real screenshots/short recording, serial logs (with secrets redacted), exact test steps and a pass/fail matrix. Include a safe way to restore the original firmware if possible.
