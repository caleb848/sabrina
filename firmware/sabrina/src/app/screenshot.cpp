#include "screenshot.h"
#include "esp_heap_caps.h"
#include "lvgl.h"
#include "../board/display.h"

static uint8_t *s_blob;
static size_t s_size;

static void put16(uint8_t *p, uint16_t v)
{
    p[0] = v & 0xFF;
    p[1] = v >> 8;
}

bool shot_capture(String &err)
{
    shot_free();
    if (!display_lock(2000)) {
        err = "display busy";
        return false;
    }
    lv_img_dsc_t *img = lv_snapshot_take(lv_scr_act(), LV_IMG_CF_TRUE_COLOR);
    display_unlock();
    if (!img) {
        err = "snapshot failed (out of memory?)";
        return false;
    }
    const uint16_t w = img->header.w, h = img->header.h;
    const uint16_t *px = (const uint16_t *)img->data;
    const size_t count = (size_t)w * h;

    // Worst case every pixel is its own run.
    uint8_t *blob = (uint8_t *)heap_caps_malloc(8 + count * 4, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!blob) {
        lv_snapshot_free(img);
        err = "no memory for the encoded screenshot";
        return false;
    }
    memcpy(blob, "KSH1", 4);
    put16(blob + 4, w);
    put16(blob + 6, h);
    size_t out = 8;
    for (size_t i = 0; i < count;) {
        uint16_t color = px[i];
        uint16_t run = 1;
        while (i + run < count && px[i + run] == color && run < 0xFFFF) run++;
        put16(blob + out, run);
        put16(blob + out + 2, color);
        out += 4;
        i += run;
    }
    lv_snapshot_free(img);
    s_blob = blob;
    s_size = out;
    return true;
}

const uint8_t *shot_data() { return s_blob; }
size_t shot_size() { return s_size; }

void shot_free()
{
    if (s_blob) heap_caps_free(s_blob);
    s_blob = nullptr;
    s_size = 0;
}

// Standard CRC-32 (same as Python's zlib.crc32).
uint32_t shot_crc32(const uint8_t *data, size_t len)
{
    uint32_t crc = 0xFFFFFFFF;
    for (size_t i = 0; i < len; i++) {
        crc ^= data[i];
        for (int b = 0; b < 8; b++) crc = (crc >> 1) ^ (0xEDB88320 & -(crc & 1));
    }
    return ~crc;
}
