// One JSON snapshot of the device, used by the link ("hello"/"status") and USB (@status).
#pragma once
#include <Arduino.h>

String status_json(const char *type);
// Restart in ~300 ms (lets the reply get out first).
void reboot_later();
