#include "ui.h"
#include <ArduinoJson.h>
#include <math.h>
#include <time.h>
#include <vector>
#include "character.h"
#include "icons.h"
#include "theme.h"
#include "../app/app_state.h"
#include "../app/config.h"
#include "../app/link.h"
#include "../assets/sabrina_art.h"
#include "../board/display.h"
#include "../board/haptics.h"
#include "../board/input.h"
#include "../board/mic.h"

LV_FONT_DECLARE(font_light_30);
LV_FONT_DECLARE(font_light_56);
LV_FONT_DECLARE(font_icons_18);
LV_FONT_DECLARE(font_icons_30);

// ---------------------------------------------------------------- layout (360x360 round)
static const int CX = 180, CY = 150;      // Sabrina's centre
static const int TITLE_Y = 254, SUB_Y = 294, DOTS_Y = 344, STATUS_Y = 22;
static const uint32_t LISTEN_MAX_MS = 30000;

enum Page { PAGE_HOME, PAGE_MAC, PAGE_SESSIONS, PAGE_USAGE, PAGE_SETTINGS, PAGE_COUNT };
enum Assist { A_BOOT, A_IDLE, A_LISTEN, A_THINK, A_WORK, A_DONE, A_ERROR, A_UPDATE, A_LOOK };
enum Modal { M_NONE, M_RESULT, M_APPROVAL, M_PAIR };
enum SetRow { ROW_THEME, ROW_BRIGHT, ROW_HAPTICS, ROW_MOTION, ROW_MIC, ROW_HANDS, ROW_WIFI, ROW_MAC, ROW_ABOUT, ROW_COUNT };

struct CardItem { String title, value, unit, meta; };
struct Sess { String id, name, state, last, model; int ctx; };

// ---------------------------------------------------------------- state
static lv_obj_t *s_scr, *s_aura, *s_ring, *s_title, *s_sub, *s_status, *s_dots[PAGE_COUNT];
static lv_obj_t *s_st_wifi, *s_st_mac, *s_st_time, *s_st_power, *s_st_mic;
static Character s_char;
static Config s_cfg;
static NetState s_net;
static Theme s_theme;

static Page s_page = PAGE_HOME;
static Assist s_assist = A_BOOT;
static Modal s_modal = M_NONE;
static String s_title_text, s_detail_text, s_flash_text;
static int s_progress = -1;
static uint32_t s_assist_ms, s_flash_until, s_cancel_armed_until;
static float s_spin;
static const char *volatile s_screen_id = "boot";

// listening
static bool s_listening, s_listen_cancel;
static String s_listen_target;  // "" or "session:<id>" (dictating into a Claude Code session)
static uint32_t s_listen_ms;
static lv_point_t s_press_pt;
static int s_level_smooth;

// pages
static lv_obj_t *s_pg_sess, *s_sess_roller, *s_sess_state, *s_sess_last, *s_sess_empty, *s_sess_hint;
static std::vector<Sess> s_sessions;
static lv_obj_t *s_pg_set, *s_set_roller, *s_set_value, *s_set_hint;
static bool s_set_editing;
static uint32_t s_set_edit_ms;

// modals
static lv_obj_t *s_m_res, *s_res_header, *s_res_title, *s_res_value, *s_res_unit, *s_res_meta, *s_res_hint, *s_res_index;
static std::vector<CardItem> s_items;
static String s_res_text;
static int s_res_idx;
static uint32_t s_res_ms;
static lv_obj_t *s_m_appr, *s_appr_kicker, *s_appr_title, *s_appr_detail, *s_appr_btn[2], *s_appr_lbl[2];
static String s_appr_id, s_appr_session;  // s_appr_session set = local "stop session" confirm
static int s_appr_sel;
static bool s_appr_danger;
static uint32_t s_appr_ms;
static lv_obj_t *s_m_pair, *s_pair_code;
// MacBook page
static lv_obj_t *s_pg_mac, *s_mac_app, *s_mac_stat[3], *s_mac_roller, *s_mac_last;
static const char *MAC_ACTIONS[][3] = {  // label, tool, json args
    {"Open Chrome", "chrome_open", "{}"},       {"Volume up", "volume", "{\"level\":\"up\"}"},
    {"Volume down", "volume", "{\"level\":\"down\"}"}, {"Play / pause", "media_play_pause", "{}"},
    {"Open VS Code", "vscode_open", "{}"},       {"Sabrina project", "vscode_open", "{\"project\":\"Sabrina\"}"},
    {"System check", "system_info", "{}"}};
static const int MAC_ACTION_COUNT = sizeof(MAC_ACTIONS) / sizeof(MAC_ACTIONS[0]);
// Usage page
static lv_obj_t *s_pg_use, *s_use_ring, *s_use_big, *s_use_unit, *s_use_title, *s_use_l1, *s_use_l2;
static bool s_use_api_view;
static JsonDocument s_usage;
// speaking
static bool s_speaking;
static bool s_convo;        // hands-free conversation open: follow-ups need no wake word
static lv_obj_t *s_look_icon;
static String s_reply;
static uint32_t s_reply_ms;
static lv_obj_t *s_minis[2];

// ---------------------------------------------------------------- helpers

static void plain(lv_obj_t *o)
{
    lv_obj_remove_style_all(o);
    lv_obj_clear_flag(o, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_clear_flag(o, LV_OBJ_FLAG_SCROLLABLE);
}

static lv_obj_t *panel()
{
    lv_obj_t *p = lv_obj_create(s_scr);
    plain(p);
    lv_obj_set_size(p, 360, 360);
    lv_obj_set_style_bg_color(p, PAL.bg, 0);
    lv_obj_set_style_bg_opa(p, LV_OPA_COVER, 0);
    lv_obj_add_flag(p, LV_OBJ_FLAG_HIDDEN);
    return p;
}

static lv_obj_t *label(lv_obj_t *parent, const lv_font_t *font, lv_color_t color, int w, int y)
{
    lv_obj_t *l = lv_label_create(parent);
    lv_obj_set_style_text_font(l, font, 0);
    lv_obj_set_style_text_color(l, color, 0);
    lv_obj_set_style_text_align(l, LV_TEXT_ALIGN_CENTER, 0);
    lv_label_set_text(l, "");
    if (w > 0) {
        lv_obj_set_width(l, w);
        lv_label_set_long_mode(l, LV_LABEL_LONG_WRAP);
    }
    lv_obj_align(l, LV_ALIGN_TOP_MID, 0, y);
    return l;
}

// Caps a wrapped label at `lines` lines (ends with "...").
// (LVGL 8's DOT mode rewrites the text to fit the current height, so measure in WRAP mode first.)
static void clamp_lines(lv_obj_t *l, int lines)
{
    const lv_font_t *f = lv_obj_get_style_text_font(l, 0);
    lv_label_set_long_mode(l, LV_LABEL_LONG_WRAP);
    lv_obj_set_height(l, LV_SIZE_CONTENT);
    lv_obj_update_layout(l);
    int max_h = lines * lv_font_get_line_height(f) + (lines - 1) * lv_obj_get_style_text_line_space(l, 0);
    if (lv_obj_get_height(l) > max_h) {
        lv_obj_set_height(l, max_h);
        lv_label_set_long_mode(l, LV_LABEL_LONG_DOT);
    }
}

static void set_text(lv_obj_t *l, const String &s, int lines = 0)
{
    if (strcmp(lv_label_get_text(l), s.c_str()) != 0) lv_label_set_text(l, s.c_str());
    if (lines) clamp_lines(l, lines);
}

static void show(lv_obj_t *o, bool v)
{
    if (v) lv_obj_clear_flag(o, LV_OBJ_FLAG_HIDDEN);
    else lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN);
}

static void haptic(uint8_t effect)
{
    if (s_cfg.haptics) haptics_play(effect);
}

static void flash(const String &text, uint32_t ms = 2500)
{
    s_flash_text = text;
    s_flash_until = millis() + ms;
}

static void send_event(JsonDocument &d)
{
    String s;
    serializeJson(d, s);
    outbox_push(s);
}

static bool linked() { return s_net.mac_linked; }

