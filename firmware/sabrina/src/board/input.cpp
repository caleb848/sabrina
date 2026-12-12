#include "input.h"
#include <atomic>
#include "board.h"
#include "cst816.h"
#include "bidi_switch_knob.h"
#include "driver/i2c.h"
#include "esp_log.h"
#include "lvgl.h"

static const char *TAG = "input";
static std::atomic<int> s_knob_delta{0};
static bool s_touch_present;

static void touch_read_cb(lv_indev_drv_t *drv, lv_indev_data_t *data)
{
    uint16_t x, y;
    if (getTouch(&x, &y)) {
        data->point.x = x > EXAMPLE_LCD_H_RES ? EXAMPLE_LCD_H_RES : x;
        data->point.y = y > EXAMPLE_LCD_V_RES ? EXAMPLE_LCD_V_RES : y;
        data->state = LV_INDEV_STATE_PRESSED;
    } else {
        data->state = LV_INDEV_STATE_RELEASED;
    }
}

// The knob driver calls these from the esp_timer task.
static void knob_right_cb(void *, void *) { s_knob_delta++; }
static void knob_left_cb(void *, void *) { s_knob_delta--; }

void input_init(void)
{
    uint8_t reg = 0x00, probe = 0;
    s_touch_present = i2c_master_write_read_device(BOARD_I2C_PORT, EXAMPLE_TOUCH_ADDR, &reg, 1, &probe, 1,
                                                   pdMS_TO_TICKS(20)) == ESP_OK;
    ESP_LOGI(TAG, "touch controller %s", s_touch_present ? "answered" : "did not answer (may be asleep)");

    static lv_indev_drv_t indev_drv;
    lv_indev_drv_init(&indev_drv);
    indev_drv.type = LV_INDEV_TYPE_POINTER;
    indev_drv.read_cb = touch_read_cb;
    lv_indev_drv_register(&indev_drv);

    knob_config_t cfg = {};
    cfg.gpio_encoder_a = KNOB_PIN_A;
    cfg.gpio_encoder_b = KNOB_PIN_B;
    knob_handle_t knob = iot_knob_create(&cfg);
    if (!knob) {
        ESP_LOGE(TAG, "knob init failed");
        return;
    }
    iot_knob_register_cb(knob, KNOB_RIGHT, knob_right_cb, NULL);
    iot_knob_register_cb(knob, KNOB_LEFT, knob_left_cb, NULL);
}

bool input_touch_present(void) { return s_touch_present; }

int input_take_knob_delta(void) { return s_knob_delta.exchange(0); }
