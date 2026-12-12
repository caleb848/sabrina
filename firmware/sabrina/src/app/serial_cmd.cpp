#include "serial_cmd.h"
#include <Arduino.h>
#include <ArduinoJson.h>
#include "esp_system.h"
#include "mbedtls/base64.h"
#include "soc/rtc_cntl_reg.h"
#include "app_state.h"
#include "config.h"
#include "link.h"
#include "net.h"
#include "screenshot.h"
#include "status.h"
#include "vault.h"
#include "../board/mic.h"

static const size_t CHUNK = 512;
static const size_t MAX_LINE = 4096;
static String s_line;
static uint8_t *s_audio;       // last @mic-test recording (PSRAM)
static size_t s_audio_len;

static void reply_ok(const String &json)
{
    Serial.print("@@ok ");
    Serial.println(json);
}

static void reply_err(const String &msg)
{
    JsonDocument d;
    d["error"] = msg;
    String body;
    serializeJson(d, body);
    Serial.print("@@err ");
    Serial.println(body);
}

static void send_chunk(const uint8_t *data, size_t size, long index)
{
    size_t off = (size_t)index * CHUNK;
    if (!data || index < 0 || off >= size) {
        reply_err("no such chunk");
        return;
    }
    size_t n = min(CHUNK, size - off);
    unsigned char b64[CHUNK * 4 / 3 + 8];
    size_t b64_len = 0;
    mbedtls_base64_encode(b64, sizeof(b64), &b64_len, data + off, n);
    Serial.printf("@@chunk %ld %08lx ", index, (unsigned long)shot_crc32(data + off, n));
    Serial.write(b64, b64_len);
    Serial.println();
}

static String blob_info(const uint8_t *data, size_t size)
{
    JsonDocument d;
    d["bytes"] = size;
    d["chunk"] = CHUNK;
    d["chunks"] = (size + CHUNK - 1) / CHUNK;
    d["crc"] = String(shot_crc32(data, size), HEX);
    String body;
    serializeJson(d, body);
    return body;
}

static void mic_test(long ms)
{
    if (ms < 200 || ms > 6000) {
        reply_err("duration must be 200-6000 ms");
        return;
    }
    if (link_active() || mic_capturing()) {
        reply_err("microphone busy (a Mac session is open); try again with the companion stopped");
        return;
    }
    free(s_audio);
    s_audio_len = 0;
    size_t want = (size_t)ms * MIC_SAMPLE_RATE * 2 / 1000;
    s_audio = (uint8_t *)heap_caps_malloc(want, MALLOC_CAP_SPIRAM);
    if (!s_audio || !mic_start()) {
        reply_err("microphone unavailable");
        return;
    }
    uint32_t end = millis() + ms + 400;
    while (s_audio_len < want && millis() < end) s_audio_len += mic_read(s_audio + s_audio_len, want - s_audio_len, 50);
    mic_stop();
    JsonDocument d;
    deserializeJson(d, blob_info(s_audio, s_audio_len));
    d["rate"] = MIC_SAMPLE_RATE;
    d["peak"] = mic_take_peak();
    String body;
    serializeJson(d, body);
    reply_ok(body);
}

static void handle(const String &line)
{
    int space = line.indexOf(' ');
    String cmd = space < 0 ? line : line.substring(0, space);
    String arg = space < 0 ? "" : line.substring(space + 1);
    arg.trim();
    String err;

    if (cmd == "@ping") {
        reply_ok("{\"device\":\"" FW_NAME "\",\"firmware\":\"" FW_VERSION "\"}");
    } else if (cmd == "@status") {
        reply_ok(status_json("status"));
    } else if (cmd == "@config") {
        if (arg.length() == 0) reply_ok(config_json());
        else if (config_patch_json(arg, err, "usb")) reply_ok(config_json());
        else reply_err(err);
    } else if (cmd == "@config-reset") {
        config_reset("usb");
        reply_ok(config_json());
    } else if (cmd == "@ui") {
        // Feed a Mac message (assist/card/approval/sessions...) to the UI. For tests and screenshots.
        JsonDocument d;
        if (deserializeJson(d, arg) || !d["t"].is<const char *>()) reply_err("expected {\"t\":...}");
        else {
            ui_post(UI_CMD_MAC, arg);
            reply_ok("{\"ok\":true}");
        }
    } else if (cmd == "@time") {
        if (net_set_time(atoll(arg.c_str()), "usb", err)) reply_ok("{\"ok\":true}");
        else reply_err(err);
    } else if (cmd == "@pair-begin") {
        pair_begin();
        reply_ok("{\"shown\":true,\"expires_s\":120}");  // the code is only on the screen
    } else if (cmd == "@pair-finish") {
        JsonDocument d;
        if (deserializeJson(d, arg) || !d["code"].is<const char *>() || !d["key"].is<const char *>() ||
            !d["mac"].is<const char *>()) {
            reply_err("expected {\"code\":...,\"key\":...,\"mac\":...}");
        } else if (pair_finish(d["code"].as<const char *>(), d["key"].as<const char *>(), d["mac"].as<const char *>(), err)) {
            link_drop();  // any session with an old key ends now
            reply_ok("{\"paired\":true}");
        } else {
            reply_err(err);
        }
    } else if (cmd == "@wifi") {
        JsonDocument d;
        if (deserializeJson(d, arg) || !d["ssid"].is<const char *>()) {
            reply_err("expected {\"ssid\":...,\"pass\":...}");
        } else if (vault_set_wifi(d["ssid"].as<const char *>(), d["pass"] | "", err)) {
            net_restart_wifi();
            reply_ok("{\"saved\":true}");
        } else {
            reply_err(err);
        }
    } else if (cmd == "@unpair") {
        vault_unpair(arg != "all");
        link_drop();
        reply_ok(arg == "all" ? "{\"unpaired\":true,\"wifi_cleared\":true}" : "{\"unpaired\":true}");
        if (arg == "all") net_restart_wifi();
    } else if (cmd == "@shot") {
        if (!shot_capture(err)) reply_err(err);
        else reply_ok(blob_info(shot_data(), shot_size()));
    } else if (cmd == "@shot-chunk") {
        send_chunk(shot_data(), shot_size(), arg.toInt());
    } else if (cmd == "@shot-free") {
        shot_free();
        reply_ok("{\"ok\":true}");
    } else if (cmd == "@mic-test") {
        mic_test(arg.length() ? arg.toInt() : 3000);
    } else if (cmd == "@mic-chunk") {
        send_chunk(s_audio, s_audio_len, arg.toInt());
    } else if (cmd == "@bootloader") {
        // Restart straight into ROM download mode, so the Mac can flash even when the
        // USB reset lines don't get through while this firmware runs.
        reply_ok("{\"bootloader\":true}");
        Serial.flush();
        delay(100);
        REG_WRITE(RTC_CNTL_OPTION1_REG, RTC_CNTL_FORCE_DOWNLOAD_BOOT);
        esp_restart();
    } else if (cmd == "@reboot") {
        reply_ok("{\"rebooting\":true}");
        reboot_later();
    } else {
        reply_err("unknown command " + cmd);
    }
}

void serial_cmd_loop()
{
    while (Serial.available()) {
        char c = (char)Serial.read();
        if (c == '\n' || c == '\r') {
            if (s_line.startsWith("@")) handle(s_line);
            s_line = "";
        } else if (s_line.length() < MAX_LINE) {
            s_line += c;
        } else {
            s_line = "";  // overlong line: drop it
        }
    }
}
