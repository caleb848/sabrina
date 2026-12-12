#pragma once
#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// DRV2605 effect IDs (ERM library 1, the library Waveshare's example selects).
#define HAPTIC_TICK_STRONG   24  // Sharp Tick 1 - 100%
#define HAPTIC_TICK_MEDIUM   25  // Sharp Tick 2 - 80%
#define HAPTIC_TICK_LIGHT    26  // Sharp Tick 3 - 60%
#define HAPTIC_CLICK         1   // Strong Click - 100%
#define HAPTIC_SOFT_BUMP     8   // Soft Bump - 60%
#define HAPTIC_DOUBLE_CLICK  10  // Double Click - 100%

// Needs the shared I2C bus to be up (Touch_Init installs it). Returns false if
// the DRV2605 does not answer; haptics_play() is then a no-op.
bool haptics_init(void);
bool haptics_present(void);
void haptics_play(uint8_t effect);

#ifdef __cplusplus
}
#endif
