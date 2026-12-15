#include "link.h"
#include <ArduinoJson.h>
#include <WiFi.h>
#include <atomic>
#include "esp_random.h"
#include "mbedtls/gcm.h"
#include "mbedtls/md.h"
#include "app_state.h"
#include "config.h"
#include "net.h"
#include "status.h"
#include "vault.h"
#include "../board/mic.h"

static const uint32_t IDLE_TIMEOUT_MS = 8000;   // the Mac pings every 2 s
static const uint32_t STATUS_EVERY_MS = 5000;
static const size_t MAX_FRAME = 4096;
static const uint8_t KIND_JSON = 1, KIND_AUDIO = 2, KIND_STREAM = 3;  // 3 = hands-free mic stream

enum VoiceState : uint8_t { VOICE_IDLE, VOICE_STREAMING, VOICE_ENDING, VOICE_CANCELLING };

struct Dir {
    mbedtls_gcm_context gcm;
    uint64_t counter;
};

static std::atomic<bool> s_active{false};
static std::atomic<bool> s_drop{false};
static std::atomic<uint8_t> s_voice{VOICE_IDLE};
static std::atomic<bool> s_stream{false};
static std::atomic<uint32_t> s_voice_id{0};
static uint32_t s_voice_started_ms;
static uint32_t s_fail_count, s_fail_window_ms, s_lockout_until_ms;
static const char *volatile s_last_close = "none yet";

enum Handshake : uint8_t { HS_OK, HS_SILENT, HS_BAD, HS_NOT_PAIRED };

// ------------------------------------------------------------------ framing

static bool read_exact(WiFiClient &c, uint8_t *buf, size_t n, uint32_t timeout_ms)
{
    uint32_t start = millis();
    size_t got = 0;
    while (got < n) {
        if (!c.connected()) return false;
        int avail = c.available();
        if (avail > 0) {
            int r = c.read(buf + got, min((size_t)avail, n - got));
            if (r > 0) got += r;
        } else {
            if (millis() - start > timeout_ms) return false;
            delay(2);
        }
    }
    return true;
}

static bool write_frame(WiFiClient &c, const uint8_t *payload, size_t n)
{
    uint8_t hdr[2] = {(uint8_t)(n >> 8), (uint8_t)n};
    return c.write(hdr, 2) == 2 && c.write(payload, n) == n;
}

// Reads one frame into buf (len returned). false on timeout, close or oversize.
static bool read_frame(WiFiClient &c, uint8_t *buf, size_t &len, uint32_t timeout_ms)
{
    uint8_t hdr[2];
    if (!read_exact(c, hdr, 2, timeout_ms)) return false;
    len = ((size_t)hdr[0] << 8) | hdr[1];
    if (len == 0 || len > MAX_FRAME) return false;
    return read_exact(c, buf, len, 2000);
}

static void hmac(const uint8_t key[32], const char *label, const uint8_t nc[16], const uint8_t nd[16], uint8_t out[32])
{
    uint8_t msg[64];
    size_t l = strlen(label);
    memcpy(msg, label, l);
    memcpy(msg + l, nc, 16);
    memcpy(msg + l + 16, nd, 16);
    mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), key, 32, msg, l + 32, out);
}

static String to_hex(const uint8_t *b, size_t n)
{
    static const char *H = "0123456789abcdef";
    String s;
    s.reserve(n * 2);
    for (size_t i = 0; i < n; i++) {
        s += H[b[i] >> 4];
        s += H[b[i] & 15];
    }
    return s;
}

static bool from_hex(const char *hex, uint8_t *out, size_t n)
{
    if (!hex || strlen(hex) != n * 2) return false;
    for (size_t i = 0; i < n; i++) {
        char pair[3] = {hex[2 * i], hex[2 * i + 1], 0};
        char *end;
        out[i] = (uint8_t)strtol(pair, &end, 16);
        if (*end) return false;
    }
    return true;
}

static bool ct_equal(const uint8_t *a, const uint8_t *b, size_t n)
{
    uint8_t d = 0;
    for (size_t i = 0; i < n; i++) d |= a[i] ^ b[i];
    return d == 0;
}

static void make_iv(uint64_t counter, uint8_t iv[12])
{
    memset(iv, 0, 4);
    for (int i = 0; i < 8; i++) iv[4 + i] = (uint8_t)(counter >> (56 - 8 * i));
}

// ------------------------------------------------------------------ session

