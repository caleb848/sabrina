#pragma once
#include <stdbool.h>

// Touch (CST816 via Waveshare's cst816.cpp) as an LVGL pointer, plus the rotary
// knob (Waveshare's bidi_switch_knob driver). Call after display_init(), while
// holding display_lock().
void input_init(void);
bool input_touch_present(void);
// Net detents since the last call: positive = clockwise. Safe from any task.
int input_take_knob_delta(void);
