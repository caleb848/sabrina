# LinkedIn demo: tested steps

Everything below uses real features. Nothing is simulated. **Dashboard > Demo mode** shows six buttons that send exactly these commands, which is handy for a second take. For the video, say them to Sabrina.

## Before filming (5 minutes)

1. Sabrina plugged in with the **data** USB cable (Demo 5 flashes over USB).
2. `cd ~/Projects/Sabrina && ./sabrina companion` (or check that one is running with `./sabrina status`). Wait for the dashboard to show **Linked, encrypted** and **Voice A ready**.
3. Turn the Mac's volume up. It was 6 to 13% during testing.
4. Chrome open in the background. VS Code doesn't need to be open.
5. Optional: set Sonnet effort to `high` on the dashboard for a faster Demo 2. At `max` it takes about 3 minutes.
6. Make sure no Claude Code session is still running from a previous take: dashboard command centre, Stop.

## The six demos

| # | Say | What happens (measured 2026-12-12) | Status |
|---|---|---|---|
| 1 | "Sabrina, open Chrome and search Arsenal." | "On it!", then Chrome comes forward with a new Google tab for Arsenal. Her screen shows "Google search / Arsenal". About 1.3 s after release with the STT fix (0.23 to 0.67 s typed). | **Tested by voice and typed; Caleb confirmed Chrome on screen** |
| 2 | "Sabrina, find men's Nike sneakers in Canada under $100." | "Looking that up.", then Sonnet 5.5 web research. A results page opens in Chrome (3 items with CAD prices and links), the device shows a result card, and she speaks a short summary. Run 1: Dunk Low $99.99 and V5 RNR $90 (footlocker.ca), Revolution 8 $95 (nike.com/ca). About 3 min at max effort, about $0.42. | **Tested twice** (prices change: always real) |
| 3 | "Sabrina, open VS Code and start a new Claude Code session." | VS Code opens on ~/Projects/Sabrina, a managed Claude Code session starts (about 4 s), and its live transcript opens in a VS Code tab. | **Tested** (typed) |
| 4 | "Sabrina, what is Claude working on?" | Her screen switches to the Claude Code page and she says each managed session's state and latest step. | **Tested by voice** |
| 5 | "Sabrina, ask Claude Code to change your accent ring from teal to violet." | Claude Code edits `theme.cpp` (teal accent #39D7CF to #A78BFA), builds, then asks **"Flash new firmware to Sabrina?"** on the device. Turn to Flash and tap. About 90 s later she's back running the new build in violet. | **Tested 02:00 to 02:03**: build stamp changed to 02:01:25 and the screenshot shows violet |
| 6 | "Sabrina, stop the session working on your interface." | A confirm card ("Stop ...?") appears. Approve, and that one managed session is interrupted with its history kept. She confirms. | Stop-by-voice and stop-from-device tested earlier; **rehearse this exact phrase before filming** |

## Notes for a clean take

- Hold the screen until **Listening** shows, speak, then let go.
- Claude may ask to run commands that aren't pre-approved (for example a build with `| tail`). Allow them on the device. Only the **flash** card needs "Flash".
- To reset after Demo 5, choose one:
  - Say "change your accent to teal". That's only the *setting*, which is already teal.
  - Revert the code: `git checkout firmware/sabrina/src/ui/theme.cpp && ./sabrina deploy` (asks you first).
- If a take goes wrong, **Emergency stop** on the dashboard halts everything. Resume after.
