#include "theme.h"
#include <string.h>

#define HEX(c) lv_color_hex(0x##c)

// Base palette: near-black, charcoal surface, soft off-white type.
const Palette PAL = {
    .bg = HEX(090D13),
    .surface = HEX(121923),
    .line = HEX(1E2733),
    .text = HEX(F5F7FA),
    .muted = HEX(8792A2),
    .dim = HEX(3A4452),
    .ok = HEX(5EE0A8),
    .warn = HEX(FFC56B),
    .danger = HEX(FF6B7A),
};

// Accent palettes. "teal" is the default look: luminous teal with a lilac ribbon.
static const Theme THEMES[] = {
    {"teal", "Teal", HEX(39D7CF), HEX(A69BFF)},
    {"violet", "Violet", HEX(A78BFA), HEX(F0ABFC)},
    {"amber", "Amber", HEX(FFB547), HEX(FF8A5B)},
    {"coral", "Coral", HEX(FF8A70), HEX(FFC9A8)},
    {"mono", "Mono", HEX(E6EAF0), HEX(8A94A6)},
};
static const int N = sizeof(THEMES) / sizeof(THEMES[0]);

bool theme_exists(const char *name) { return theme_index(name) >= 0; }

const char *theme_names() { return "teal, violet, amber, coral, mono"; }

int theme_index(const char *name)
{
    for (int i = 0; i < N; i++)
        if (name && strcmp(THEMES[i].name, name) == 0) return i;
    return -1;
}

const Theme &theme_get(const char *name)
{
    int i = theme_index(name);
    return THEMES[i < 0 ? 0 : i];
}

int theme_count() { return N; }

const Theme &theme_at(int i) { return THEMES[(i % N + N) % N]; }
