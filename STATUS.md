# Sabrina: status (2026-12-12, 00:45)

Legend: **Verified** = tested on the real device or Mac with evidence. **Implemented, untested** = code is in place but not yet exercised. **Blocked** = needs something physical or a decision from Caleb. **Future** = not built yet.

## Acceptance tests (from SABRINA_PRODUCT_SPEC.md section 7)

| # | Test | Result | Evidence |
|---|---|---|---|
| 1 | Device model, chip and USB orientation identified | **Verified** | AUDIT.md (esptool chip-id, schematic, USB tree) |
| 2 | Firmware backed up, recovery documented | **Verified** | 3 full images checked by on-chip MD5 (`backups/SHA256SUMS.txt`). Restore path in docs/RECOVERY.md; the restore command has been exercised for flashing, but no full restore has been run |
| 3 | Original Sabrina UI shows on the device and responds to knob and touch | **Verified** | Caleb saw it ("looks right"). Knob pages, Settings tap+turn (theme changed to mono on the device), hold-to-talk and approval tap all used by Caleb. LVGL screenshots of every state in `screenshots/states/` |
| 4 | Real 2.4 GHz Wi-Fi + paired Mac, disconnect/reconnect | **Verified** | Joined the home Wi-Fi (-68 to -81 dBm). Encrypted link re-established automatically after 3 firmware flashes and 3 companion restarts. The device reports why each session ended |
| 5 | No USB data needed after pairing (power still needed) | **Verified for data** | Every voice request, approval and stop went over Wi-Fi. Power: see #12 |
| 6 | Push-to-talk mic; spoken replies on a confirmed output | **Verified** | 5+ voice requests transcribed correctly (audit log), e.g. "Hey, what is Claude working on right now?". Replies play on the Mac speakers in Sabrina's own voice (Qwen3-TTS, the take Caleb picked) |
| 7 | Nike Canada under CAD $100 with real sources | **Verified** | 3 items with prices and URLs from nike.com/ca and footlocker.ca, checked 2026-12-11 23:52, about 57 s. The SDK estimated $4.69 of usage for that one run; it's now capped at 4 page reads and 8 turns. Not re-measured since |
| 8 | Real Claude-managed session state + selective graceful stop | **Verified** | Status by voice on the device. Stop from the device at 00:44:42: SDK interrupt, `stopped` confirmed, history kept, other sessions untouched. Resume after stop verified (it recalled the file it had been reading) |
| 9 | Voice/touch triggers approved Mac actions; high-impact actions need confirmation | **Verified (approval path)** | A Claude Bash request showed on the device, Caleb allowed it with the knob (`approved: true, via: device`). Deny is the default. Voice "delete..." is refused (code path). "Open Downloads" is off until enabled on the dashboard |
| 10 | Claude edits firmware, change visibly applied with approval + recovery | **Implemented, untested** | Plumbing is in place: managed session prompt, `./sabrina build`, flash approval card on the device, deploy, reconnect, "Updated" screen. The end-to-end demo hasn't been run yet |
| 11 | Privacy, revocation, audit log, secure pairing, no secrets in repo | **Verified** | Pairing code on screen; key in the Keychain and on the device only; `./sabrina unpair`; audit log with redaction; dashboard token + host/origin guards (401/403 tested); emergency stop; `git status` shows no private files |
| 12 | Unplugged operation | **Blocked** | The battery circuit is on the base board and isn't in the published schematic. Dark-on-unplug suggests no battery is fitted. Needs a look inside the case (docs/POWER.md). A USB wall adapter or power bank works now |

## Fixed tonight (connection reliability)

- **Root cause of "connection reset by peer":** two companions were running (one started by Claude in the background, one by Caleb). The device allows one Mac session. The loser's abandoned connections were counted as failed logins and tripped the 60 s anti-brute-force lockout.
- **Mac fixes:** only one companion can run (lock file). Ctrl+C exits in 1 s (it used to hang 60 s on open dashboard tabs). A companion only removes its own info file. The dashboard shows the real link state, a plain-English reason and the age of the data, instead of "Wi-Fi not set up". Speech models warm up one at a time, and the dashboard shows event-loop lag (peak ~95 ms while loading; the link tolerates 8 s).
- **Firmware fixes (flashed with Caleb's approval):** a second Mac gets a clean "busy" reply. Only real wrong-key attempts count towards the lockout. Each session records why it ended. Verified: 3 extra connection attempts were refused with "busy", 0 failures counted, and the main link was untouched.
- **Routing:** "stop Sabrina UI review" now finds the session by name. "What do you know about me?" answers locally from the approved summary. After an approval, the device no longer sits on a spinner.

## Known gaps / next steps

1. **Run the firmware demo:** "Ask Claude Code to make your accent ring violet and put it on the device" (needs the USB data cable for flashing).
2. OTA over Wi-Fi with rollback (the partition table and `CONFIG_APP_ROLLBACK_ENABLE` are ready; not implemented).
3. Voice latency: about 5 s to Sabrina's first spoken word (sentence-by-sentence). Streaming playback could cut this.
4. Audio on the device itself (PCM5100A to the 3.5 mm jack) once headphones or a powered speaker are plugged in.
5. On-device Wi-Fi setup (soft-AP) as an alternative to USB setup.
6. Battery: inspect, then decide (docs/POWER.md).
7. Auto-start the companion at login (LaunchAgent), only if Caleb wants it.
8. Nothing is committed to git yet. A first local commit needs Caleb's OK. Never push.
