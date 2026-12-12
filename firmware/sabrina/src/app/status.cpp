#include "status.h"
#if __has_include("build_info.h")
#include "build_info.h"  // written by scripts/build.sh on every build
#else
#define BUILD_STAMP __DATE__ " " __TIME__
#endif
#include <ArduinoJson.h>
#include "esp_system.h"
#include "esp_timer.h"
#include "app_state.h"
#include "config.h"
#include "link.h"
#include "net.h"
#include "../board/display.h"
#include "../board/haptics.h"
#include "../board/input.h"
#include "../board/mic.h"
#include "../ui/ui.h"

static const char *reset_reason()
{
    switch (esp_reset_reason()) {
    case ESP_RST_POWERON: return "power-on";
    case ESP_RST_SW: return "software";
    case ESP_RST_PANIC: return "crash";
    case ESP_RST_INT_WDT:
    case ESP_RST_TASK_WDT:
    case ESP_RST_WDT: return "watchdog";
    case ESP_RST_BROWNOUT: return "brownout";
    case ESP_RST_USB: return "usb";
    case ESP_RST_DEEPSLEEP: return "deep-sleep";
    default: return "other";
    }
}

String status_json(const char *type)
{
    NetState n = state_get();
    display_stats_t ds;
    display_get_stats(&ds);
    JsonDocument d;
    d["t"] = type;
    d["device"] = FW_NAME;
    d["fw"] = FW_VERSION;
    d["built"] = BUILD_STAMP;
    d["uptime_s"] = (uint32_t)(esp_timer_get_time() / 1000000);
    d["reset"] = reset_reason();
    d["heap_kb"] = ESP.getFreeHeap() / 1024;
    d["heap_min_kb"] = ESP.getMinFreeHeap() / 1024;
    d["psram_kb"] = ESP.getFreePsram() / 1024;
    d["supply_v"] = roundf(net_supply_volts() * 100) / 100;
    JsonObject w = d["wifi"].to<JsonObject>();
    w["configured"] = n.wifi_configured;
    w["connected"] = n.wifi_connected;
    if (n.wifi_connected) {
        w["ssid"] = n.ssid;
        w["ip"] = n.ip;
        w["rssi"] = n.rssi;
    }
    JsonObject m = d["mac"].to<JsonObject>();
    m["paired"] = n.paired;
    if (n.paired) m["name"] = n.mac_name;
    m["linked"] = n.mac_linked;
    m["link_failures"] = n.link_failures;
    m["last_close"] = link_last_close();
    JsonObject t = d["time"].to<JsonObject>();
    t["valid"] = n.time_valid;
    t["source"] = n.time_source;
    if (n.time_valid) t["epoch"] = (long long)time(nullptr);
    JsonObject hw = d["hardware"].to<JsonObject>();
    hw["touch"] = input_touch_present();
    hw["haptics"] = haptics_present();
    hw["mic"] = mic_present();
    JsonObject ui = d["ui"].to<JsonObject>();
    ui["screen"] = ui_screen_id();
    ui["refreshes"] = ds.refreshes;
    ui["last_frame_ms"] = ds.last_render_ms;
    ui["max_frame_ms"] = ds.max_render_ms;
    JsonDocument cfg;
    deserializeJson(cfg, config_json());
    d["config"] = cfg;
    String out;
    serializeJson(d, out);
    return out;
}

static void reboot_task(void *)
{
    vTaskDelay(pdMS_TO_TICKS(300));
    esp_restart();
}

void reboot_later() { xTaskCreate(reboot_task, "reboot", 2048, NULL, 1, NULL); }