// Milliseconds since `stamp`, signed: a stamp taken a moment after the caller's clock read gives a
// small negative number instead of wrapping around to ~49 days.
static int32_t age(uint32_t stamp) { return (int32_t)(millis() - stamp); }

// ---------------------------------------------------------------- aura (listening wave, thinking orbit)

static void aura_draw(lv_event_t *e)
{
    lv_draw_ctx_t *ctx = lv_event_get_draw_ctx(e);
    uint32_t now = lv_tick_get();
    float t = now / 1000.f;
    if ((s_assist == A_LISTEN || (s_convo && s_assist == A_IDLE && !s_speaking)) && s_page == PAGE_HOME && s_modal == M_NONE) {
        lv_draw_line_dsc_t ld;
        lv_draw_line_dsc_init(&ld);
        ld.color = s_listen_cancel ? PAL.dim : s_theme.accent;
        ld.width = 4;
        ld.round_start = ld.round_end = 1;
        const int N = 44;
        const float r0 = 80;
        float lvl = s_level_smooth / 100.f;
        for (int i = 0; i < N; i++) {
            float a = i * 2 * (float)M_PI / N - (float)M_PI / 2;
            float wob = 0.5f + 0.5f * sinf(t * 7.1f + i * 1.7f) * sinf(t * 3.3f + i * 0.9f);
            float len = 3 + lvl * (6 + 26 * wob);
            ld.opa = (lv_opa_t)(140 + 115 * lvl);
            lv_point_t p1 = {(lv_coord_t)(CX + r0 * cosf(a)), (lv_coord_t)(CY + r0 * sinf(a))};
            lv_point_t p2 = {(lv_coord_t)(CX + (r0 + len) * cosf(a)), (lv_coord_t)(CY + (r0 + len) * sinf(a))};
            lv_draw_line(ctx, &ld, &p1, &p2);
        }
    } else if ((s_assist == A_THINK || s_assist == A_WORK || s_assist == A_UPDATE || s_assist == A_LOOK) && s_page == PAGE_HOME &&
               s_modal == M_NONE) {
        lv_draw_rect_dsc_t rd;
        lv_draw_rect_dsc_init(&rd);
        rd.radius = LV_RADIUS_CIRCLE;
        float speed = s_assist == A_THINK ? 3.2f : 1.6f;
        for (int i = 0; i < 3; i++) {
            float a = t * speed - i * 0.42f;
            int d = 10 - i * 2;
            int x = CX + (int)(92 * cosf(a)), y = CY + (int)(92 * sinf(a));
            rd.bg_color = i == 0 ? s_theme.accent : s_theme.accent2;
            rd.bg_opa = (lv_opa_t)(255 - i * 70);
            lv_area_t area = {(lv_coord_t)(x - d / 2), (lv_coord_t)(y - d / 2), (lv_coord_t)(x + d / 2), (lv_coord_t)(y + d / 2)};
            lv_draw_rect(ctx, &rd, &area);
        }
    }
}

static void aura_invalidate()
{
    lv_area_t a = {CX - 128, CY - 128, CX + 128, CY + 128};
    lv_obj_invalidate_area(s_aura, &a);
}

// ---------------------------------------------------------------- status arc + clock

static void refresh_status()
{
    lv_obj_set_style_text_color(s_st_wifi, s_net.wifi_connected ? PAL.text : s_net.wifi_configured ? PAL.warn : PAL.dim, 0);
    lv_label_set_text(s_st_mac, s_net.paired ? ICON_MAC : ICON_UNLINK);
    lv_obj_set_style_text_color(s_st_mac, s_net.mac_linked ? s_theme.accent : PAL.dim, 0);
    bool live = s_listening || link_streaming();  // the mic is running: always show it
    show(s_st_mic, !s_cfg.mic || live);
    lv_label_set_text(s_st_mic, s_cfg.mic ? ICON_MIC : ICON_MIC_OFF);
    lv_obj_set_style_text_color(s_st_mic, !s_cfg.mic ? PAL.warn : (s_listening || s_assist == A_LISTEN) ? s_theme.accent : PAL.muted, 0);
    char buf[16] = "--:--";
    if (s_net.time_valid) {
        time_t now = time(nullptr);
        struct tm tm;
        localtime_r(&now, &tm);
        if (s_cfg.clock_24h) strftime(buf, sizeof(buf), "%H:%M", &tm);
        else {
            strftime(buf, sizeof(buf), "%I:%M %p", &tm);
            if (buf[0] == '0') memmove(buf, buf + 1, strlen(buf));
        }
    }
    set_text(s_st_time, buf);
}

// ---------------------------------------------------------------- stage (Home)

static const char *assist_id()
{
    switch (s_assist) {
    case A_BOOT: return "boot";
    case A_LISTEN: return "listening";
    case A_THINK: return "thinking";
    case A_WORK: return "working";
    case A_DONE: return "done";
    case A_ERROR: return "error";
    case A_UPDATE: return "updating";
    case A_LOOK: return "looking";
    default: return linked() ? "idle" : "offline";
    }
}

static void update_screen_id()
{
    if (s_modal == M_RESULT) s_screen_id = "result";
    else if (s_modal == M_APPROVAL) s_screen_id = "approval";
    else if (s_modal == M_PAIR) s_screen_id = "pairing";
    else if (s_page == PAGE_SESSIONS) s_screen_id = "sessions";
    else if (s_page == PAGE_SETTINGS) s_screen_id = "settings";
    else s_screen_id = assist_id();
}

// Offline reason for the idle screen: (title, hint), or false when everything is connected.
static bool offline_reason(String &title, String &hint)
{
    if (!s_net.wifi_configured) { title = "Let's get set up"; hint = "Run ./sabrina setup on your Mac"; }
    else if (!s_net.wifi_connected) { title = "Wi-Fi offline"; hint = "Joining " + s_net.ssid + "..."; }
    else if (!s_net.paired) { title = "Not paired"; hint = "Run ./sabrina setup on your Mac"; }
    else if (!s_net.mac_linked) { title = "Mac offline"; hint = "Start Sabrina on your Mac"; }
    else return false;
    return true;
}

static void render_stage()
{
    String title = s_title_text, sub = s_detail_text;
    Mood mood = Mood::Idle;
    switch (s_assist) {
    case A_BOOT: title = "Sabrina"; sub = "Waking up..."; mood = Mood::Sleepy; break;
    case A_IDLE: {
        String t, h;
        if (offline_reason(t, h)) { title = t; sub = h; mood = Mood::Sleepy; }
        else if (s_convo) { title = "I'm listening"; sub = "Just keep talking"; mood = Mood::Listening; }
        else { title = "Hey, " + s_cfg.name;
               sub = !s_cfg.mic ? "Mic is off - see Settings" : link_streaming() ? "Say \"Hey Sabrina\"" : "Hold to talk"; }
        break;
    }
    case A_LISTEN:
        if (s_listening) {  // push-to-talk
            title = "Listening";
            sub = s_listen_cancel ? "Release to cancel" : s_listen_target.length() ? "Release to send to Claude Code" : "Release to send";
        } else {            // hands-free, driven by the Mac
            if (!title.length()) title = "Listening";
            if (!sub.length()) sub = "Go ahead";
        }
        mood = Mood::Listening;
        break;
    case A_LOOK: if (!title.length()) title = "Looking at your Mac"; mood = Mood::Thinking; break;
    case A_THINK: if (!title.length()) title = "Thinking"; if (!sub.length()) sub = "One moment"; mood = Mood::Thinking; break;
    case A_WORK: if (!title.length()) title = "Working"; mood = Mood::Working; break;
    case A_DONE: if (!title.length()) title = "Done"; mood = Mood::Happy; break;
    case A_ERROR: if (!title.length()) title = "Something went wrong"; if (!sub.length()) sub = "Tap to dismiss"; mood = Mood::Error; break;
    case A_UPDATE: if (!title.length()) title = "Updating"; mood = Mood::Working; break;
    }
    if (s_speaking && (s_assist == A_IDLE || s_assist == A_DONE) && linked()) {
        mood = Mood::Speaking;
        if (s_reply.length()) sub = s_reply;
    }
    if (s_flash_until && millis() < s_flash_until) sub = s_flash_text;
    lv_point_t sz;
    lv_txt_get_size(&sz, title.c_str(), &font_light_30, 0, 0, LV_COORD_MAX, LV_TEXT_FLAG_NONE);
    lv_obj_set_style_text_font(s_title, sz.x > 286 ? &lv_font_montserrat_24 : &font_light_30, 0);
    set_text(s_title, title, 1);
    set_text(s_sub, sub, 2);
    s_char.set_mood(mood);
    show(s_look_icon, s_assist == A_LOOK && s_page == PAGE_HOME && s_modal == M_NONE);
    bool ring = s_assist == A_WORK || s_assist == A_UPDATE;
    show(s_ring, ring && s_page == PAGE_HOME && s_modal == M_NONE);
    if (ring && s_progress >= 0) {
        lv_arc_set_rotation(s_ring, 270);
        lv_arc_set_angles(s_ring, 0, (uint16_t)LV_MAX(2, s_progress * 360 / 100));
    }
    update_screen_id();
}

