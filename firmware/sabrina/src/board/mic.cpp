#include "mic.h"
#include <atomic>
#include <math.h>
#include "board.h"
#include "driver/i2s_pdm.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/ringbuf.h"
#include "freertos/task.h"

static const char *TAG = "mic";
static const size_t FRAME_BYTES = 640;      // 20 ms at 16 kHz mono 16-bit
static const size_t RING_BYTES = 32 * 1024; // 1 s of audio

static i2s_chan_handle_t s_rx;
static RingbufHandle_t s_ring;
static TaskHandle_t s_task;
static std::atomic<bool> s_capturing{false};
static std::atomic<int> s_level{0};
static std::atomic<int> s_peak{0};

static void mic_task(void *)
{
    int16_t *buf = (int16_t *)heap_caps_malloc(FRAME_BYTES, MALLOC_CAP_INTERNAL);
    float prev_x = 0, prev_y = 0, smooth = 0;
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        if (i2s_channel_enable(s_rx) != ESP_OK) {
            s_capturing = false;
            continue;
        }
        int warmup = 5;  // the PDM mic needs a few ms to settle after its clock starts
        while (s_capturing) {
            size_t n = 0;
            if (i2s_channel_read(s_rx, buf, FRAME_BYTES, &n, 100) != ESP_OK || n == 0) continue;
            size_t count = n / 2;
            int peak = 0;
            for (size_t i = 0; i < count; i++) {
                // DC blocker: the PDM filter output sits on an offset.
                float x = buf[i];
                float y = x - prev_x + 0.995f * prev_y;
                prev_x = x;
                prev_y = y;
                int v = (int)lrintf(y);
                if (v > 32767) v = 32767;
                if (v < -32768) v = -32768;
                buf[i] = (int16_t)v;
                int a = abs(v);
                if (a > peak) peak = a;
            }
            if (warmup > 0) {
                warmup--;
                continue;
            }
            if (peak > s_peak) s_peak = peak;
            // Speech peaks land around 1000-12000 on this mic; map that onto 0-100 (log-ish).
            float lvl = peak < 200 ? 0 : fminf(100.f, 28.f * log10f(peak / 200.f));
            smooth = lvl > smooth ? lvl : smooth * 0.8f + lvl * 0.2f;
            s_level = (int)smooth;
            xRingbufferSend(s_ring, buf, n, 0);  // drop on overflow rather than block the mic
        }
        i2s_channel_disable(s_rx);
        s_level = 0;
    }
}

bool mic_init(void)
{
    i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    if (i2s_new_channel(&chan_cfg, NULL, &s_rx) != ESP_OK) {
        ESP_LOGE(TAG, "no I2S channel");
        return false;
    }
    i2s_pdm_rx_config_t pdm_cfg = {
        .clk_cfg = I2S_PDM_RX_CLK_DEFAULT_CONFIG(MIC_SAMPLE_RATE),
        .slot_cfg = I2S_PDM_RX_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO),
        .gpio_cfg = {
            .clk = (gpio_num_t)MIC_PDM_CLK_PIN,
            .din = (gpio_num_t)MIC_PDM_DATA_PIN,
            .invert_flags = {.clk_inv = false},
        },
    };
    // 16 kHz x 128 = 2.048 MHz PDM clock: inside the MSM261's normal-mode range (the default 8x
    // down-sampling would clock it at 1.024 MHz, the bottom edge).
    pdm_cfg.clk_cfg.dn_sample_mode = I2S_PDM_DSR_16S;
    if (i2s_channel_init_pdm_rx_mode(s_rx, &pdm_cfg) != ESP_OK) {
        ESP_LOGE(TAG, "PDM init failed");
        i2s_del_channel(s_rx);
        s_rx = NULL;
        return false;
    }
    s_ring = xRingbufferCreate(RING_BYTES, RINGBUF_TYPE_BYTEBUF);
    xTaskCreatePinnedToCore(mic_task, "mic", 4096, NULL, 6, &s_task, 0);
    ESP_LOGI(TAG, "PDM mic ready (%d Hz)", MIC_SAMPLE_RATE);
    return s_ring && s_task;
}

bool mic_present(void) { return s_rx && s_ring; }

bool mic_start(void)
{
    if (!mic_present() || s_capturing) return false;
    size_t n;  // discard leftovers from the previous capture
    void *p;
    while ((p = xRingbufferReceiveUpTo(s_ring, &n, 0, RING_BYTES))) vRingbufferReturnItem(s_ring, p);
    s_peak = 0;
    s_capturing = true;
    xTaskNotifyGive(s_task);
    return true;
}

void mic_stop(void) { s_capturing = false; }

bool mic_capturing(void) { return s_capturing; }

size_t mic_read(uint8_t *dst, size_t max, int timeout_ms)
{
    if (!s_ring) return 0;
    size_t n = 0;
    void *p = xRingbufferReceiveUpTo(s_ring, &n, pdMS_TO_TICKS(timeout_ms), max);
    if (!p) return 0;
    memcpy(dst, p, n);
    vRingbufferReturnItem(s_ring, p);
    return n;
}

int mic_level(void) { return s_level; }

int mic_take_peak(void) { return s_peak.exchange(0); }
