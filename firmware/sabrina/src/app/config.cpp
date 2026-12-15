#include "config.h"
#include <ArduinoJson.h>
#include <Preferences.h>
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "app_state.h"
#include "../ui/theme.h"

static SemaphoreHandle_t s_mux;
static Config s_cfg;
static bool s_dirty;
static uint32_t s_dirty_ms;

static void to_json(const Config &c, JsonDocument &d)
{
    d["theme"] = c.theme;
    d["brightness"] = c.brightness;
    d["volume"] = c.volume;
    d["haptics"] = c.haptics;
    d["reduce_motion"] = c.reduce_motion;
    d["mic"] = c.mic;
    d["handsfree"] = c.handsfree;
    d["name"] = c.name;
    d["clock_24h"] = c.clock_24h;
    d["timezone"] = c.timezone;
}

static bool printable(const String &s)
{
    for (size_t i = 0; i < s.length(); i++)
        if (s[i] < 0x20 || s[i] > 0x7E) return false;
    return true;
}

// Applies `in` on top of `c`. All-or-nothing: on error `c` may be half-written, so callers pass a copy.
static bool apply(Config &c, JsonObjectConst in, String &err)
{
    for (JsonPairConst kv : in) {
        String k = kv.key().c_str();
        JsonVariantConst v = kv.value();
        if (k == "theme") {
            if (!v.is<const char *>() || !theme_exists(v.as<const char *>())) {
                err = "theme must be one of: " + String(theme_names());
                return false;
            }
            c.theme = v.as<const char *>();
        } else if (k == "brightness" || k == "volume") {
            if (!v.is<int>()) { err = k + " must be a number"; return false; }
            int n = v.as<int>();
            int lo = k == "brightness" ? 5 : 0;
            if (n < lo || n > 100) { err = k + " must be " + lo + "-100"; return false; }
            (k == "brightness" ? c.brightness : c.volume) = (uint8_t)n;
        } else if (k == "haptics" || k == "reduce_motion" || k == "mic" || k == "clock_24h" || k == "handsfree") {
            if (!v.is<bool>()) { err = k + " must be true or false"; return false; }
            bool b = v.as<bool>();
            if (k == "haptics") c.haptics = b;
            else if (k == "reduce_motion") c.reduce_motion = b;
            else if (k == "mic") c.mic = b;
            else if (k == "handsfree") c.handsfree = b;
            else c.clock_24h = b;
        } else if (k == "name") {
            String s = v.as<const char *>() ? v.as<const char *>() : "";
            if (!v.is<const char *>() || s.length() < 1 || s.length() > 16 || !printable(s)) {
                err = "name must be 1-16 plain characters";
                return false;
            }
            c.name = s;
        } else if (k == "timezone") {
            String s = v.as<const char *>() ? v.as<const char *>() : "";
            if (!v.is<const char *>() || s.length() < 3 || s.length() > 48 || !printable(s)) {
                err = "timezone must be a POSIX TZ string such as EST5EDT,M3.2.0,M11.1.0";
                return false;
            }
            c.timezone = s;
        } else {
            err = "unknown setting '" + k + "'";
            return false;
        }
    }
    return true;
}

void config_init()
{
    s_mux = xSemaphoreCreateMutex();
    Preferences prefs;
    if (!prefs.begin("sabrina", false)) return;
    String saved = prefs.isKey("config") ? prefs.getString("config", "") : "";
    prefs.end();
    if (saved.length() == 0) return;
    JsonDocument d;
    Config c;
    String err;
    if (deserializeJson(d, saved) || !d.is<JsonObject>() || !apply(c, d.as<JsonObjectConst>(), err)) {
        log_w("saved settings ignored (%s); using defaults", err.c_str());
        return;
    }
    s_cfg = c;
}

Config config_snapshot()
{
    xSemaphoreTake(s_mux, portMAX_DELAY);
    Config c = s_cfg;
    xSemaphoreGive(s_mux);
    return c;
}

String config_json()
{
    JsonDocument d;
    to_json(config_snapshot(), d);
    String out;
    serializeJson(d, out);
    return out;
}

bool config_patch_json(const String &json, String &err, const char *source)
{
    JsonDocument d;
    if (deserializeJson(d, json) || !d.is<JsonObject>()) {
        err = "settings must be a JSON object, e.g. {\"theme\":\"violet\"}";
        return false;
    }
    xSemaphoreTake(s_mux, portMAX_DELAY);
    Config c = s_cfg;
    bool ok = apply(c, d.as<JsonObjectConst>(), err);
    if (ok) {
        s_cfg = c;
        s_dirty = true;
        s_dirty_ms = millis();
    }
    xSemaphoreGive(s_mux);
    if (ok) {
        ui_post(UI_CMD_CONFIG_CHANGED, source);
        if (strcmp(source, "mac") != 0) outbox_push("{\"t\":\"config\",\"source\":\"" + String(source) + "\",\"config\":" + config_json() + "}");
    }
    return ok;
}

void config_reset(const char *source)
{
    xSemaphoreTake(s_mux, portMAX_DELAY);
    s_cfg = Config();
    s_dirty = true;
    s_dirty_ms = millis();
    xSemaphoreGive(s_mux);
    ui_post(UI_CMD_CONFIG_CHANGED, source);
}

void config_loop()
{
    if (!s_dirty || millis() - s_dirty_ms < 1500) return;  // knob turns arrive in bursts
    String json = config_json();
    Preferences prefs;
    if (prefs.begin("sabrina", false)) {
        prefs.putString("config", json);
        prefs.end();
    }
    s_dirty = false;
}
