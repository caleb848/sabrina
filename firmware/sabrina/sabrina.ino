// Sabrina firmware for the Waveshare ESP32-S3-Knob-Touch-LCD-1.8 (ESP32-S3 side).
// The device is Sabrina's face and ears; the Mac companion is her brain (see README.md).
// Build, flash and talk to it from the project root:  ./sabrina deploy
#include "src/app/app_state.h"
#include "src/app/config.h"
#include "src/app/link.h"
#include "src/app/net.h"
#include "src/app/serial_cmd.h"
#include "src/app/vault.h"
#include "src/board/cst816.h"
#include "src/board/display.h"
#include "src/board/haptics.h"
#include "src/board/input.h"
#include "src/board/mic.h"
#include "src/ui/ui.h"

void setup()
{
    Serial.setRxBufferSize(4096);
    Serial.begin(115200);
    log_i("%s %s starting (%s, %u MB flash, %u MB PSRAM)", FW_NAME, FW_VERSION, ESP.getChipModel(),
          (unsigned)(ESP.getFlashChipSize() >> 20), (unsigned)(ESP.getPsramSize() >> 20));

    state_init();
    config_init();
    vault_init();
    Touch_Init();      // installs the shared I2C bus (Waveshare driver)
    haptics_init();
    if (!mic_init()) log_e("microphone init failed; push-to-talk disabled");

    if (!display_init()) log_e("display init failed; continuing without UI");
    if (display_lock(-1)) {
        input_init();
        ui_init();
        lv_refr_now(nullptr);  // draw the first frame before the backlight comes on
        display_unlock();
    }
    display_set_brightness(config_snapshot().brightness);

    net_init();
    link_init();
    Serial.println("@@ready " FW_NAME " " FW_VERSION);
}

void loop()
{
    net_loop();
    serial_cmd_loop();
    config_loop();
    delay(2);
}
