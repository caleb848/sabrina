#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "lvgl.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    uint32_t flushes;        // DMA transfers the panel finished
    uint32_t refreshes;      // LVGL refresh cycles that drew something
    uint32_t last_render_ms; // duration of the most recent refresh
    uint32_t max_render_ms;
} display_stats_t;

// Panel (Waveshare QSPI init table) + LVGL port + LVGL task. Backlight starts off.
bool display_init(void);
// Every LVGL call from outside the LVGL task must hold this lock.
bool display_lock(int timeout_ms);
void display_unlock(void);
void display_set_brightness(uint8_t percent);  // 0-100
uint8_t display_get_brightness(void);
void display_get_stats(display_stats_t *out);

#ifdef __cplusplus
}
#endif