class Session {
  public:
    explicit Session(WiFiClient &c) : c_(c) {}
    ~Session()
    {
        mbedtls_gcm_free(&tx_.gcm);
        mbedtls_gcm_free(&rx_.gcm);
    }

    // HS_SILENT = the client sent nothing usable (gave up, port scan): not an attack, not counted.
    // HS_BAD = malformed hello or a wrong key proof: counts towards the lockout.
    Handshake handshake()
    {
        uint8_t key[32];
        if (!vault_key(key)) {
            send_plain("{\"t\":\"error\",\"reason\":\"not paired\"}");
            return HS_NOT_PAIRED;
        }
        uint8_t buf[600], nc[16], nd[16], proof[32];
        size_t len;
        JsonDocument d;
        // 1. hello {t, v, n}
        if (!read_frame(c_, buf, len, 5000)) return HS_SILENT;
        if (len > 512 || deserializeJson(d, buf, len) || String(d["t"] | "") != "hello" || (d["v"] | 0) != 1 ||
            !from_hex(d["n"] | "", nc, 16)) {
            send_plain("{\"t\":\"error\",\"reason\":\"bad hello\"}");
            return HS_BAD;
        }
        // 2. challenge: our nonce + proof that we hold the key
        esp_fill_random(nd, 16);
        hmac(key, "SABRINA1 dev", nc, nd, proof);
        String ch = "{\"t\":\"challenge\",\"n\":\"" + to_hex(nd, 16) + "\",\"proof\":\"" + to_hex(proof, 32) +
                    "\",\"fw\":\"" FW_VERSION "\"}";
        if (!send_plain(ch)) return HS_SILENT;
        // 3. auth: the Mac's proof
        if (!read_frame(c_, buf, len, 5000)) return HS_SILENT;
        d.clear();
        uint8_t got[32], want[32];
        if (len > 512 || deserializeJson(d, buf, len) || String(d["t"] | "") != "auth" ||
            !from_hex(d["proof"] | "", got, 32))
            return HS_BAD;
        hmac(key, "SABRINA1 mac", nc, nd, want);
        if (!ct_equal(got, want, 32)) {
            memset(key, 0, sizeof(key));
            return HS_BAD;
        }
        // 4. session keys, one per direction
        uint8_t k_c2d[32], k_d2c[32];
        hmac(key, "SABRINA1 c2d", nc, nd, k_c2d);
        hmac(key, "SABRINA1 d2c", nc, nd, k_d2c);
        memset(key, 0, sizeof(key));
        mbedtls_gcm_init(&rx_.gcm);
        mbedtls_gcm_init(&tx_.gcm);
        bool ok = mbedtls_gcm_setkey(&rx_.gcm, MBEDTLS_CIPHER_ID_AES, k_c2d, 256) == 0 &&
                  mbedtls_gcm_setkey(&tx_.gcm, MBEDTLS_CIPHER_ID_AES, k_d2c, 256) == 0;
        memset(k_c2d, 0, 32);
        memset(k_d2c, 0, 32);
        rx_.counter = tx_.counter = 0;
        return ok ? HS_OK : HS_BAD;
    }


    bool send(uint8_t kind, const uint8_t *data, size_t n)
    {
        if (n + 17 > MAX_FRAME) return false;
        uint8_t iv[12];
        make_iv(tx_.counter++, iv);
        out_[0] = kind;
        if (mbedtls_gcm_crypt_and_tag(&tx_.gcm, MBEDTLS_GCM_ENCRYPT, n, iv, 12, &kind, 1, data, out_ + 1, 16,
                                      out_ + 1 + n) != 0)
            return false;
        return write_frame(c_, out_, n + 17);
    }

    bool send_json(const String &s) { return send(KIND_JSON, (const uint8_t *)s.c_str(), s.length()); }

    // Returns 1 = got a frame, 0 = nothing yet, -1 = the Mac closed the socket, -2 = bad or tampered frame.
    int poll(uint8_t &kind, uint8_t *plain, size_t &n)
    {
        if (c_.available() < 2) return c_.connected() ? 0 : -1;
        size_t len;
        if (!read_frame(c_, in_, len, 2000) || len < 17) return -2;
        kind = in_[0];
        n = len - 17;
        uint8_t iv[12];
        make_iv(rx_.counter++, iv);
        if (mbedtls_gcm_auth_decrypt(&rx_.gcm, n, iv, 12, &kind, 1, in_ + 1 + n, 16, in_ + 1, plain) != 0)
            return -2;  // tampered, replayed or out of order
        return 1;
    }

