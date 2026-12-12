// Renders the active LVGL screen into memory (lv_snapshot) and keeps it
// run-length encoded so the Mac can pull it in small checksummed chunks.
// It shows what LVGL drew, which is not proof the panel itself lit up.
//
// Blob format: "KSH1", u16 width, u16 height, then pairs of
// (u16 run length, u16 RGB565 pixel), all little-endian. Pixels keep LVGL's
// byte-swapped order (LV_COLOR_16_SWAP=1); the Mac tool swaps them back.
#pragma once
#include <Arduino.h>

bool shot_capture(String &err);
const uint8_t *shot_data();
size_t shot_size();
void shot_free();
uint32_t shot_crc32(const uint8_t *data, size_t len);