static void set_assist(Assist a, const String &title = "", const String &detail = "", int progress = -1)
{
    if (a != s_assist) s_assist_ms = millis();
    s_assist = a;
    s_title_text = title;
    s_detail_text = detail;
    s_progress = progress;
    s_cancel_armed_until = 0;
    s_flash_until = 0;
    render_stage();
    aura_invalidate();
}

// ---------------------------------------------------------------- pages

static void set_dots()
{
    for (int i = 0; i < PAGE_COUNT; i++) {
        bool on = i == s_page;
        lv_obj_set_width(s_dots[i], on ? 16 : 6);
        lv_obj_set_style_bg_color(s_dots[i], on ? s_theme.accent : PAL.dim, 0);
        lv_obj_align(s_dots[i], LV_ALIGN_TOP_MID, (i * 2 - (PAGE_COUNT - 1)) * 7 + (i > s_page ? 5 : i < s_page ? -5 : 0), DOTS_Y);
    }
}

static const char *state_label(const String &st, lv_color_t &c)
{
    if (st == "running") { c = s_theme.accent; return "Working"; }
    if (st == "awaiting_approval") { c = PAL.warn; return "Needs your OK"; }
    if (st == "idle") { c = PAL.muted; return "Idle"; }
    if (st == "done") { c = PAL.ok; return "Done"; }
    if (st == "stopped") { c = PAL.dim; return "Stopped"; }
    if (st == "error") { c = PAL.danger; return "Error"; }
    c = PAL.muted;
    return "Starting";
}

static void render_sessions()
{
    bool any = linked();
    show(s_sess_roller, any);
    show(s_sess_state, any);
    show(s_sess_last, any);
    show(s_sess_empty, !any);
    if (!any) {
        set_text(s_sess_empty, linked() ? "No Claude sessions yet" : "Mac offline");
        set_text(s_sess_hint, linked() ? "Hold on Home and say\n\"start a Claude session\"" : "Sessions run on your Mac");
        return;
    }
    String opts;
    for (size_t i = 0; i < s_sessions.size(); i++) {
        if (i) opts += "\n";
        opts += s_sessions[i].name;
    }
    opts += "\n+ New session";
    if (opts != lv_roller_get_options(s_sess_roller)) lv_roller_set_options(s_sess_roller, opts.c_str(), LV_ROLLER_MODE_NORMAL);
    int idx = lv_roller_get_selected(s_sess_roller);
    if (idx >= (int)s_sessions.size()) {
        set_text(s_sess_state, "New Claude Code session");
        lv_obj_set_style_text_color(s_sess_state, s_theme.accent, 0);
        set_text(s_sess_last, "In ~/Projects/Sabrina", 1);
        set_text(s_sess_hint, "Tap to start one");
        return;
    }
    const Sess &s = s_sessions[idx];
    lv_color_t c;
    const char *st = state_label(s.state, c);
    String extra = s.model.length() ? "  " LV_SYMBOL_BULLET "  " + s.model : "";
    if (s.ctx >= 0) extra += "  " LV_SYMBOL_BULLET "  " + String(s.ctx) + "% ctx";
    set_text(s_sess_state, String(LV_SYMBOL_BULLET " ") + st + extra, 1);
    lv_obj_set_style_text_color(s_sess_state, c, 0);
    set_text(s_sess_last, s.last, 2);
    set_text(s_sess_hint, s.state == "running" || s.state == "awaiting_approval" ? "Tap to stop  " LV_SYMBOL_BULLET "  hold to dictate"
                                                                                  : "Hold to dictate a prompt");
}

static String setting_value(int row, bool editing)
{
    String v;
    switch (row) {
    case ROW_THEME: v = theme_get(s_cfg.theme.c_str()).label; break;
    case ROW_BRIGHT: v = String(s_cfg.brightness) + "%"; break;
    case ROW_HAPTICS: v = s_cfg.haptics ? "On" : "Off"; break;
    case ROW_MOTION: v = s_cfg.reduce_motion ? "Reduced" : "Full"; break;
    case ROW_MIC: v = s_cfg.mic ? "On" : "Off"; break;
    case ROW_HANDS: v = s_cfg.handsfree ? "On" : "Off"; break;
    case ROW_WIFI: v = s_net.wifi_configured ? s_net.ssid : "Not set up"; break;
    case ROW_MAC: v = s_net.paired ? s_net.mac_name : "Not paired"; break;
    case ROW_ABOUT: v = "Sabrina " FW_VERSION; break;
    }
    return editing ? String(LV_SYMBOL_LEFT "  ") + v + "  " LV_SYMBOL_RIGHT : v;
}

static String setting_hint(int row)
{
    if (s_set_editing) return "Turn to change, tap when done";
    switch (row) {
    case ROW_WIFI:
        if (s_net.wifi_connected) return "Connected " LV_SYMBOL_BULLET " " + s_net.ip;
        return s_net.wifi_configured ? "Not connected yet" : "Set up from your Mac";
    case ROW_MAC:
        if (s_net.mac_linked) return "Connected and encrypted";
        return s_net.paired ? "Waiting for the companion" : "Pair from your Mac";
    case ROW_ABOUT: return "Built " __DATE__;
    default: return "Tap to change";
    }
}

static void render_settings()
{
    int row = lv_roller_get_selected(s_set_roller);
    set_text(s_set_value, setting_value(row, s_set_editing), 1);
    lv_obj_set_style_text_color(s_set_value, s_set_editing ? s_theme.accent : PAL.text, 0);
    set_text(s_set_hint, setting_hint(row), 1);
}

static void render_mac()
{
    JsonVariant st = s_usage["mac"];
    set_text(s_mac_app, st.isNull() ? (linked() ? "Checking..." : "Mac offline") : String(st["app"] | "Desktop"), 1);
    char b[24];
    const char *lbl[3] = {"Battery", "CPU", "RAM"};
    int val[3] = {st["battery"] | -1, st["cpu"] | -1, st["mem"] | -1};
    for (int i = 0; i < 3; i++) {
        if (val[i] < 0) snprintf(b, sizeof(b), "--\n%s", lbl[i]);
        else snprintf(b, sizeof(b), "%d%%\n%s", val[i], lbl[i]);
        set_text(s_mac_stat[i], b);
    }
    JsonVariant last = s_usage["mac_recent"][0];
    set_text(s_mac_last, last.isNull() ? "Tap to run" : String((last["ok"] | false) ? LV_SYMBOL_OK " " : LV_SYMBOL_CLOSE " ") +
                                                         String(last["title"] | "") + "  " + String(last["ts"] | ""), 1);
}