  private:
    bool send_plain(const String &s) { return write_frame(c_, (const uint8_t *)s.c_str(), s.length()); }
    WiFiClient &c_;
    Dir tx_{}, rx_{};
    uint8_t out_[MAX_FRAME], in_[MAX_FRAME];
};

// ------------------------------------------------------------------ messages from the Mac

static void handle_json(Session &s, const char *data, size_t n)
{
    JsonDocument d;
    if (deserializeJson(d, data, n) || !d["t"].is<const char *>()) return;
    String t = d["t"].as<const char *>();
    if (t == "ping") {
        if (d["epoch"].is<long long>()) {
            String err;
            net_set_time(d["epoch"].as<long long>(), "mac", err);
        }
        s.send_json("{\"t\":\"pong\"}");
    } else if (t == "config") {
        String patch, err;
        serializeJson(d["patch"], patch);
        bool ok = config_patch_json(patch, err, "mac");
        JsonDocument r;
        r["t"] = "config.result";
        r["id"] = d["id"] | 0;
        r["ok"] = ok;
        if (!ok) r["error"] = err;
        JsonDocument cfg;
        deserializeJson(cfg, config_json());
        r["config"] = cfg;
        String out;
        serializeJson(r, out);
        s.send_json(out);
    } else if (t == "status?") {
        s.send_json(status_json("status"));
    } else {
        // assist, card, approval, sessions, voice.ack, update...: the UI decides.
        ui_post(UI_CMD_MAC, String(data, n));
    }
}

// ------------------------------------------------------------------ voice

uint32_t voice_begin(const char *target)
{
    if (!s_active || s_voice != VOICE_IDLE) return 0;
    uint32_t id = esp_random() | 1;
    s_voice_id = id;
    outbox_push("{\"t\":\"voice.start\",\"id\":" + String(id) + ",\"rate\":16000,\"bits\":16,\"channels\":1,\"target\":\"" +
                String(target) + "\"}");
    if (!mic_start()) {
        outbox_push("{\"t\":\"voice.cancel\",\"id\":" + String(id) + ",\"reason\":\"mic\"}");
        return 0;
    }
    s_voice_started_ms = millis();
    s_voice = VOICE_STREAMING;
    return id;
}

void voice_finish(bool cancel)
{
    if (s_voice != VOICE_STREAMING) return;
    mic_stop();
    s_voice = cancel ? VOICE_CANCELLING : VOICE_ENDING;
}

// Hands-free: while linked and enabled, the mic runs continuously and goes to the Mac, which listens
// for "Hey Sabrina" locally. Push-to-talk (voice_begin) is not used in this mode.
static bool pump_stream(Session &s)
{
    Config c = config_snapshot();
    bool want = c.handsfree && c.mic && s_voice == VOICE_IDLE;
    if (want && !s_stream) {
        if (!mic_start()) return true;
        s_stream = true;
        ui_post(UI_CMD_NET_CHANGED);
    } else if (!want && s_stream) {
        mic_stop();
        s_stream = false;
        ui_post(UI_CMD_NET_CHANGED);
        return true;
    }
    if (!s_stream) return true;
    static uint8_t buf[1280];
    size_t n;
    while ((n = mic_read(buf, sizeof(buf), 0)) > 0)
        if (!s.send(KIND_STREAM, buf, n)) return false;
    return true;
}

static bool pump_voice(Session &s)
{
    static uint8_t buf[1280];  // 40 ms per frame
    uint8_t v = s_voice;
    if (v == VOICE_IDLE) return true;
    size_t n = mic_read(buf, sizeof(buf), 0);
    if (n && v != VOICE_CANCELLING && !s.send(KIND_AUDIO, buf, n)) return false;
    if (v != VOICE_STREAMING && !mic_capturing() && n == 0) {
        uint32_t ms = millis() - s_voice_started_ms;
        String id = String((uint32_t)s_voice_id);
        bool ok = v == VOICE_CANCELLING ? s.send_json("{\"t\":\"voice.cancel\",\"id\":" + id + "}")
                                        : s.send_json("{\"t\":\"voice.end\",\"id\":" + id + ",\"ms\":" + ms + "}");
        s_voice = VOICE_IDLE;
        return ok;
    }
    return true;
}

// ------------------------------------------------------------------ task

static void set_linked(bool on)
{
    state_update([&](NetState &st) {
        st.mac_linked = on;
        if (on) st.mac_seen_ms = millis();
    });
    s_active = on;
    ui_post(on ? UI_CMD_NET_CHANGED : UI_CMD_LINK_LOST);
}

