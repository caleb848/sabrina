# Security, privacy and permissions

## Where secrets live

| Secret | Where | Never |
|---|---|---|
| Wi-Fi password | The device's NVS only (typed by Caleb into `./sabrina setup`, sent over USB) | In the project, in logs, on screen |
| Link key (32 bytes) | The device's NVS + the macOS Keychain (`sabrina-link`) | On disk in the project, in logs, over the network |
| Dashboard token | `~/.config/sabrina/companion.json` (mode 600), new every companion start | In the project |
| Caleb's profile | `private/` (git-ignored); only the approved 3-line summary (`private/profile_summary.txt`) is ever sent out, and only when "Personal context" is on | In git, in session prompts |

The device's flash isn't encrypted: ESP32 flash encryption burns eFuses permanently, so we didn't turn it on. Someone holding the device could read its key. That's what `./sabrina unpair` and re-pairing are for.

## Network exposure

- The device listens on TCP 4520 on the LAN only and requires the paired key. It locks out for 60 s after 5 failed handshakes.
- The Mac makes the outgoing connection, so no Mac port is open to the network. The dashboard listens on **127.0.0.1** only. Requests need the per-run token, and the dashboard checks the Host header (DNS-rebinding guard) and the Origin on every change (CSRF guard).
- No port forwarding, tunnels or cloud relays.

## What leaves this Mac

- **Voice**: never. Whisper runs locally, and the audio is deleted right after transcription.
- **Sabrina's voice**: generated locally (Qwen3-TTS). Nothing is sent out.
- **Web answers** (when "Web answers" is on): the question, plus the 3-line profile summary if "Personal context" is on, goes to Anthropic's Claude with web search and fetch.
- **Claude Code sessions**: work like Claude Code normally does (Anthropic API), in the authorised project folder only.

## Permissions (dashboard > Permissions; deny by default)

- **Opening folders**: off until you switch on Downloads, Documents or Desktop. Opening a folder only opens Finder; nothing is read, moved or deleted.
- **Deleting, moving, emailing, posting, buying**: not implemented on purpose. Voice requests to delete are refused with an explanation.
- **Claude Code sessions**: only in `~/Projects/Sabrina` (the `claude_projects` list).
  - Each session loads that project's `.claude/settings.json`. Read/search, edits inside the project, `./sabrina build`, `./sabrina status/shot` and `git diff/status` run without asking. `sudo`, `rm -rf`, `git push` and reading `private/` are denied.
  - Everything else, including every flash (`./sabrina deploy/flash/restore`), raises an approval on the device and the dashboard. **Deny is preselected** and requests time out to deny.
- macOS privacy prompts (Automation, Accessibility, Screen Recording) are never bypassed. Nothing here needs them yet.

## Stop buttons

- **Emergency stop** (dashboard, red): interrupts every managed Claude session, denies pending approvals, stops speech, cancels the current request and disconnects the device until you press Resume.
- **On the device**: tap twice during "Thinking"/"Working" to cancel the request. The Claude Code page stops one session, after a confirmation.
- **Revocation**: `./sabrina unpair` (USB) wipes the key on both sides, and any open session drops immediately.

## Audit log

`logs/audit.jsonl` (git-ignored) records requests, transcripts, approvals and answers, permission changes, session starts, prompts and stops, opened folders and URLs, flashes and emergency stops. Values whose keys look secret are redacted. Entries older than 30 days are pruned. The dashboard shows the latest entries.