static void render_usage()
{
    JsonVariant u = s_usage["usage"];
    JsonVariant ses = u["session"];
    bool api = s_use_api_view || ses.isNull();
    if (u.isNull()) {
        set_text(s_use_big, "--");
        set_text(s_use_unit, "");
        set_text(s_use_title, linked() ? "Loading usage" : "Mac offline");
        set_text(s_use_l1, "");
        set_text(s_use_l2, "");
        lv_arc_set_value(s_use_ring, 0);
        return;
    }
    if (api) {
        float month = u["api_month"] | 0.0f, limit = u["api_limit"] | 0.0f;
        int pct = limit > 0 ? (int)lrintf(100 * month / limit) : 0;
        lv_arc_set_value(s_use_ring, LV_CLAMP(0, pct, 100));
        char b[24];
        snprintf(b, sizeof(b), "$%.2f", month);
        set_text(s_use_big, b);
        set_text(s_use_unit, "API this month");
        snprintf(b, sizeof(b), "of $%.0f limit", limit);
        set_text(s_use_title, b);
        String l1 = "Today $" + String(u["api_today"] | 0.0f, 2) + "  " LV_SYMBOL_BULLET "  " + String(u["api_calls"] | 0) + " calls";
        set_text(s_use_l1, l1);
        set_text(s_use_l2, "Plan usage: unavailable");
    } else {
        int pct = ses["context_pct"].isNull() ? -1 : (int)lrintf(ses["context_pct"].as<float>());
        lv_arc_set_value(s_use_ring, pct < 0 ? 0 : LV_CLAMP(0, pct, 100));
        set_text(s_use_big, pct < 0 ? "--" : String(pct) + "%");
        set_text(s_use_unit, "context");
        set_text(s_use_title, String(ses["name"] | "") , 1);
        long tin = ses["tokens_in"] | 0L, tout = ses["tokens_out"] | 0L;
        char b[48];
        snprintf(b, sizeof(b), "%ldk in  " LV_SYMBOL_BULLET "  %ldk out", tin / 1000, tout / 1000);
        set_text(s_use_l1, b);
        set_text(s_use_l2, String(ses["model"] | "") + "  " LV_SYMBOL_BULLET "  est. $" + String(ses["cost"] | 0.0f, 2), 1);
    }
}

static void show_page(Page p)
{
    if (s_listening) return;
    if (p != s_page) haptic(HAPTIC_TICK_LIGHT);
    s_page = p;
    s_set_editing = false;
    bool home = p == PAGE_HOME;
    s_char.set_visible(home && s_modal == M_NONE);
    show(s_title, home);
    show(s_sub, home);
    show(s_pg_sess, p == PAGE_SESSIONS);
    show(s_pg_set, p == PAGE_SETTINGS);
    show(s_pg_mac, p == PAGE_MAC);
    show(s_pg_use, p == PAGE_USAGE);
    if (p == PAGE_MAC) render_mac();
    if (p == PAGE_USAGE) render_usage();
    if (p == PAGE_SESSIONS) {
        render_sessions();
        if (linked()) outbox_push("{\"t\":\"sessions.refresh\"}");
    }
    if (p == PAGE_SETTINGS) render_settings();
    set_dots();
    render_stage();
}

// ---------------------------------------------------------------- modals

static void render_result()
{
    bool items = !s_items.empty();
    show(s_res_value, items);
    show(s_res_unit, items);
    show(s_res_index, items && s_items.size() > 1);
    if (items) {
        const CardItem &it = s_items[s_res_idx];
        lv_obj_set_style_text_font(s_res_title, &lv_font_montserrat_24, 0);
        set_text(s_res_title, it.title, 2);
        set_text(s_res_value, it.value);
        set_text(s_res_unit, it.unit);
        lv_obj_align_to(s_res_unit, s_res_value, LV_ALIGN_OUT_RIGHT_BOTTOM, 6, -12);
        set_text(s_res_meta, it.meta, 2);
        set_text(s_res_index, String(s_res_idx + 1) + " / " + s_items.size());
        set_text(s_res_hint, "Tap to open on your Mac");
    } else {
        lv_obj_set_style_text_font(s_res_title, &lv_font_montserrat_20, 0);
        set_text(s_res_title, s_res_text, 6);
        set_text(s_res_meta, "");
        set_text(s_res_hint, "Turn or swipe down to close");
    }
}

static void open_modal(Modal m)
{
    s_modal = m;
    show(s_m_res, m == M_RESULT);
    show(s_m_appr, m == M_APPROVAL);
    show(s_m_pair, m == M_PAIR);
    s_char.set_visible(m == M_NONE && s_page == PAGE_HOME);
    show(s_status, m == M_NONE);  // cards carry their own header (the small orb)
    show(s_dots[0], m == M_NONE);
    show(s_dots[1], m == M_NONE);
    show(s_dots[2], m == M_NONE);
    render_stage();
}

static void close_modal() { open_modal(M_NONE); }

static void render_approval()
{
    for (int i = 0; i < 2; i++) {
        bool sel = s_appr_sel == i;
        lv_color_t on = (i == 1 && s_appr_danger) ? PAL.danger : s_theme.accent;
        lv_obj_set_style_bg_color(s_appr_btn[i], sel ? on : PAL.surface, 0);
        lv_obj_set_style_border_color(s_appr_btn[i], sel ? on : PAL.line, 0);
        lv_obj_set_style_text_color(s_appr_lbl[i], sel ? PAL.bg : PAL.text, 0);
    }
}

static void answer_approval(bool approve)
{
    if (s_appr_session.length()) {
        if (approve) {
            JsonDocument d;
            d["t"] = "session.stop";
            d["id"] = s_appr_session;
            send_event(d);
            flash("Stopping...");
        }
    } else {
        JsonDocument d;
        d["t"] = "approval.response";
        d["id"] = s_appr_id;
        d["approve"] = approve;
        d["via"] = "device";
        send_event(d);
        set_assist(A_WORK, approve ? "Approved" : "Denied", approve ? "Carrying on..." : "Nothing was done");
    }
    haptic(approve ? HAPTIC_CLICK : HAPTIC_SOFT_BUMP);
    s_appr_id = "";
    s_appr_session = "";
    close_modal();
}

static void show_approval(const String &id, const String &kicker, const String &title, const String &detail,
                          const String &yes, const String &no, bool danger)
{
    s_appr_id = id;
    s_appr_sel = 0;  // deny is the default; approving takes a deliberate turn or tap
    s_appr_danger = danger;
    s_appr_ms = millis();
    set_text(s_appr_kicker, kicker);
    set_text(s_appr_title, title, 2);
    set_text(s_appr_detail, detail, 4);
    set_text(s_appr_lbl[0], no.length() ? no : "Deny");
    set_text(s_appr_lbl[1], yes.length() ? yes : "Approve");
    render_approval();
    if (s_page != PAGE_HOME) show_page(PAGE_HOME);
    open_modal(M_APPROVAL);
    haptic(HAPTIC_DOUBLE_CLICK);
}

static void appr_btn_cb(lv_event_t *e)
{
    int i = (int)(intptr_t)lv_event_get_user_data(e);
    s_appr_sel = i;
    render_approval();
    answer_approval(i == 1);
}

// ---------------------------------------------------------------- push-to-talk

static void listen_start(const char *target = "")
{
    String t, h;
    if (!s_cfg.mic) {
        set_assist(A_ERROR, "Mic is off", "Turn it on in Settings");
        haptic(HAPTIC_DOUBLE_CLICK);
        return;
    }
    if (offline_reason(t, h)) {
        set_assist(A_ERROR, t, h);
        haptic(HAPTIC_DOUBLE_CLICK);
        return;
    }
    if (link_streaming()) {  // hands-free mode: the mic is already streaming; just wake her up
        outbox_push(String("{\"t\":\"wake\",\"via\":\"touch\",\"target\":\"") + target + "\"}");
        set_assist(A_LISTEN, "Listening", "Go ahead");
        haptic(HAPTIC_TICK_STRONG);
        return;
    }
    if (s_assist == A_THINK || s_assist == A_WORK) outbox_push("{\"t\":\"request.cancel\"}");  // barge in
    s_listen_target = target;
    if (!voice_begin(target)) {
        set_assist(A_ERROR, "Microphone unavailable", "Try again in a moment");
        return;
    }
    if (s_modal == M_RESULT) close_modal();
    s_listening = true;
    s_listen_cancel = false;
    s_listen_ms = millis();
    s_level_smooth = 0;
    set_assist(A_LISTEN);
    haptic(HAPTIC_TICK_STRONG);
}

