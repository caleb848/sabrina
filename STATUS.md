# Sabrina: status (V5 in progress, 2026-12-12, 21:10)

Legend: **Verified** = tested on the real device or Mac, with evidence. **Implemented, untested** = code in place but not exercised. **Blocked** = needs something from Caleb. V1 results (pairing, encrypted link, backups, recovery) still hold; see git history and docs/.

All V3, V4 and V5 work and the profile work is **uncommitted** (last commit 5745f36, tag `v2-baseline`). Device firmware: build 2026-12-12 20:38:10 (hands-free mic stream).

## V5: browser automation (details: docs/BROWSER_AUTOMATION.md)

| Item | Status |
|---|---|
| A. "Open ProjectSignal and click Active Projects" | **Verified (typed)**: click done at 1.25 s, URL changed to /projects/ |
| B. Open Cedar and explain why it's blocked | **Verified (typed)**: every fact matches the page. One nuance: she made the Oct 28 slip sound conditional. |
| C. Scenario Mode, three-day delay | **Implemented, not run live**: needs ProjectSignal in the front tab |
| D. Section tour + overdue approvals + lowest health | **Implemented, not run live** |
| E. Persistence check (reload with your OK, compare fields) | **Implemented, not run live**. ProjectSignal saves nothing (static site). |
| Hands-free voice runs of A to E | To do |
| Excel / SharePoint | **Not built.** Graph needs an app registration your IT approves; local writes would rewrite whole workbooks, so they're off. Options in the doc. |

## Profile (private/SABRINA_USER_PROFILE.md)

| Item | Status |
|---|---|
| Full profile integrated | **Verified**. Parsed locally into 32 facts. Each request sends only up to 5 matching facts, never the file. "What do you know about me" sends the background sections only. |
| "Sabrina, what do you know about me?" | **Verified (typed)**: 5 sentences, every fact present in the profile; $0.0005 |
| Update / delete | "Forget that ..." hides matching facts (stored in private/profile_hidden.json; the original file is untouched). Dashboard endpoint `/api/profile` is in place; a dashboard list UI is still to do. |

## V3 / V4

| Item | Status |
|---|---|
| Screen awareness: "look at Project Signal, tell me what's happening" | **Verified**: every fact checked against the page, no touching |
| "Hey Sabrina" wake word | **Verified** by you: wake ack 0.11 s after you stop talking |
| Hands-free conversation, no touching | **Verified** by you (multi-turn; her own voice dropped 30 times as echo) |
| Call commands (stay on the call, stop talking, end our call, go to sleep, stop listening) | **Implemented, untested** live |
| Faster call turns (small.en STT, filler filter, early first clause) | **Implemented, not re-measured** |
| 10-interaction latency test (avg, median, p95) | To do (needs you speaking) |
| Test G: interruption, mute, approvals by voice | To do |
| V4 Claude Code monitoring + notifications | **Not started**. Plan: Claude Code hooks in `~/.claude/settings.json` that post to the companion. That edits your global settings, so it needs your OK first. |

