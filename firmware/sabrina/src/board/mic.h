// PDM microphone (MSM261D4030H1CPM) on I2S0: 16 kHz, 16-bit, mono.
// The I2S channel is only enabled while capturing (push-to-talk), never continuously.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MIC_SAMPLE_RATE 16000

bool mic_init(void);
bool mic_present(void);
bool mic_start(void);   // discards anything left from the last capture
void mic_stop(void);
bool mic_capturing(void);
// Copies up to `max` bytes of captured 16-bit PCM. Waits up to timeout_ms for data.
size_t mic_read(uint8_t *dst, size_t max, int timeout_ms);
// Smoothed input level 0-100 for the listening animation.
int mic_level(void);
// Peak absolute sample since the last call (for the USB mic test).
int mic_take_peak(void);