// A second Mac (or a second companion) gets a clear "busy" instead of a hung or reset socket.
static void refuse_extra_clients(WiFiServer &server)
{
    while (server.hasClient()) {
        WiFiClient extra = server.accept();
        if (!extra) break;
        // Read (and discard) its hello first: closing a socket with unread data makes TCP send a reset,
        // and the Mac would then throw away our reply.
        uint32_t t0 = millis();
        while (millis() - t0 < 300 && !extra.available()) delay(5);
        while (extra.available()) extra.read();
        static const char BUSY[] = "{\"t\":\"error\",\"reason\":\"busy: another Mac session is active\"}";
        write_frame(extra, (const uint8_t *)BUSY, sizeof(BUSY) - 1);  // plain frame; no Session (8 KB) on this stack
        extra.flush();
        delay(30);
        extra.stop();
        log_w("link: refused a second connection (session already open)");
    }
}

static void run_session(WiFiClient &client, WiFiServer &server)
{
    client.setNoDelay(true);
    Session *s = new Session(client);  // ~8 KB of buffers: keep it off the task stack
    Handshake hs = s->handshake();
    if (hs != HS_OK) {
        delete s;
        if (hs == HS_BAD) {
            uint32_t now = millis();
            if (now - s_fail_window_ms > 60000) {
                s_fail_window_ms = now;
                s_fail_count = 0;
            }
            if (++s_fail_count >= 5) s_lockout_until_ms = now + 60000;
            state_update([](NetState &st) { st.link_failures++; });
            log_w("link: failed authentication from %s", client.remoteIP().toString().c_str());
        } else if (hs == HS_SILENT) {
            log_i("link: %s connected but didn't complete the handshake", client.remoteIP().toString().c_str());
        }
        return;
    }
    log_i("link: Mac connected from %s", client.remoteIP().toString().c_str());
    outbox_clear();
    s_drop = false;
    set_linked(true);
    s->send_json(status_json("hello"));
    uint32_t last_rx = millis(), last_status = millis();
    static uint8_t plain[MAX_FRAME];
    bool ok = true;
    const char *why = "send failed";
    while (ok && !s_drop) {
        refuse_extra_clients(server);
        uint8_t kind;
        size_t n;
        int r;
        while ((r = s->poll(kind, plain, n)) == 1) {
            last_rx = millis();
            state_update([](NetState &st) { st.mac_seen_ms = millis(); });
            if (kind == KIND_JSON) handle_json(*s, (const char *)plain, n);
        }
        if (r < 0) {
            why = r == -1 ? "Mac closed the connection" : "bad or tampered frame";
            break;
        }
        String msg;
        while (ok && outbox_take(&msg)) ok = s->send_json(msg);
        ok = ok && pump_voice(*s) && pump_stream(*s);
        if (millis() - last_status > STATUS_EVERY_MS) {
            last_status = millis();
            ok = ok && s->send_json(status_json("status"));
        }
        if (millis() - last_rx > IDLE_TIMEOUT_MS) {
            why = "Mac went quiet for 8 s";
            break;
        }
        delay(s_voice == VOICE_STREAMING || s_stream ? 5 : 15);
    }
    if (s_voice != VOICE_IDLE || s_stream) {
        mic_stop();
        s_voice = VOICE_IDLE;
        s_stream = false;
    }
    if (s_drop) why = "dropped on purpose (pairing changed)";
    s_last_close = why;
    delete s;
    client.stop();
    set_linked(false);
    log_i("link: session closed (%s)", why);
}

static void link_task(void *)
{
    WiFiServer server(LINK_PORT, 2);
    bool listening = false;
    for (;;) {
        if (WiFi.status() != WL_CONNECTED) {
            listening = false;
            delay(300);
            continue;
        }
        if (!listening) {
            server.begin();
            listening = true;
            log_i("link: listening on port %d", LINK_PORT);
        }
        WiFiClient client = server.accept();
        if (!client) {
            delay(50);
            continue;
        }
        if (millis() < s_lockout_until_ms || !vault_paired()) {
            client.stop();  // too many failed attempts, or nothing to authenticate against
            continue;
        }
        run_session(client, server);
    }
}

void link_init() { xTaskCreatePinnedToCore(link_task, "link", 8192, NULL, 4, NULL, 0); }

bool link_active() { return s_active; }

void link_drop() { s_drop = true; }

const char *link_last_close() { return s_last_close; }

bool link_streaming() { return s_stream; }