## V2 success criteria

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Noticeably faster, Voice A kept | **Verified** | Direct commands: "On it!" in 7 to 38 ms, Chrome in 0.23 to 0.67 s (typed). STT 3.95 s to 0.9 s. Chat: AI first words 0.6 s, Voice A starts 0.64 to 1.9 s (was about 3 s+); a 3-sentence reply finished in 13.6 s before, 6.7 s after. Voice A unchanged (Caleb compared models and kept it). docs/VOICE_PERFORMANCE.md |
| 2 | Chrome opens and visibly searches Arsenal | **Verified** | Typed twice and by voice at 01:14:15 (transcript "Sabrina, open a new tab and search Arsenal."). Caleb confirmed the Chrome tab on screen. Device showed "Google search / Arsenal". Audit `mac.action google_search ok`. |
| 3 | VS Code + real Claude Code session | **Verified (typed)** | "open VS Code and start a new Claude Code session": VS Code opened, managed session idle in 4.1 s, transcript opened in VS Code. The extension's own panel has no external API, so sessions there are read-only (docs/MAC_AUTOMATION.md). |
| 4 | Accurate session usage and activity | **Verified** | Managed: model, tokens, context % (SDK), cost estimate, state, duration. External sessions read-only from transcripts. API spend from Sabrina's ledger. Plan limits and account-wide spend shown as **Unavailable** (docs/CLAUDE_USAGE.md). |
| 5 | Real touchscreen + knob controls | **Verified** | Caleb used: hold-to-talk, five pages, approvals (Allow / Flash via knob + tap), session stop on the device. |
| 6 | Interactive interface on the real Waveshare | **Verified** | New firmware: Home/Talk with a Speaking face, MacBook, Claude Code, Usage, Settings. Caleb: "All pages look good". |
| 7 | Controls Claude Code without touching unrelated sessions | **Verified** | Only managed sessions can be prompted or stopped. Interrupt confirmed by the SDK (earlier tests). External sessions are listed read-only. A voice request to cancel an external VS Code session wasn't acted on, by design. |
| 8 | Real AI-directed physical UI change | **Verified** | 02:00:35 prompt; Claude edited `theme.cpp` (teal accent to #A78BFA); build approved on the device 02:00:56; flash approved on the device 02:01:25. Device rebooted with build stamp **2026-12-12 02:01:25**, and the screenshot shows violet. The code change is uncommitted, so keep or revert it. |
| 9 | Stable, private, secure | **Verified** | One-companion lock; "busy" reply for a second Mac; API key and link key in the Keychain; dashboard 127.0.0.1 with token, host and origin checks; emergency stop; audit log; no secrets in git (checked before each commit). |

## Other V2 items

| Item | Status |
|---|---|
| Anthropic API key (Keychain), model check, monthly limit, ledger | **Verified**: all three models available; Haiku test call 418 ms. Limit $50 (change: `./sabrina api-limit 200` or the dashboard). |
| Sonnet at max effort (Caleb's request) | **Verified, but slow**: shopping research about 3 min. Cost cut from $2.04 to $0.42 with fetch caps and caching. `high` is a dashboard setting away. |
| Mac tools: tabs list/switch/reload/close, play/pause | **Tab listing verified**: by voice at 01:49, `chrome_tabs ok`, so Chrome Automation is already allowed. Switch, reload and close use the same permission and are untested. Play/pause needs Music/Spotify Automation and is untested. |
| VS Code new terminal | **Implemented, untested**. Needs Accessibility. |
| Screenshot, create folder | **Implemented, untested**. Approval card first; screenshot needs Screen Recording. |
| Memory (remember, forget, list, edit on the dashboard) | **Implemented**; dashboard add/remove wired. |
| Dictating a prompt into a session from the Claude Code page | **Implemented, untested** on the device. |
| Device Usage and MacBook pages fed live | **Verified** (Caleb checked the pages). |
| Demo 6 exact phrase | Stop-by-name and device stop verified earlier. **Rehearse the exact phrase.** |
| Unplugged use | Still **blocked** on checking for a battery (docs/POWER.md). |
| Device speaker / 3.5 mm audio | Future. Voice plays on the Mac. |

## Known gaps / next steps

1. **Your call:**
   - Keep the violet change (commit) or revert it (`git checkout firmware/sabrina/src/ui/theme.cpp && ./sabrina deploy`).
   - Set Sonnet effort to `high` for faster research.
2. Optional permission rules, for you to decide; I won't edit permissions myself. Adding `Bash(./sabrina build:*)` and `Bash(tail:*)` to `.claude/settings.json` would stop Claude's build step from asking.
3. **Firmware:** let `@ui {"t":"page","page":"mac"|"usage"}` select the new pages (for screenshots).
4. Run the companion at login (LaunchAgent), only if you want it.
5. A battery check, then unplugged runtime tests.
