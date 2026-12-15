// Authenticated, encrypted link to the paired Mac companion (protocol: docs/PROTOCOL.md).
//   TCP server on LINK_PORT (LAN only; the Mac connects to sabrina.local).
//   Handshake: both sides prove they hold the 32-byte pairing key (HMAC-SHA256 over two fresh nonces).
//   Then every frame is AES-256-GCM with per-direction session keys and implicit counters
//   (so replayed, reordered or altered frames are rejected and the session is dropped).
#pragma once
#include <Arduino.h>

void link_init();
bool link_active();
// Drops the current session (used after unpairing).
void link_drop();
// Why the last Mac session ended (for status / diagnostics).
const char *link_last_close();
// True while the mic streams to the Mac for hands-free ("Hey Sabrina") listening.
bool link_streaming();

// Push-to-talk. voice_begin() starts the mic and streams audio to the Mac; returns 0 if
// there is no Mac session or the mic is unavailable. voice_finish() stops the mic and sends
// voice.end (after the last audio frame) or voice.cancel.
// target: "" = a normal request, "session:<id>" = dictate a prompt into that Claude Code session.
uint32_t voice_begin(const char *target = "");
void voice_finish(bool cancel);
