// Wi-Fi (2.4 GHz station), mDNS (sabrina.local, _sabrina._tcp) and NTP time (Toronto).
// Credentials come from the vault; the link to the Mac is in link.cpp.
#pragma once
#include <Arduino.h>

void net_init();
void net_loop();
// Re-reads the vault and (re)joins the stored network.
void net_restart_wifi();
bool net_set_time(int64_t epoch, const char *source, String &err);
float net_supply_volts();
