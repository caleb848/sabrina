#include "net.h"
#include <ESPmDNS.h>
#include <WiFi.h>
#include <sys/time.h>
#include "esp_sntp.h"
#include "app_state.h"
#include "config.h"
#include "vault.h"
#include "../board/board.h"

static String s_tz;
static bool s_services_started;
static bool s_joining;
static uint32_t s_last_poll_ms, s_lost_ms;

static void on_time_synced(struct timeval *)
{
    state_update([](NetState &s) {
        s.time_valid = true;
        s.time_source = "ntp";
    });
    ui_post(UI_CMD_NET_CHANGED);
}

static void apply_timezone(const String &tz)
{
    s_tz = tz;
    setenv("TZ", tz.c_str(), 1);
    tzset();
}

static void start_services()
{
    if (MDNS.begin(DEVICE_HOSTNAME)) {
        MDNS.addService("sabrina", "tcp", LINK_PORT);
        MDNS.addServiceTxt("sabrina", "tcp", "fw", FW_VERSION);
    }
    sntp_set_time_sync_notification_cb(on_time_synced);
    configTzTime(s_tz.c_str(), "pool.ntp.org", "time.google.com", "time.cloudflare.com");
    s_services_started = true;
}

void net_restart_wifi()
{
    String ssid, pass;
    WiFi.disconnect(false, true);
    s_services_started = false;
    MDNS.end();
    if (vault_wifi(ssid, pass)) {
        log_i("Wi-Fi: joining saved network");
        WiFi.begin(ssid.c_str(), pass.c_str());
        s_joining = true;
    } else {
        log_i("Wi-Fi: not set up (run ./sabrina setup)");
        s_joining = false;
    }
}

void net_init()
{
    analogReadResolution(12);
    apply_timezone(config_snapshot().timezone);
    if (time(nullptr) > 1735689600) {  // the RTC keeps time across a software restart
        state_update([](NetState &s) {
            s.time_valid = true;
            s.time_source = "rtc";
        });
    }
    WiFi.persistent(false);  // the vault is the single source of truth
    WiFi.setHostname(DEVICE_HOSTNAME);
    WiFi.mode(WIFI_STA);
    WiFi.setSleep(false);    // lower latency for push-to-talk audio
    WiFi.setAutoReconnect(true);
    net_restart_wifi();
}

void net_loop()
{
    const uint32_t now = millis();
    if (now - s_last_poll_ms < 500) return;
    s_last_poll_ms = now;

    const bool connected = WiFi.status() == WL_CONNECTED;
    if (connected && !s_services_started) {
        log_i("Wi-Fi: connected, IP %s", WiFi.localIP().toString().c_str());
        start_services();
    }
    // Belt and braces for router reboots: if auto-reconnect hasn't managed in 20 s, start over.
    if (!connected && s_joining) {
        if (!s_lost_ms) s_lost_ms = now;
        if (now - s_lost_ms > 20000) {
            s_lost_ms = now;
            log_w("Wi-Fi: still offline, rejoining");
            net_restart_wifi();
        }
    } else {
        s_lost_ms = 0;
    }
    String tz = config_snapshot().timezone;
    if (tz != s_tz) {
        apply_timezone(tz);
        if (s_services_started) configTzTime(s_tz.c_str(), "pool.ntp.org", "time.google.com", "time.cloudflare.com");
    }

    bool changed = false;
    state_update([&](NetState &s) {
        int rssi = connected ? WiFi.RSSI() : 0;
        changed = s.wifi_connected != connected || abs(s.rssi - rssi) >= 8;
        s.wifi_connected = connected;
        s.ip = connected ? WiFi.localIP().toString() : "";
        s.rssi = rssi;
    });
    if (changed) ui_post(UI_CMD_NET_CHANGED);
}

bool net_set_time(int64_t epoch, const char *source, String &err)
{
    if (epoch < 1735689600LL || epoch > 4102444800LL) {
        err = "epoch out of range";
        return false;
    }
    if (state_get().time_source == "ntp") return true;  // NTP wins over the Mac's clock
    struct timeval tv = {.tv_sec = (time_t)epoch, .tv_usec = 0};
    settimeofday(&tv, nullptr);
    state_update([&](NetState &s) {
        s.time_valid = true;
        s.time_source = source;
    });
    ui_post(UI_CMD_NET_CHANGED);
    return true;
}

float net_supply_volts()
{
    // BATT_ADC = 5 V rail / 2 (10k/10k). analogReadMilliVolts uses the eFuse calibration.
    return analogReadMilliVolts(SUPPLY_ADC_PIN) * 2 / 1000.0f;
}
