// Credentials that live only on the device: Wi-Fi network + password and the 32-byte
// link key shared with the paired Mac (the Mac keeps its copy in the macOS Keychain).
// Stored in NVS namespace "vault". NVS is not flash-encrypted on this board (turning that on
// burns eFuses permanently), so anyone holding the device can read it; revoke from the Mac.
#pragma once
#include <Arduino.h>

void vault_init();
bool vault_paired();
bool vault_key(uint8_t out[32]);
String vault_mac_name();
bool vault_wifi(String &ssid, String &pass);

// Pairing over USB, approved by a code shown on the screen:
//   pair_begin() shows a fresh 6-digit code for 2 minutes;
//   pair_finish() stores the key (+ Wi-Fi) only if the typed code matches. 3 wrong codes end it.
String pair_begin();
bool pair_finish(const String &code, const String &key_hex, const String &mac_name, String &err);
bool vault_set_wifi(const String &ssid, const String &pass, String &err);
// Forgets the Mac (link key). keep_wifi=false also forgets the network.
void vault_unpair(bool keep_wifi);
