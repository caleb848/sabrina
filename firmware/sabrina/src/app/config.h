// Runtime settings: changed instantly (Mac message, USB or the Settings screen), no reflash.
// Stored as JSON in NVS ("sabrina"/"config"). Every patch is validated; unknown keys are rejected.
#pragma once
#include <Arduino.h>

struct Config {
    String theme = "teal";          // teal | violet | coral | mono   (palettes: src/ui/theme.cpp)
    uint8_t brightness = 80;        // 5-100 %
    uint8_t volume = 60;            // 0-100 % (spoken replies; Mac speakers for now)
    bool haptics = true;
    bool reduce_motion = false;
    bool mic = true;                // false = microphone off entirely (privacy)
    bool handsfree = true;          // stream the mic to the paired Mac for "Hey Sabrina" (only while linked)
    String name = "Caleb";          // how Sabrina greets you
    bool clock_24h = false;
    String timezone = "EST5EDT,M3.2.0,M11.1.0";  // America/Toronto
};

void config_init();
Config config_snapshot();
String config_json();
// Applies a partial JSON object, e.g. {"theme":"violet"}. Returns false (and leaves the
// config untouched) if anything is invalid. `source` is reported to the UI and the Mac.
bool config_patch_json(const String &json, String &err, const char *source);
void config_reset(const char *source);
// Saves pending changes to flash (debounced). Call from loop().
void config_loop();
