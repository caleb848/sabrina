// Sabrina's character: a glowing orb with expressive eyes, a small smile and an orbiting
// ribbon. Built from alpha masks (src/assets) tinted with the active theme, plus a few
// LVGL objects for the face. Runs in the LVGL task only.
#pragma once
#include "lvgl.h"
#include "theme.h"

enum class Mood : uint8_t { Idle, Listening, Thinking, Working, Happy, Concerned, Sleepy, Error, Speaking };

class Character {
  public:
    void create(lv_obj_t *parent, int cx, int cy);
    void set_theme(const Theme &t);
    void set_mood(Mood m);
    Mood mood() const { return mood_; }
    void set_visible(bool v);
    // Advance animations. Call ~30 times a second.
    void tick(uint32_t now_ms, bool reduce_motion);
    int cx() const { return cx_; }
    int cy() const { return cy_; }

  private:
    void apply_face();
    lv_obj_t *img(lv_obj_t *parent, const void *src, int x, int y);

    lv_obj_t *halo_ = nullptr, *ring_back_ = nullptr, *ring_front_ = nullptr, *orb_ = nullptr;
    lv_obj_t *body_ = nullptr, *shade_ = nullptr, *rim_ = nullptr, *spec_ = nullptr;
    lv_obj_t *eye_[2] = {}, *happy_eye_[2] = {}, *mouth_ = nullptr, *spark_[2] = {};
    int cx_ = 180, cy_ = 150;
    Mood mood_ = Mood::Idle;
    Theme theme_{};
    // eye animation state (current and target sizes/offsets, in px)
    float eye_w_ = 13, eye_h_ = 24, eye_x_ = 0, eye_y_ = 0;
    float tw_ = 13, th_ = 24, tx_ = 0, ty_ = 0;
    uint32_t next_blink_ = 3000, blink_start_ = 0, look_ms_ = 0;
    float spark_theta_ = 0;
    uint32_t last_ms_ = 0;
    int last_bob_ = 0, last_halo_ = -1, last_mouth_ = -1;
};
