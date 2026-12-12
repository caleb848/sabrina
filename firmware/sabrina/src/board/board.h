// Waveshare ESP32-S3-Knob-Touch-LCD-1.8, ESP32-S3 side.
// Every pin here comes from Waveshare's official examples and schematic (see docs/HARDWARE.md):
//   lcd_config.h (08_LVGL_Test), 04_Encoder_Test, 03_DRV2605_Test, 01_ADC_Test, 07_Audio_Test,
//   ESP32-S3-Knob-Touch-LCD-1.8-schematic (2_ESP32S3-R8, 4_OTHER, 5_DAC).
#pragma once
#include "lcd_config.h"  // LCD QSPI pins, backlight, touch I2C pins, 360x360

#define KNOB_PIN_A        8     // pulses on clockwise detents ("KNOB_RIGHT")
#define KNOB_PIN_B        7     // pulses on counter-clockwise detents ("KNOB_LEFT")

#define BOARD_I2C_PORT    I2C_NUM_0  // shared by CST816 touch (0x15) and DRV2605 haptics
#define DRV2605_ADDR      0x5A

// Schematic net BATT_ADC: the board's 5 V rail through a 10k/10k divider.
// It measures the supply rail, not a battery cell.
#define SUPPLY_ADC_PIN    1

// MSM261D4030H1CPM PDM microphone (L/R tied low = left slot). PDM RX only exists on I2S0.
#define MIC_PDM_CLK_PIN   45    // PDM_MIC_SCK
#define MIC_PDM_DATA_PIN  46    // PDM_MIC_DATA

// PCM5100A DAC (3.5 mm jack / speaker pads on the base board). GPIO0 drives the
// CH445P switch: high = the ESP32-S3 owns the DAC's I2S lines (Waveshare 07_Audio_Test).
#define DAC_I2S_BCK_PIN   39
#define DAC_I2S_WS_PIN    40
#define DAC_I2S_DIN_PIN   41
#define DAC_SWITCH_PIN    0
