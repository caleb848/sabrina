// Sabrina's interface. Everything here runs in the LVGL task.
//
// Pages (turn the knob): Home (Sabrina) -> Claude sessions -> Settings.
// Home shows one thing at a time: idle, listening, thinking, working, done, error, updating.
// On top of that, modal cards: a result, an approval request, a pairing code.
//
// Touch: press and hold anywhere on Home = push-to-talk (release sends, drag away cancels).
//        Tap = select / confirm / dismiss. Long-press on a list page = back to Home.
// Knob:  pages, list selection, values while editing, approve/deny choice.
#pragma once

// Builds the UI. Call once from setup() while holding display_lock().
void ui_init();
// Safe from any task: the current screen ("idle", "listening", "result", "settings"...).
const char *ui_screen_id();