static void listen_finish()
{
    if (!s_listening) return;
    s_listening = false;
    bool cancel = s_listen_cancel || millis() - s_listen_ms < 350;
    voice_finish(cancel);
    if (cancel) {
        set_assist(A_IDLE);
        flash("Cancelled");
        haptic(HAPTIC_SOFT_BUMP);
    } else {
        set_assist(A_THINK, "Thinking", "Sending to your Mac...");
        haptic(HAPTIC_CLICK);
    }
}

// ---------------------------------------------------------------- messages from the Mac

static Assist parse_assist(const String &s)
{
    if (s == "thinking") return A_THINK;
    if (s == "working") return A_WORK;
    if (s == "done") return A_DONE;
    if (s == "error") return A_ERROR;
    if (s == "updating") return A_UPDATE;
    if (s == "listening") return A_LISTEN;
    if (s == "looking") return A_LOOK;
    return A_IDLE;
}

static void handle_mac(const String &json)
{
    JsonDocument d;
    if (deserializeJson(d, json)) return;
    String t = d["t"] | "";
    if (t == "assist") {
        if (s_listening) return;  // never yank the screen away mid-sentence
        Assist a = parse_assist(d["state"] | "idle");
        set_assist(a, d["title"] | "", d["detail"] | "", d["progress"] | -1);
        if (a == A_DONE) haptic(HAPTIC_SOFT_BUMP);
        if (a == A_ERROR) haptic(HAPTIC_DOUBLE_CLICK);
    } else if (t == "voice.ack") {
        String text = d["text"] | "";
        if (s_assist == A_THINK) {
            s_detail_text = text.length() ? "\"" + text + "\"" : "I didn't catch that";
            render_stage();
        }
    } else if (t == "card") {
        s_items.clear();
        for (JsonObject it : d["items"].as<JsonArray>()) {
            if (s_items.size() >= 5) break;
            s_items.push_back({it["title"] | "", it["value"] | "", it["unit"] | "", it["meta"] | ""});
        }
        s_res_text = d["text"] | "";
        set_text(s_res_header, d["header"] | "");
        s_res_idx = 0;
        s_res_ms = millis();
        render_result();
        if (s_page != PAGE_HOME) show_page(PAGE_HOME);
        set_assist(A_IDLE);
        open_modal(M_RESULT);
        haptic(HAPTIC_SOFT_BUMP);
    } else if (t == "approval") {
        show_approval(d["id"] | "", d["kicker"] | "Needs your OK", d["title"] | "Approve this?", d["detail"] | "",
                      d["approve"] | "", d["deny"] | "", d["danger"] | false);
    } else if (t == "approval.close") {
        if (s_modal == M_APPROVAL && s_appr_id == String(d["id"] | "")) close_modal();
    } else if (t == "sessions") {
        s_sessions.clear();
        for (JsonObject it : d["items"].as<JsonArray>()) {
            if (s_sessions.size() >= 8) break;
            s_sessions.push_back({it["id"] | "", it["name"] | "", it["state"] | "", it["last"] | "", it["model"] | "",
                                  it["ctx"].isNull() ? -1 : (int)lrintf(it["ctx"].as<float>())});
        }
        if (s_page == PAGE_SESSIONS) render_sessions();
    } else if (t == "mac.status") {
        s_usage["mac"] = d;
        if (s_page == PAGE_MAC) render_mac();
    } else if (t == "mac.recent") {
        s_usage["mac_recent"] = d["items"];
        if (s_page == PAGE_MAC) render_mac();
    } else if (t == "usage") {
        s_usage["usage"] = d;
        if (s_page == PAGE_USAGE) render_usage();
    } else if (t == "convo") {
        s_convo = d["on"] | false;
        render_stage();
    } else if (t == "speaking") {
        s_speaking = d["on"] | false;
        if (!s_speaking && millis() - s_reply_ms > 1500) s_reply = "";
        render_stage();
    } else if (t == "reply") {
        s_reply = d["text"] | "";
        s_reply_ms = millis();
        render_stage();
    } else if (t == "toast") {
        flash(d["text"] | "", 3000);
        render_stage();
    } else if (t == "page") {
        String p = d["page"] | "home";
        if (s_modal != M_NONE && s_modal != M_PAIR) close_modal();
        show_page(p == "sessions" || p == "claude" ? PAGE_SESSIONS : p == "settings" ? PAGE_SETTINGS : p == "mac" ? PAGE_MAC
                  : p == "usage" ? PAGE_USAGE : PAGE_HOME);
    }
}

// ---------------------------------------------------------------- input

static void knob_step(int dir)
{
    if (s_listening) return;
    if (s_modal == M_APPROVAL) {
        s_appr_sel = dir > 0 ? 1 : 0;
        render_approval();
        haptic(HAPTIC_TICK_LIGHT);
        return;
    }
    if (s_modal == M_RESULT) {
        s_res_ms = millis();
        int n = s_items.size();
        if (n == 0 || s_res_idx + dir < 0 || s_res_idx + dir >= n) {
            close_modal();
        } else {
            s_res_idx += dir;
            render_result();
        }
        haptic(HAPTIC_TICK_LIGHT);
        return;
    }
    if (s_modal == M_PAIR) return;
    if (s_page == PAGE_SETTINGS && s_set_editing) {
        s_set_edit_ms = millis();
        int row = lv_roller_get_selected(s_set_roller);
        JsonDocument p;
        switch (row) {
        case ROW_THEME: p["theme"] = theme_at(theme_index(s_cfg.theme.c_str()) + dir).name; break;
        case ROW_BRIGHT: p["brightness"] = LV_CLAMP(5, (int)s_cfg.brightness + dir * 5, 100); break;
        case ROW_HAPTICS: p["haptics"] = !s_cfg.haptics; break;
        case ROW_MOTION: p["reduce_motion"] = !s_cfg.reduce_motion; break;
        case ROW_MIC: p["mic"] = !s_cfg.mic; break;
        case ROW_HANDS: p["handsfree"] = !s_cfg.handsfree; break;
        }
        String js, err;
        serializeJson(p, js);
        config_patch_json(js, err, "ui");
        haptic(HAPTIC_TICK_LIGHT);
        return;
    }
    lv_obj_t *roller = s_page == PAGE_SETTINGS ? s_set_roller : (s_page == PAGE_SESSIONS && linked()) ? s_sess_roller
                       : s_page == PAGE_MAC ? s_mac_roller : nullptr;
    if (roller) {
        int idx = lv_roller_get_selected(roller) + dir;
        if (idx >= 0 && idx < (int)lv_roller_get_option_cnt(roller)) {
            lv_roller_set_selected(roller, idx, LV_ANIM_ON);
            if (s_page == PAGE_SETTINGS) render_settings();
            else if (s_page == PAGE_SESSIONS) render_sessions();
            haptic(HAPTIC_TICK_LIGHT);
            return;
        }
    }
    show_page((Page)((s_page + dir + PAGE_COUNT) % PAGE_COUNT));
}

