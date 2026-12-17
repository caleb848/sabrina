# Mac automation: what Sabrina can do and which macOS permissions it needs

Every Mac action is a fixed, tested tool in `companion/mac.py`. Sabrina never runs AI-written shell text. Each tool builds its own command, and AppleScript gets its values through `on run argv`, so a spoken query like "Arsenal; rm -rf ~" is just a search term. The dashboard's **Mac controls** section lists every tool and runs it with one click.

## Tools

| Tool | What | Risk | macOS permission |
|---|---|---|---|
| google_search | New Chrome tab with a Google search; Chrome comes to the front | auto | none (`open -a "Google Chrome" <url>`) |
| open_url, youtube, chrome_open | Open a page, YouTube (optionally searching) or Chrome | auto | none |
| chrome_new_tab, chrome_tabs, chrome_switch_tab, chrome_reload, chrome_close_tab, chrome_back | Tab control | auto | **Automation: control Google Chrome** |
| open_app | Launch or bring forward any installed app | auto | none |
| open_folder | Downloads / Documents / Desktop (when switched on in the dashboard) or a project folder | auto | none |
| search_files | Find files by name in ~/Projects and ~/Documents/Claude Code/Experiments | auto | none (Spotlight) |
| create_folder | New folder inside ~/Projects | **confirm** | none |
| clipboard_copy | Copy text | auto | none |
| screenshot | Screenshot to the Desktop | **confirm** | **Screen Recording** |
| volume | Set, up, down, mute | auto | none |
| media_play_pause | Music or Spotify | auto | **Automation: control Music / Spotify** |
| system_info | Battery, CPU, memory, front app | auto | none |
| vscode_open, vscode_open_file | Open VS Code, a project (Sabrina, Knob...) or a project file | auto | none (VS Code's `code` CLI inside the app) |
| vscode_terminal | New terminal in VS Code (sends Ctrl+Shift+\`) | auto | **Accessibility** |

These are **not tools at all**, on purpose: deleting files, sending email or messages, posting, purchases, signing in, and arbitrary shell commands. A spoken "delete ..." is refused with an explanation. "confirm" tools show an approval card on Sabrina and the dashboard first, with Deny preselected.

## Granting the permissions

macOS asks the first time a tool needs a permission. The app that asks is whatever started the companion:

- From VS Code's terminal (or by Claude Code in VS Code): **Visual Studio Code / Code**.
- From Terminal: **Terminal**.

| Permission | Where | Needed for |
|---|---|---|
| Automation | System Settings > Privacy & Security > Automation > (that app) > Google Chrome / Music / Spotify | Tab control, play/pause |
| Accessibility | System Settings > Privacy & Security > Accessibility | VS Code new terminal |
| Screen & System Audio Recording | System Settings > Privacy & Security > Screen & System Audio Recording | Screenshots |

If a permission is missing, Sabrina says so and her screen shows exactly where to turn it on. Nothing tries to get around macOS privacy controls. To revoke, turn the switch off in the same place.

## VS Code and Claude Code

- "Open my Sabrina project" opens the folder in VS Code.
- Add your own spoken project names in `private/project_aliases.json` (git-ignored), for example `{"my site": "~/Projects/my-site"}`.
- "Open VS Code and start a new Claude Code session":
  - Opens VS Code on the Sabrina project.
  - Starts a **Sabrina-managed** Claude Code session (Agent SDK).
  - Opens that session's live transcript (`logs/sessions/*.md`) in a VS Code tab, so you watch it work. Its edits appear in the project files as it makes them.
- The Claude Code VS Code extension (2.1.341) has no supported way for another program to open or drive a chat in its panel. Sessions you start there are shown **read-only** on the dashboard ("Your own Claude Code sessions") and are never controlled or modified.
