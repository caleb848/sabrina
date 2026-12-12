// DRV2605 haptic driver over the I2C bus Waveshare's touch driver installs.
// Register setup follows the standard DRV2605 ERM open-loop sequence (the same
// one SensorLib/Adafruit use), with library 1 as in Waveshare's 03_DRV2605_Test.
#include "haptics.h"
#include "board.h"
#include "driver/i2c.h"
#include "esp_log.h"

#define REG_STATUS     0x00
#define REG_MODE       0x01
#define REG_RTP        0x02
#define REG_LIBRARY    0x03
#define REG_WAVESEQ1   0x04
#define REG_WAVESEQ2   0x05
#define REG_GO         0x0C
#define REG_OVERDRIVE  0x0D
#define REG_SUSTAINPOS 0x0E
#define REG_SUSTAINNEG 0x0F
#define REG_BREAK      0x10
#define REG_AUDIOMAX   0x13
#define REG_FEEDBACK   0x1A
#define REG_CONTROL3   0x1D

static const char *TAG = "haptics";
static bool s_present;

static esp_err_t wr(uint8_t reg, uint8_t val)
{
    uint8_t buf[2] = {reg, val};
    return i2c_master_write_to_device(BOARD_I2C_PORT, DRV2605_ADDR, buf, 2, pdMS_TO_TICKS(20));
}

static esp_err_t rd(uint8_t reg, uint8_t *val)
{
    return i2c_master_write_read_device(BOARD_I2C_PORT, DRV2605_ADDR, &reg, 1, val, 1, pdMS_TO_TICKS(20));
}

bool haptics_init(void)
{
    uint8_t status = 0, feedback = 0, control3 = 0;
    if (rd(REG_STATUS, &status) != ESP_OK) {
        ESP_LOGW(TAG, "DRV2605 not found at 0x%02X", DRV2605_ADDR);
        return false;
    }
    wr(REG_MODE, 0x00);  // leave standby, internal trigger
    wr(REG_RTP, 0x00);
    wr(REG_WAVESEQ1, HAPTIC_CLICK);
    wr(REG_WAVESEQ2, 0);
    wr(REG_OVERDRIVE, 0);
    wr(REG_SUSTAINPOS, 0);
    wr(REG_SUSTAINNEG, 0);
    wr(REG_BREAK, 0);
    wr(REG_AUDIOMAX, 0x64);
    rd(REG_FEEDBACK, &feedback);
    wr(REG_FEEDBACK, feedback & 0x7F);   // ERM actuator
    rd(REG_CONTROL3, &control3);
    wr(REG_CONTROL3, control3 | 0x20);   // ERM open loop
    wr(REG_LIBRARY, 1);
    s_present = true;
    ESP_LOGI(TAG, "DRV2605 ready (device id %u)", (unsigned)(status >> 5));
    return true;
}

bool haptics_present(void) { return s_present; }

void haptics_play(uint8_t effect)
{
    if (!s_present) return;
    wr(REG_WAVESEQ1, effect);
    wr(REG_WAVESEQ2, 0);
    wr(REG_GO, 1);
}