static void on_tap()
{
    if (s_modal == M_APPROVAL) {
        answer_approval(s_appr_sel == 1);
        return;
    }
    if (s_modal == M_RESULT) {
        s_res_ms = millis();
        if (s_items.empty()) {
            close_modal();
            return;
        }
        JsonDocument d;
        d["t"] = "result.open";
        d["index"] = s_res_idx;
        send_event(d);
        set_text(s_res_hint, "Opening on your Mac...");
        haptic(HAPTIC_CLICK);
        return;
    }
    if (s_modal == M_PAIR) return;
    if (s_page == PAGE_SETTINGS) {
        int row = lv_roller_get_selected(s_set_roller);
        if (row <= ROW_HANDS) {
            s_set_editing = !s_set_editing;
            s_set_edit_ms = millis();
            haptic(HAPTIC_CLICK);
            render_settings();
        }
        return;
    }
    if (s_page == PAGE_MAC) {
        if (!linked()) return;
        int i = lv_roller_get_selected(s_mac_roller);
        outbox_push(String("{\"t\":\"mac.run\",\"tool\":\"") + MAC_ACTIONS[i][1] + "\",\"args\":" + MAC_ACTIONS[i][2] + "}");
        set_text(s_mac_last, String("Running: ") + MAC_ACTIONS[i][0], 1);
        haptic(HAPTIC_CLICK);
        return;
    }
    if (s_page == PAGE_USAGE) {
        s_use_api_view = !s_use_api_view;
        render_usage();
        haptic(HAPTIC_TICK_LIGHT);
        return;
    }
    if (s_page == PAGE_SESSIONS) {
        if (!linked()) return;
        if ((int)lv_roller_get_selected(s_sess_roller) >= (int)s_sessions.size()) {
            outbox_push("{\"t\":\"session.new\"}");
            set_text(s_sess_hint, "Starting...");
            haptic(HAPTIC_CLICK);
            return;
        }
        const Sess &s = s_sessions[lv_roller_get_selected(s_sess_roller)];
        if (s.state == "running" || s.state == "awaiting_approval") {
            show_approval("", "Claude Code", "Stop \"" + s.name + "\"?", "Interrupts only this session. Its history is kept.",
                          "Stop", "Keep", true);
            s_appr_session = s.id;
        }
        return;
    }
    // Home
    switch (s_assist) {
    case A_ERROR:
    case A_DONE: set_assist(A_IDLE); break;
    case A_THINK:
    case A_WORK:
        if (millis() < s_cancel_armed_until) {
            outbox_push("{\"t\":\"request.cancel\"}");
            set_assist(A_IDLE);
            flash("Cancelled");
            haptic(HAPTIC_SOFT_BUMP);
        } else {
            s_cancel_armed_until = millis() + 3000;
            flash("Tap again to cancel", 3000);
            render_stage();
        }
        break;
    default:
        flash(linked() ? "Press and hold to talk" : s_detail_text, 2000);
        render_stage();
        break;
    }
}

static void screen_event(lv_event_t *e)
{
    lv_event_code_t code = lv_event_get_code(e);
    lv_indev_t *indev = lv_indev_get_act();
    if (code == LV_EVENT_PRESSED) {
        if (indev) lv_indev_get_point(indev, &s_press_pt);
    } else if (code == LV_EVENT_PRESSING) {
        if (s_listening && indev) {
            lv_point_t p;
            lv_indev_get_point(indev, &p);
            bool away = abs(p.x - s_press_pt.x) + abs(p.y - s_press_pt.y) > 80;
            if (away != s_listen_cancel) {
                s_listen_cancel = away;
                haptic(HAPTIC_TICK_LIGHT);
                render_stage();
            }
        }
    } else if (code == LV_EVENT_LONG_PRESSED) {
        if (s_modal == M_NONE && s_page == PAGE_HOME) listen_start();
        else if (s_modal == M_RESULT) listen_start();
        else if (s_modal == M_NONE && s_page == PAGE_SESSIONS && linked() &&
                 (int)lv_roller_get_selected(s_sess_roller) < (int)s_sessions.size()) {
            String target = "session:" + s_sessions[lv_roller_get_selected(s_sess_roller)].id;
            show_page(PAGE_HOME);
            listen_start(target.c_str());
        } else if (s_modal == M_NONE && !s_set_editing) show_page(PAGE_HOME);
    } else if (code == LV_EVENT_RELEASED || code == LV_EVENT_PRESS_LOST) {
        listen_finish();
    } else if (code == LV_EVENT_SHORT_CLICKED) {
        on_tap();
    } else if (code == LV_EVENT_GESTURE && indev && !s_listening) {
        lv_dir_t dir = lv_indev_get_gesture_dir(indev);
        if (s_modal == M_RESULT && dir == LV_DIR_BOTTOM) close_modal();
        else if (s_modal == M_NONE && dir == LV_DIR_BOTTOM && s_page != PAGE_HOME && !s_set_editing) show_page(PAGE_HOME);
        else if (s_modal == M_NONE && !s_set_editing && (dir == LV_DIR_LEFT || dir == LV_DIR_RIGHT))
            show_page((Page)((s_page + (dir == LV_DIR_LEFT ? 1 : -1) + PAGE_COUNT) % PAGE_COUNT));
    }
}

// ---------------------------------------------------------------- theme / config

static void apply_config()
{
    s_cfg = config_snapshot();
    s_theme = theme_get(s_cfg.theme.c_str());
    s_char.set_theme(s_theme);
    lv_obj_set_style_arc_color(s_ring, s_theme.accent, LV_PART_INDICATOR);
    for (lv_obj_t *m : s_minis) lv_obj_set_style_img_recolor(m, s_theme.accent, 0);
    lv_obj_set_style_text_color(s_res_value, s_theme.accent, 0);
    lv_obj_set_style_text_color(s_pair_code, s_theme.accent, 0);
    lv_obj_set_style_text_color(s_set_roller, PAL.text, LV_PART_SELECTED);
    lv_obj_set_style_text_color(s_sess_roller, PAL.text, LV_PART_SELECTED);
    lv_obj_set_style_text_color(s_mac_roller, PAL.text, LV_PART_SELECTED);
    lv_obj_set_style_arc_color(s_use_ring, s_theme.accent, LV_PART_INDICATOR);
    display_set_brightness(s_cfg.brightness);
    set_dots();
    refresh_status();
    render_stage();
    if (s_page == PAGE_SETTINGS) render_settings();
    if (s_modal == M_APPROVAL) render_approval();
}

// ---------------------------------------------------------------- tick (LVGL timer, ~30 fps)

static void tick(lv_timer_t *)
{
    UiCmd cmd;
    int budget = 6;
    while (budget-- && ui_take(&cmd)) {
        switch (cmd.type) {
        case UI_CMD_NET_CHANGED:
            s_net = state_get();
            refresh_status();
            if (s_assist == A_IDLE) render_stage();
            if (s_page == PAGE_SETTINGS) render_settings();
            if (s_page == PAGE_SESSIONS) render_sessions();
            break;
        case UI_CMD_CONFIG_CHANGED: apply_config(); break;
        case UI_CMD_MAC: handle_mac(cmd.json); break;
        case UI_CMD_PAIR_CODE:
            if (cmd.json.length() == 6) {
                set_text(s_pair_code, cmd.json.substring(0, 3) + " " + cmd.json.substring(3));
                if (s_page != PAGE_HOME) show_page(PAGE_HOME);
                open_modal(M_PAIR);
                haptic(HAPTIC_DOUBLE_CLICK);
            } else if (s_modal == M_PAIR) {
                close_modal();
            }
            break;
        case UI_CMD_PAIR_RESULT:
            s_net = state_get();
            if (cmd.json == "ok") {
                set_assist(A_DONE, "Paired", "with " + s_net.mac_name);
                haptic(HAPTIC_CLICK);
            } else {
                set_assist(A_ERROR, cmd.json, "Start again from your Mac");
            }
            break;
        case UI_CMD_LINK_LOST:
            s_net = state_get();
            refresh_status();
            if (s_listening) {
                s_listening = false;
                voice_finish(true);
            }
            if (s_modal == M_APPROVAL) close_modal();
            if (s_assist == A_LISTEN || s_assist == A_THINK || s_assist == A_WORK || s_assist == A_UPDATE)
                set_assist(A_ERROR, "Mac offline", "Lost the connection mid-request");
            else render_stage();
            if (s_page == PAGE_SESSIONS) render_sessions();
            break;
        }
    }

    int delta = input_take_knob_delta();
    for (; delta > 0; delta--) knob_step(1);
    for (; delta < 0; delta++) knob_step(-1);

    // Read the clock only now: handling the messages above stamps times with millis(), and an
    // earlier reading would make "now - stamp" wrap around and fire every timeout at once.
    uint32_t now = millis();

    // timeouts
    if (s_listening || s_assist == A_LISTEN || s_convo) {
        int lvl = mic_level();
        s_level_smooth = lvl > s_level_smooth ? lvl : (s_level_smooth * 3 + lvl) / 4;
        if (s_listening && age(s_listen_ms) > LISTEN_MAX_MS) listen_finish();
    }
    if (s_assist == A_BOOT && age(s_assist_ms) > 2200) set_assist(A_IDLE);
    if (s_assist == A_DONE && age(s_assist_ms) > 3000) set_assist(A_IDLE);
    if (s_assist == A_ERROR && age(s_assist_ms) > 10000) set_assist(A_IDLE);
    if (s_assist == A_THINK && age(s_assist_ms) > 90000) set_assist(A_ERROR, "No answer", "Your Mac didn't reply in time");
    if (s_flash_until && now > s_flash_until) {
        s_flash_until = 0;
        render_stage();
    }
    if (s_modal == M_RESULT && age(s_res_ms) > 120000) close_modal();
    if (s_modal == M_APPROVAL && age(s_appr_ms) > 120000) answer_approval(false);
    if (s_set_editing && age(s_set_edit_ms) > 8000) {
        s_set_editing = false;
        render_settings();
    }

    // clock once a second
    static uint32_t last_clock;
    if (now - last_clock > 1000) {
        last_clock = now;
        refresh_status();
    }

    // animation
    bool stage_visible = s_page == PAGE_HOME && s_modal == M_NONE;
    if (stage_visible) {
        s_char.tick(now, s_cfg.reduce_motion);
        if (s_assist == A_LISTEN || s_assist == A_THINK || s_assist == A_WORK || s_assist == A_UPDATE || s_assist == A_LOOK ||
            (s_convo && s_assist == A_IDLE)) aura_invalidate();
        if ((s_assist == A_WORK || s_assist == A_UPDATE) && s_progress < 0) {
            s_spin += 6;
            if (s_spin >= 360) s_spin -= 360;
            lv_arc_set_rotation(s_ring, (uint16_t)s_spin);
            lv_arc_set_angles(s_ring, 0, 70);
        }
    }
}

