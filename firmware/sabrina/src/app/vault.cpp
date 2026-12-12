#include "vault.h"
#include <Preferences.h>
#include "esp_random.h"
#include "app_state.h"

static const uint32_t PAIR_WINDOW_MS = 120000;
static String s_code;
static uint32_t s_code_ms;
static int s_code_tries;

static void refresh_state()
{
    String name = vault_mac_name();
    bool paired = vault_paired();
    String ssid, pass;
    bool wifi = vault_wifi(ssid, pass);
    state_update([&](NetState &s) {
        s.paired = paired;
        s.mac_name = name;
        s.wifi_configured = wifi;
        s.ssid = ssid;
    });
    ui_post(UI_CMD_NET_CHANGED);
}

void vault_init() { refresh_state(); }

bool vault_key(uint8_t out[32])
{
    Preferences p;
    if (!p.begin("vault", false)) return false;
    size_t n = p.isKey("key") ? p.getBytes("key", out, 32) : 0;
    p.end();
    return n == 32;
}

bool vault_paired()
{
    uint8_t k[32];
    bool ok = vault_key(k);
    memset(k, 0, sizeof(k));
    return ok;
}

String vault_mac_name()
{
    Preferences p;
    if (!p.begin("vault", false)) return "";
    String n = p.isKey("mac") ? p.getString("mac", "") : "";
    p.end();
    return n;
}

bool vault_wifi(String &ssid, String &pass)
{
    Preferences p;
    if (!p.begin("vault", false)) return false;
    ssid = p.isKey("ssid") ? p.getString("ssid", "") : "";
    pass = p.isKey("pass") ? p.getString("pass", "") : "";
    p.end();
    return ssid.length() > 0;
}

String pair_begin()
{
    char buf[8];
    snprintf(buf, sizeof(buf), "%06lu", (unsigned long)(esp_random() % 1000000));
    s_code = buf;
    s_code_ms = millis();
    s_code_tries = 0;
    ui_post(UI_CMD_PAIR_CODE, s_code);
    return s_code;
}

static bool hex_to_bytes(const String &hex, uint8_t *out, size_t n)
{
    if (hex.length() != n * 2) return false;
    for (size_t i = 0; i < n; i++) {
        char pair[3] = {hex[2 * i], hex[2 * i + 1], 0};
        char *end;
        long v = strtol(pair, &end, 16);
        if (*end) return false;
        out[i] = (uint8_t)v;
    }
    return true;
}

bool pair_finish(const String &code, const String &key_hex, const String &mac_name, String &err)
{
    if (s_code.length() == 0 || millis() - s_code_ms > PAIR_WINDOW_MS) {
        s_code = "";
        ui_post(UI_CMD_PAIR_CODE, "");
        err = "no pairing in progress (or it expired); start again";
        return false;
    }
    // Constant-time compare of the 6 digits.
    uint8_t diff = code.length() != s_code.length();
    for (size_t i = 0; i < s_code.length(); i++) diff |= (i < code.length() ? code[i] : 0) ^ s_code[i];
    if (diff) {
        if (++s_code_tries >= 3) {
            s_code = "";
            ui_post(UI_CMD_PAIR_CODE, "");
            ui_post(UI_CMD_PAIR_RESULT, "Pairing cancelled");
            err = "wrong code three times; pairing cancelled";
        } else {
            err = "wrong code";
        }
        return false;
    }
    uint8_t key[32];
    if (!hex_to_bytes(key_hex, key, 32)) {
        err = "key must be 64 hex characters";
        return false;
    }
    if (mac_name.length() < 1 || mac_name.length() > 40) {
        err = "Mac name must be 1-40 characters";
        return false;
    }
    Preferences p;
    if (!p.begin("vault", false)) {
        err = "could not open storage";
        return false;
    }
    p.putBytes("key", key, 32);
    p.putString("mac", mac_name);
    p.end();
    memset(key, 0, sizeof(key));
    s_code = "";
    ui_post(UI_CMD_PAIR_CODE, "");
    ui_post(UI_CMD_PAIR_RESULT, "ok");
    refresh_state();
    return true;
}

bool vault_set_wifi(const String &ssid, const String &pass, String &err)
{
    if (ssid.length() < 1 || ssid.length() > 32) {
        err = "network name must be 1-32 characters";
        return false;
    }
    if (pass.length() > 63 || (pass.length() > 0 && pass.length() < 8)) {
        err = "Wi-Fi password must be 8-63 characters (or empty for an open network)";
        return false;
    }
    Preferences p;
    if (!p.begin("vault", false)) {
        err = "could not open storage";
        return false;
    }
    p.putString("ssid", ssid);
    p.putString("pass", pass);
    p.end();
    refresh_state();
    return true;
}

void vault_unpair(bool keep_wifi)
{
    Preferences p;
    if (p.begin("vault", false)) {
        p.remove("key");
        p.remove("mac");
        if (!keep_wifi) {
            p.remove("ssid");
            p.remove("pass");
        }
        p.end();
    }
    refresh_state();
}
