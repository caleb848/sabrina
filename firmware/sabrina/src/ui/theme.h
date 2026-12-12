// Sabrina's colours. The active palette comes from the runtime setting "theme"
// (instant, no reflash). The palettes themselves are compiled in: changing a colour
// below is a firmware change and needs a build + flash.
#pragma once
#include "lvgl.h"

struct Theme {
    const char *name;
    const char *label;   // shown in Settings
    lv_color_t accent;   // Sabrina's glow, accent ring, highlights
    lv_color_t accent2;  // ribbon, rim light, secondary highlights
};

struct Palette {
    lv_color_t bg, surface, line, text, muted, dim, ok, warn, danger;
};

extern const Palette PAL;

bool theme_exists(const char *name);
const char *theme_names();          // "teal, violet, coral, mono"
const Theme &theme_get(const char *name);
int theme_count();
const Theme &theme_at(int i);
int theme_index(const char *name);