// ---------------------------------------------------------------- build

static lv_obj_t *icon(lv_obj_t *parent, const char *glyph, const lv_font_t *font)
{
    lv_obj_t *l = lv_label_create(parent);
    lv_obj_set_style_text_font(l, font, 0);
    lv_label_set_text(l, glyph);
    return l;
}

static lv_obj_t *mini_orb(lv_obj_t *parent, int y)
{
    lv_obj_t *m = lv_img_create(parent);
    lv_img_set_src(m, &art_mini);
    lv_obj_set_style_img_recolor_opa(m, LV_OPA_COVER, 0);
    lv_obj_align(m, LV_ALIGN_TOP_MID, 0, y);
    return m;
}

static lv_obj_t *roller(lv_obj_t *parent, int y)
{
    lv_obj_t *r = lv_roller_create(parent);
    lv_obj_clear_flag(r, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_set_width(r, 270);
    lv_roller_set_visible_row_count(r, 3);
    lv_obj_set_style_bg_opa(r, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(r, 0, 0);
    lv_obj_set_style_text_font(r, &lv_font_montserrat_20, 0);
    lv_obj_set_style_text_color(r, PAL.dim, 0);
    lv_obj_set_style_text_align(r, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_style_text_line_space(r, 18, 0);
    lv_obj_set_style_bg_opa(r, LV_OPA_TRANSP, LV_PART_SELECTED);
    lv_obj_set_style_text_font(r, &lv_font_montserrat_28, LV_PART_SELECTED);
    lv_obj_set_style_anim_time(r, 180, 0);
    lv_obj_align(r, LV_ALIGN_TOP_MID, 0, y);
    return r;
}

static void build_status()
{
    s_status = lv_obj_create(s_scr);
    plain(s_status);
    lv_obj_set_size(s_status, 200, 24);
    lv_obj_align(s_status, LV_ALIGN_TOP_MID, 0, STATUS_Y);
    lv_obj_set_flex_flow(s_status, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(s_status, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_column(s_status, 10, 0);
    s_st_wifi = icon(s_status, ICON_WIFI, &font_icons_18);
    s_st_mac = icon(s_status, ICON_MAC, &font_icons_18);
    s_st_time = lv_label_create(s_status);
    lv_obj_set_style_text_font(s_st_time, &lv_font_montserrat_16, 0);
    lv_obj_set_style_text_color(s_st_time, PAL.muted, 0);
    s_st_power = icon(s_status, ICON_PLUG, &font_icons_18);
    lv_obj_set_style_text_color(s_st_power, PAL.dim, 0);
    s_st_mic = icon(s_status, ICON_MIC_OFF, &font_icons_18);
}

static void build_pages()
{
    // Claude Code sessions
    s_pg_sess = panel();
    lv_obj_t *h = icon(s_pg_sess, ICON_TERMINAL, &font_icons_18);
    lv_obj_set_style_text_color(h, PAL.muted, 0);
    lv_obj_align(h, LV_ALIGN_TOP_MID, 0, 52);
    lv_obj_t *t = label(s_pg_sess, &lv_font_montserrat_16, PAL.muted, 0, 76);
    lv_label_set_text(t, "Claude Code");
    s_sess_roller = roller(s_pg_sess, 104);
    s_sess_state = label(s_pg_sess, &lv_font_montserrat_16, PAL.muted, 240, 236);
    s_sess_last = label(s_pg_sess, &lv_font_montserrat_16, PAL.text, 250, 262);
    s_sess_empty = label(s_pg_sess, &font_light_30, PAL.text, 280, 150);
    s_sess_hint = label(s_pg_sess, &lv_font_montserrat_16, PAL.muted, 240, 306);

    // MacBook
    s_pg_mac = panel();
    h = icon(s_pg_mac, ICON_MAC, &font_icons_18);
    lv_obj_set_style_text_color(h, PAL.muted, 0);
    lv_obj_align(h, LV_ALIGN_TOP_MID, 0, 52);
    s_mac_app = label(s_pg_mac, &font_light_30, PAL.text, 270, 76);
    lv_obj_t *row = lv_obj_create(s_pg_mac);
    plain(row);
    lv_obj_set_size(row, 250, 50);
    lv_obj_align(row, LV_ALIGN_TOP_MID, 0, 120);
    lv_obj_set_flex_flow(row, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(row, LV_FLEX_ALIGN_SPACE_EVENLY, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    for (int i = 0; i < 3; i++) {
        s_mac_stat[i] = lv_label_create(row);
        lv_obj_set_style_text_font(s_mac_stat[i], &lv_font_montserrat_16, 0);
        lv_obj_set_style_text_color(s_mac_stat[i], PAL.muted, 0);
        lv_obj_set_style_text_align(s_mac_stat[i], LV_TEXT_ALIGN_CENTER, 0);
        lv_label_set_text(s_mac_stat[i], "--");
    }
    s_mac_roller = roller(s_pg_mac, 178);
    lv_obj_set_style_text_font(s_mac_roller, &lv_font_montserrat_16, 0);
    lv_obj_set_style_text_font(s_mac_roller, &lv_font_montserrat_24, LV_PART_SELECTED);
    lv_obj_set_style_text_line_space(s_mac_roller, 12, 0);
    String opts;
    for (int i = 0; i < MAC_ACTION_COUNT; i++) opts += String(i ? "\n" : "") + MAC_ACTIONS[i][0];
    lv_roller_set_options(s_mac_roller, opts.c_str(), LV_ROLLER_MODE_NORMAL);
    s_mac_last = label(s_pg_mac, &lv_font_montserrat_14, PAL.muted, 230, 292);

    // Usage
    s_pg_use = panel();
    s_use_ring = lv_arc_create(s_pg_use);
    lv_obj_remove_style_all(s_use_ring);
    lv_obj_clear_flag(s_use_ring, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_set_size(s_use_ring, 200, 200);
    lv_obj_align(s_use_ring, LV_ALIGN_TOP_MID, 0, 46);
    lv_arc_set_rotation(s_use_ring, 135);
    lv_arc_set_bg_angles(s_use_ring, 0, 270);
    lv_arc_set_range(s_use_ring, 0, 100);
    lv_obj_set_style_arc_width(s_use_ring, 10, LV_PART_MAIN);
    lv_obj_set_style_arc_color(s_use_ring, PAL.line, LV_PART_MAIN);
    lv_obj_set_style_arc_opa(s_use_ring, LV_OPA_COVER, LV_PART_MAIN);
    lv_obj_set_style_arc_rounded(s_use_ring, true, LV_PART_MAIN);
    lv_obj_set_style_arc_width(s_use_ring, 10, LV_PART_INDICATOR);
    lv_obj_set_style_arc_opa(s_use_ring, LV_OPA_COVER, LV_PART_INDICATOR);
    lv_obj_set_style_arc_rounded(s_use_ring, true, LV_PART_INDICATOR);
    s_use_big = label(s_pg_use, &font_light_56, PAL.text, 0, 104);
    s_use_unit = label(s_pg_use, &lv_font_montserrat_16, PAL.muted, 0, 168);
    s_use_title = label(s_pg_use, &lv_font_montserrat_20, PAL.text, 260, 252);
    s_use_l1 = label(s_pg_use, &lv_font_montserrat_16, PAL.muted, 250, 282);
    s_use_l2 = label(s_pg_use, &lv_font_montserrat_14, PAL.dim, 230, 306);

    // Settings
    s_pg_set = panel();
    h = icon(s_pg_set, ICON_SETTINGS, &font_icons_18);
    lv_obj_set_style_text_color(h, PAL.muted, 0);
    lv_obj_align(h, LV_ALIGN_TOP_MID, 0, 52);
    t = label(s_pg_set, &lv_font_montserrat_16, PAL.muted, 0, 76);
    lv_label_set_text(t, "Settings");
    s_set_roller = roller(s_pg_set, 104);
    lv_roller_set_options(s_set_roller, "Theme\nBrightness\nHaptics\nMotion\nMicrophone\nHands-free\nWi-Fi\nMac\nAbout", LV_ROLLER_MODE_NORMAL);
    s_set_value = label(s_pg_set, &lv_font_montserrat_24, PAL.text, 280, 240);
    s_set_hint = label(s_pg_set, &lv_font_montserrat_16, PAL.muted, 240, 280);
}

static void build_modals()
{
    // Result card
    s_m_res = panel();
    s_minis[0] = mini_orb(s_m_res, 28);
    s_res_header = label(s_m_res, &lv_font_montserrat_16, PAL.muted, 250, 80);
    lv_label_set_long_mode(s_res_header, LV_LABEL_LONG_DOT);
    s_res_title = label(s_m_res, &lv_font_montserrat_24, PAL.text, 276, 110);
    s_res_value = label(s_m_res, &font_light_56, PAL.text, 0, 172);
    s_res_unit = label(s_m_res, &lv_font_montserrat_16, PAL.muted, 0, 0);
    s_res_meta = label(s_m_res, &lv_font_montserrat_16, PAL.muted, 256, 240);
    s_res_hint = label(s_m_res, &lv_font_montserrat_16, PAL.dim, 240, 290);
    s_res_index = label(s_m_res, &lv_font_montserrat_14, PAL.dim, 0, 318);

    // Approval
    s_m_appr = panel();
    s_minis[1] = mini_orb(s_m_appr, 24);
    s_appr_kicker = label(s_m_appr, &lv_font_montserrat_16, PAL.warn, 240, 72);
    s_appr_title = label(s_m_appr, &lv_font_montserrat_24, PAL.text, 276, 98);
    s_appr_detail = label(s_m_appr, &lv_font_montserrat_16, PAL.muted, 262, 164);
    for (int i = 0; i < 2; i++) {
        s_appr_btn[i] = lv_btn_create(s_m_appr);
        lv_obj_remove_style_all(s_appr_btn[i]);
        lv_obj_set_size(s_appr_btn[i], 112, 50);
        lv_obj_set_style_radius(s_appr_btn[i], 25, 0);
        lv_obj_set_style_bg_opa(s_appr_btn[i], LV_OPA_COVER, 0);
        lv_obj_set_style_border_width(s_appr_btn[i], 2, 0);
        lv_obj_align(s_appr_btn[i], LV_ALIGN_TOP_MID, i ? 62 : -62, 262);
        lv_obj_add_event_cb(s_appr_btn[i], appr_btn_cb, LV_EVENT_CLICKED, (void *)(intptr_t)i);
        s_appr_lbl[i] = lv_label_create(s_appr_btn[i]);
        lv_obj_set_style_text_font(s_appr_lbl[i], &lv_font_montserrat_20, 0);
        lv_obj_center(s_appr_lbl[i]);
    }

    // Pairing code
    s_m_pair = panel();
    lv_obj_t *lock = icon(s_m_pair, ICON_LOCK, &font_icons_30);
    lv_obj_set_style_text_color(lock, PAL.muted, 0);
    lv_obj_align(lock, LV_ALIGN_TOP_MID, 0, 54);
    lv_obj_t *t = label(s_m_pair, &lv_font_montserrat_24, PAL.text, 280, 100);
    lv_label_set_text(t, "Pair with your Mac");
    s_pair_code = label(s_m_pair, &font_light_56, PAL.text, 0, 146);
    t = label(s_m_pair, &lv_font_montserrat_16, PAL.muted, 260, 226);
    lv_label_set_text(t, "Type this code on your Mac");
    t = label(s_m_pair, &lv_font_montserrat_14, PAL.dim, 240, 254);
    lv_label_set_text(t, "It expires in 2 minutes");
}

void ui_init()
{
    s_scr = lv_scr_act();
    lv_obj_clear_flag(s_scr, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_style_bg_color(s_scr, PAL.bg, 0);
    lv_obj_set_style_bg_opa(s_scr, LV_OPA_COVER, 0);

    s_aura = lv_obj_create(s_scr);
    plain(s_aura);
    lv_obj_set_size(s_aura, 360, 360);
    lv_obj_add_event_cb(s_aura, aura_draw, LV_EVENT_DRAW_MAIN, NULL);

    s_ring = lv_arc_create(s_scr);
    lv_obj_remove_style_all(s_ring);
    lv_obj_clear_flag(s_ring, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_set_size(s_ring, 348, 348);
    lv_obj_center(s_ring);
    lv_arc_set_bg_angles(s_ring, 0, 0);
    lv_obj_set_style_arc_width(s_ring, 4, LV_PART_INDICATOR);
    lv_obj_set_style_arc_rounded(s_ring, true, LV_PART_INDICATOR);
    lv_obj_set_style_arc_opa(s_ring, LV_OPA_COVER, LV_PART_INDICATOR);
    lv_obj_add_flag(s_ring, LV_OBJ_FLAG_HIDDEN);

    s_char.create(s_scr, CX, CY);
    s_look_icon = icon(s_scr, ICON_MAC, &font_icons_30);
    lv_obj_align(s_look_icon, LV_ALIGN_TOP_MID, 0, TITLE_Y - 40);
    lv_obj_add_flag(s_look_icon, LV_OBJ_FLAG_HIDDEN);
    s_title = label(s_scr, &font_light_30, PAL.text, 300, TITLE_Y);
    s_sub = label(s_scr, &lv_font_montserrat_16, PAL.muted, 236, SUB_Y);
    build_pages();
    build_modals();
    build_status();
    for (int i = 0; i < PAGE_COUNT; i++) {
        s_dots[i] = lv_obj_create(s_scr);
        plain(s_dots[i]);
        lv_obj_set_size(s_dots[i], 6, 6);
        lv_obj_set_style_radius(s_dots[i], 3, 0);
        lv_obj_set_style_bg_opa(s_dots[i], LV_OPA_COVER, 0);
    }

    static const lv_event_code_t codes[] = {LV_EVENT_PRESSED, LV_EVENT_PRESSING, LV_EVENT_LONG_PRESSED, LV_EVENT_RELEASED,
                                            LV_EVENT_PRESS_LOST, LV_EVENT_SHORT_CLICKED, LV_EVENT_GESTURE};
    for (lv_event_code_t c : codes) lv_obj_add_event_cb(s_scr, screen_event, c, NULL);

    s_net = state_get();
    apply_config();
    s_assist_ms = millis();
    render_stage();
    lv_timer_create(tick, 33, NULL);
}

const char *ui_screen_id() { return s_screen_id; }
