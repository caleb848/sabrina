#include "app_state.h"
#include <deque>
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

static SemaphoreHandle_t s_state_mux, s_ui_mux, s_out_mux;
static NetState s_state;
static std::deque<UiCmd> s_ui;
static std::deque<String> s_out;
static const size_t UI_QUEUE_MAX = 24;
static const size_t OUT_QUEUE_MAX = 32;

void state_init()
{
    s_state_mux = xSemaphoreCreateMutex();
    s_ui_mux = xSemaphoreCreateMutex();
    s_out_mux = xSemaphoreCreateMutex();
}

NetState state_get()
{
    xSemaphoreTake(s_state_mux, portMAX_DELAY);
    NetState copy = s_state;
    xSemaphoreGive(s_state_mux);
    return copy;
}

void state_update(const std::function<void(NetState &)> &fn)
{
    xSemaphoreTake(s_state_mux, portMAX_DELAY);
    fn(s_state);
    xSemaphoreGive(s_state_mux);
}

void ui_post(UiCmdType type, const String &json)
{
    xSemaphoreTake(s_ui_mux, portMAX_DELAY);
    if (s_ui.size() >= UI_QUEUE_MAX) s_ui.pop_front();  // the newest message matters most
    s_ui.push_back({type, json});
    xSemaphoreGive(s_ui_mux);
}

bool ui_take(UiCmd *out)
{
    xSemaphoreTake(s_ui_mux, portMAX_DELAY);
    bool any = !s_ui.empty();
    if (any) {
        *out = s_ui.front();
        s_ui.pop_front();
    }
    xSemaphoreGive(s_ui_mux);
    return any;
}

void outbox_push(const String &json)
{
    xSemaphoreTake(s_out_mux, portMAX_DELAY);
    if (s_out.size() >= OUT_QUEUE_MAX) s_out.pop_front();
    s_out.push_back(json);
    xSemaphoreGive(s_out_mux);
}

bool outbox_take(String *out)
{
    xSemaphoreTake(s_out_mux, portMAX_DELAY);
    bool any = !s_out.empty();
    if (any) {
        *out = s_out.front();
        s_out.pop_front();
    }
    xSemaphoreGive(s_out_mux);
    return any;
}

void outbox_clear()
{
    xSemaphoreTake(s_out_mux, portMAX_DELAY);
    s_out.clear();
    xSemaphoreGive(s_out_mux);
}
