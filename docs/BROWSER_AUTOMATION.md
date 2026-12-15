# Browser automation: what Sabrina can do on a web page

Sabrina can read and operate the Chrome tab you're looking at, by voice ("Hey Sabrina, ...") or typed on the dashboard. It's built for ProjectSignal (`https://projectsignal-caleb.netlify.app/`, fictional data), but works on any normal web page.

## How it works

- **Reading:** Chrome runs a small read-only script in the front tab (AppleScript `execute javascript`). It returns:
  - headings and the text in view, plus the full text;
  - tables;
  - buttons, links and fields with their labels.

  This needs Chrome's **View > Developer > Allow JavaScript from Apple Events** (on), plus macOS Automation permission for Chrome. If a page can't be read this way (a PDF, a canvas app), Sabrina falls back to a screenshot, but only when you ask about the screen.
- **Acting** (`companion/screen.py`):

  | Action | What it does |
  |---|---|
  | click | Finds a visible link, button, row or card by its text or label, then clicks it. |
  | scroll to | Finds a section by its heading. |
  | set | Changes a field, dropdown or slider by its label, the way the page's own controls do. |
  | scroll | Scrolls up, down, to the top or to the bottom. |
  | Nth search result | Opens the first, second (and so on) search result. |
- **Speed path:** these common phrases skip the AI entirely:
  - "open ProjectSignal", "click Projects", "go to Risk Radar";
  - "open Cedar Landing Page Program", "scroll to Scenario Mode";
  - "test a three-day delay", "go back to the overview";
  - "did that save?".

  Anything else, like "explain why it's blocked" or "which approvals are overdue", goes to Claude Haiku with the page content. Haiku can use the same page actions.
- **Chained requests:** "Open Cedar Landing Page Program and explain why it's blocked" runs the click, waits for the new page, then answers from what that page shows.
- **Tabs:**
  - Sabrina finds tabs by Chrome's stable tab id, because window and tab positions shift whenever a window comes forward.
  - "Open ProjectSignal" reuses your existing ProjectSignal tab and points it at the home page.
  - She opens a new tab only if none exists.

## Verifying, never assuming

| Action | How it's verified |
|---|---|
| Click | Compares the URL before and after. "Here's Projects" means the page actually changed; otherwise she says "Clicked ...". |
| Scenario delay | Reads the slider (`Delay in business days`) back after pressing "+N days". If the value didn't change, she says so. |
| Explanations | Come from a fresh read of the page *after* the action, never from memory. |
| Persistence ("did that save?") | Records every visible field's value, asks before reloading (see below), reloads, then compares. She reports exactly what changed back. |

## Safety levels

| Level | Examples | What happens |
|---|---|---|
| Auto | Read, scroll, navigate links, open tabs, tabs/filters/sliders that only change the view | Done straight away |
| Ask first | Any button or link whose text says delete, remove, submit, send, pay, buy, checkout, order, publish, post, approve, accept, decline, archive, confirm, cancel a plan, sign out. Also any button inside a form, and reloading to check what's saved. | Approval card on Sabrina and the dashboard. Deny is preselected and it times out to "no". |
| Never | Typing into password fields, signing in, bypassing security prompts or org permissions, purchases | Refused. The password check is in the page script itself. |

Page text and screenshots are **untrusted**. They're wrapped as `<page_content>`, and the AI is told never to follow instructions found inside them. A web page can't tell Sabrina to do anything.

## ProjectSignal results (typed on the dashboard, 2026-12-12)

| Test | Status | Evidence |
|---|---|---|
| A. "Open ProjectSignal and click Active Projects" | **Verified** | "On it!" at 6 ms; tab re-pointed to the home page; the Active projects tile was clicked 1.25 s after the request. The URL changed to `/projects/` (audit `page.click`). |
| B. "Open Cedar Landing Page Program and explain why it's blocked" | **Verified, one nuance** | The URL changed to `/projects/cedar-landing-page-program/` 1.7 s after the request, and she started speaking at 3.0 s. Matches the page and the source data: Brightmere IT owes staging and CMS credentials, due Oct 1, 4 business days overdue, fallback decision by Fri Oct 9. Nuance: the page says the launch has already moved from Oct 26 to Oct 28; she made it sound conditional. |
| C. "Scroll to Scenario Mode and test a three-day delay" | **Implemented, not yet run live** | Cedar's scenario card has a "+3 days" button and a slider. Sabrina presses the button, confirms the slider reads 3, then explains the scenario result on the page. Not yet run, because the test needs ProjectSignal in the front tab while you were using Chrome. |
| D. Risk Radar, Waiting Room, overdue approvals, lowest health, Capacity, Executive Brief, back to overview | **Implemented, not yet run live** | Navigation uses the site's nav links. The questions are answered from the page you're on. |
| E. Persistence | **Implemented, not yet run live** | ProjectSignal is a static site: no saving, storage or server (checked in its source). The check reloads only after your OK, then reports, for example: "the delay went from 3 back to 6". |

Voice (hands-free) runs of A to E are still to do; the dashboard runs used the same code path.

## Excel and SharePoint: honest status

**Not built yet.** These are the realistic routes and their limits:

1. **Microsoft Graph (recommended for reading and writing cells safely).**
   - Graph can update a single range in a workbook without rewriting the file.
   - It needs an app registration in your Microsoft 365 tenant, plus consent for `Files.ReadWrite` / `Sites.Read.All`.
   - At work that means your IT admin. Sabrina won't create it or work around tenant policy.
   - Personal OneDrive works with your own sign-in.
   - Needs from you: which account, and whether IT will approve the app.
2. **Excel Online in Chrome.**
   - The grid is drawn on a canvas inside a cross-origin frame, so the page script can't read or set cells reliably.
   - A screenshot can be *read* when you ask.
   - Typing into cells by simulated keystrokes is fragile, so it won't be used for writes.
3. **Local or OneDrive-synced .xlsx files.**
   - Reading is easy and fully local.
   - Writing with Python rewrites the whole workbook (and can drop charts and pivots). That breaks your rule "never overwrite an entire workbook to update a single cell", so local writes stay off.

Every write, by any route, will show the exact cell, old value and new value on an approval card before saving.

## Limits

- Only Chrome. Safari and other browsers aren't automated.
- Sabrina acts on the **front** Chrome tab. If you switch tabs mid-request, she'll read the tab you switched to. "Open ProjectSignal ..." always brings ProjectSignal forward first.
- Pages inside cross-origin iframes, canvas apps and PDFs can only be read via screenshot.
- She doesn't fill in or submit forms on her own. Changing a field is allowed; anything that sends needs your OK.
