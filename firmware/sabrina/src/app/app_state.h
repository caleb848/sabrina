// Shared runtime state and the queues between tasks.
//   - Network / link code writes NetState; the UI reads snapshots of it.
//   - Anything that wants the UI to react posts a UiCmd; only the LVGL task touches LVGL.
//   - The UI queues outgoing JSON events for the Mac companion (link_send happens in the link task).
#pragma once
#include <Arduino.h>
#include <functional>

#define FW_NAME     "sabrina"
#define FW_VERSION  "0.1.0"
#define DEVICE_HOSTNAME "sabrina"
#define LINK_PORT   4520

struct NetState {
    bool wifi_configured = false;
    bool wifi_connected = false;
    String ssid;
    String ip;
    int rssi = 0;
    bool time_valid = false;
    String time_source;        // "ntp", "mac", "serial", "rtc" or ""
    bool paired = false;       // a Mac link key is stored
    String mac_name;           // the paired Mac's display name
    bool mac_linked = false;   // an authenticated session is open right now
    uint32_t mac_seen_ms = 0;
    uint32_t link_failures = 0;
};

void state_init();
NetState state_get();
void state_update(const std::function<void(NetState &)> &fn);

// Messages for the LVGL task. `json` carries the full Mac message for the rich ones.
enum UiCmdType : uint8_t {
    UI_CMD_NET_CHANGED,     // re-read NetState
    UI_CMD_CONFIG_CHANGED,  // re-read config (theme, brightness...)
    UI_CMD_MAC,             // a JSON message from the Mac (or @ui over USB): assist/card/approval/sessions...
    UI_CMD_PAIR_CODE,       // json = 6-digit code to show, "" = hide
    UI_CMD_PAIR_RESULT,     // json = "ok" or the error text
    UI_CMD_LINK_LOST,       // the Mac session dropped (cancel anything waiting on it)
};

struct UiCmd {
    UiCmdType type;
    String json;
};

void ui_post(UiCmdType type, const String &json = String());
bool ui_take(UiCmd *out);

// Outgoing events for the Mac (JSON objects). Dropped when no session is open.
void outbox_push(const String &json);
bool outbox_take(String *out);
void outbox_clear();
