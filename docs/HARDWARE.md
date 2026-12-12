# Hardware: Waveshare ESP32-S3-Knob-Touch-LCD-1.8

Every value here was taken from Waveshare's own files or read from the chips. Where a fact comes from, it's listed.

## Chips (read from the device with `esptool chip-id`)

| Role | Chip | Flash | Notes |
|---|---|---|---|
| Main (our firmware) | ESP32-S3 (QFN56) rev 0.2 | 16 MB quad flash, run in DIO 80 MHz like Waveshare's image | 8 MB embedded PSRAM (AP 3.3 V, octal), 240 MHz, MAC `44:bd:8d:79:c4:64` |
| Secondary (leave alone) | ESP32-U4WDH rev 3.1 | 4 MB embedded | MAC `48:3f:da:d4:95:a0`. Waveshare's wiki says "Wi-Fi and classic Bluetooth". |

## USB (observed on this unit, 2026-12-11)

One USB-C port. Which chip you reach depends on the plug orientation **at the knob** (Waveshare: "The two insertion orientations of the Type-C plug connect to different download channels"):

| Orientation | macOS sees | Leads to |
|---|---|---|
| A | `USB JTAG/serial debug unit` (0x303A:0x1001), `/dev/cu.usbmodem101` | **ESP32-S3** native USB-Serial/JTAG: flashing, logs, `./knob` over USB |
| B | `USB Serial` CH340 (0x1A86:0x7523), `/dev/cu.usbserial-10` | secondary ESP32 UART0 |

- The S3's native USB resets itself into the bootloader when esptool asks, and re-enumerates after every reset (the port vanishes for about a second). Firmware uses `USB Mode: Hardware CDC and JTAG` + `USB CDC On Boot: Enabled`, so `Serial` and log output come out on this port.
- Manual fallback (per the wiki): hold the ESP32-S3 BOOT button while powering on.
- On this USB-Serial/JTAG port, **RTS=1 with DTR=0 resets the chip**. macOS raises both lines when a port opens, and pyserial applies DTR before RTS, so opening with DTR=0/RTS=0 resets the knob. `./knob` opens with DTR=1/RTS=0 (never a reset) and only pulses reset on purpose. Any other serial tool may reset the knob when it connects.
- The plug contact matters: when it was loose or moved, the board's switch flipped from the ESP32-S3 to the secondary chip in the middle of a flash. `./knob deploy` now waits for the port to come back, and a firmware `@bootloader` command lets it flash without the reset lines.
- Apple's CH340 driver drops bytes on long reads (seen at 115200, 460800 and 921600 baud), so the secondary chip's backup was read in checksummed chunks.

## Pins (ESP32-S3)

| Function | GPIO | Source |
|---|---|---|
| LCD QSPI CS / CLK / D0 / D1 / D2 / D3 | 14 / 13 / 15 / 16 / 17 / 18 | `08_LVGL_Test/lcd_config.h` |
| LCD reset | 21 | same |
| Backlight (PWM, LEDC 50 kHz, 8-bit) | 47 | same + `lcd_bl_pwm_bsp.c` |
| Touch CST816 I2C SDA / SCL, address 0x15 | 11 / 12 | same + `cst816.cpp` |
| Haptics DRV2605 (I2C, address 0x5A, ERM library 1) | 11 / 12 (shared) | `03_DRV2605_Test` |
| Knob "right" (clockwise) pulse / "left" pulse | 8 / 7 | `04_Encoder_Test` (`bidi_switch_knob.c`: each direction pulses its own line; not quadrature) |
| Battery / supply sense, 1:2 divider | 1 (ADC1 channel 0) | `01_ADC_Test/adc_bsp.cpp` |

Also on the board, not used yet: PCM5100A I2S DAC + speaker pads, digital microphone, microSD (SDMMC 4-bit), power button. The knob has **no push switch**; Waveshare's wiki calls it a "dual encoder", acting on the ESP32-S3 and the ESP32 respectively.

## Display

360x360 round panel over QSPI at 40 MHz, RGB565 with byte swap (`LV_COLOR_16_SWAP 1`). The driver is Waveshare's `esp_lcd_sh8601.c` with their own init table (copied verbatim into `src/board/display.c`). Updates must start on even pixels and end on odd ones: `rounder_cb`, plus Waveshare's patch to LVGL (`lv_refr.c`: `height &= ~0x1UL`) that keeps draw strips even.

## Partitions (same layout as Waveshare's factory image)

| Name | Offset | Size |
|---|---|---|
| nvs (settings, Wi-Fi, token) | 0x9000 | 20 KB |
| otadata | 0xE000 | 8 KB |
| app0 / app1 (Wi-Fi updates swap between them) | 0x10000 / 0x310000 | 3 MB each |
| ffat (unused) | 0x610000 | 9.9 MB |
| coredump | 0xFF0000 | 64 KB |

Arduino board settings (in `scripts/env.sh`): ESP32S3 Dev Module, Flash 16 MB, DIO, OPI PSRAM, partition scheme "16M Flash (3MB APP/9.9MB FATFS)", USB Mode Hardware CDC and JTAG, USB CDC on boot enabled (console on the native USB), CPU 240 MHz.
