#include "character.h"
#include <math.h>
#include "esp_random.h"
#include "../assets/sabrina_art.h"

static const int ORB = 128;       // orb canvas (art_body etc.)
static const int EYE_DX = 17;     // eye centres from the orb centre
static const int EYE_DY = -6;

static void plain(lv_obj_t *o)
{
    lv_obj_remove_style_all(o);
    lv_obj_clear_flag(o, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_clear_flag(o, LV_OBJ_FLAG_SCROLLABLE);
}

lv_obj_t *Character::img(lv_obj_t *parent, const void *src, int x, int y)
{
    lv_obj_t *o = lv_img_create(parent);
    lv_img_set_src(o, src);
    lv_obj_set_pos(o, x, y);
    lv_obj_set_style_img_recolor_opa(o, LV_OPA_COVER, 0);
    return o;
}

void Character::create(lv_obj_t *parent, int cx, int cy)
{
    cx_ = cx;
    cy_ = cy;
    halo_ = img(parent, &art_halo, cx - art_halo.header.w / 2, cy - art_halo.header.h / 2);
    ring_back_ = img(parent, &art_ring_back, cx - art_ring_back.header.w / 2, cy - art_ring_back.header.h / 2);

    orb_ = lv_obj_create(parent);
    plain(orb_);
    lv_obj_set_size(orb_, ORB, ORB);
    lv_obj_set_pos(orb_, cx - ORB / 2, cy - ORB / 2);
    body_ = img(orb_, &art_body, 0, 0);
    shade_ = img(orb_, &art_shade, 0, 0);
    rim_ = img(orb_, &art_rim, 0, 0);
    spec_ = img(orb_, &art_spec, 0, 0);
    lv_obj_set_style_img_recolor(spec_, lv_color_white(), 0);
    lv_obj_set_style_img_opa(spec_, LV_OPA_50, 0);

    for (int i = 0; i < 2; i++) {
        eye_[i] = lv_obj_create(orb_);
        plain(eye_[i]);
        lv_obj_set_style_bg_opa(eye_[i], LV_OPA_COVER, 0);
        lv_obj_set_style_bg_color(eye_[i], PAL.text, 0);
        lv_obj_set_style_radius(eye_[i], LV_RADIUS_CIRCLE, 0);
        lv_obj_set_style_shadow_width(eye_[i], 10, 0);
        lv_obj_set_style_shadow_opa(eye_[i], LV_OPA_40, 0);
        lv_obj_set_style_shadow_color(eye_[i], lv_color_white(), 0);

        happy_eye_[i] = lv_arc_create(orb_);
        lv_obj_remove_style_all(happy_eye_[i]);
        lv_obj_clear_flag(happy_eye_[i], LV_OBJ_FLAG_CLICKABLE);
        lv_obj_set_size(happy_eye_[i], 22, 22);
        lv_obj_set_pos(happy_eye_[i], ORB / 2 + (i ? EYE_DX : -EYE_DX) - 11, ORB / 2 + EYE_DY - 6);
        lv_arc_set_bg_angles(happy_eye_[i], 205, 335);
        lv_arc_set_angles(happy_eye_[i], 205, 335);
        lv_obj_set_style_arc_width(happy_eye_[i], 4, LV_PART_INDICATOR);
        lv_obj_set_style_arc_rounded(happy_eye_[i], true, LV_PART_INDICATOR);
        lv_obj_set_style_arc_color(happy_eye_[i], PAL.text, LV_PART_INDICATOR);
        lv_obj_set_style_arc_opa(happy_eye_[i], LV_OPA_COVER, LV_PART_INDICATOR);
        lv_obj_add_flag(happy_eye_[i], LV_OBJ_FLAG_HIDDEN);
    }

    mouth_ = lv_arc_create(orb_);
    lv_obj_remove_style_all(mouth_);
    lv_obj_clear_flag(mouth_, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_set_style_arc_width(mouth_, 3, LV_PART_INDICATOR);
    lv_obj_set_style_arc_rounded(mouth_, true, LV_PART_INDICATOR);
    lv_obj_set_style_arc_color(mouth_, PAL.text, LV_PART_INDICATOR);
    lv_obj_set_style_arc_opa(mouth_, LV_OPA_90, LV_PART_INDICATOR);

    ring_front_ = img(parent, &art_ring_front, cx - art_ring_front.header.w / 2, cy - art_ring_front.header.h / 2);

    for (int i = 0; i < 2; i++) {
        spark_[i] = lv_obj_create(parent);
        plain(spark_[i]);
        int d = i ? 4 : 6;
        lv_obj_set_size(spark_[i], d, d);
        lv_obj_set_style_radius(spark_[i], LV_RADIUS_CIRCLE, 0);
        lv_obj_set_style_bg_opa(spark_[i], LV_OPA_COVER, 0);
    }
    apply_face();
}

void Character::set_theme(const Theme &t)
{
    theme_ = t;
    lv_color_t deep = lv_color_mix(t.accent, PAL.bg, 58);
    lv_obj_set_style_img_recolor(halo_, t.accent, 0);
    lv_obj_set_style_img_recolor(body_, deep, 0);
    lv_obj_set_style_img_recolor(shade_, t.accent, 0);
    lv_obj_set_style_img_opa(shade_, 225, 0);
    lv_obj_set_style_img_recolor(rim_, t.accent2, 0);
    lv_obj_set_style_img_recolor(ring_back_, t.accent2, 0);
    lv_obj_set_style_img_opa(ring_back_, LV_OPA_60, 0);
    lv_obj_set_style_img_recolor(ring_front_, t.accent2, 0);
    lv_obj_set_style_img_opa(ring_front_, LV_OPA_80, 0);
    for (int i = 0; i < 2; i++) {
        lv_obj_set_style_bg_color(spark_[i], i ? t.accent : t.accent2, 0);
        lv_obj_set_style_shadow_color(eye_[i], t.accent, 0);
    }
    last_halo_ = -1;
}

void Character::set_mood(Mood m)
{
    if (m == mood_) return;
    mood_ = m;
    apply_face();
}

// Target eye shape + mouth arc for each mood.
void Character::apply_face()
{
    bool happy = mood_ == Mood::Happy;
    for (int i = 0; i < 2; i++) {
        if (happy) {
            lv_obj_add_flag(eye_[i], LV_OBJ_FLAG_HIDDEN);
            lv_obj_clear_flag(happy_eye_[i], LV_OBJ_FLAG_HIDDEN);
        } else {
            lv_obj_clear_flag(eye_[i], LV_OBJ_FLAG_HIDDEN);
            lv_obj_add_flag(happy_eye_[i], LV_OBJ_FLAG_HIDDEN);
        }
    }
    tx_ = ty_ = 0;
    // Mouth: arc box size, box centre below the orb centre, arc angles (0 = right, 90 = down).
    int mw = 26, my = 3, a0 = 50, a1 = 130;
    switch (mood_) {
    case Mood::Idle: tw_ = 13; th_ = 24; break;
    case Mood::Listening: tw_ = 15; th_ = 28; mw = 12; my = 17; a0 = 0; a1 = 360; break;
    case Mood::Thinking: tw_ = 13; th_ = 20; a0 = 70; a1 = 110; break;
    case Mood::Working: tw_ = 14; th_ = 16; a0 = 60; a1 = 120; break;
    case Mood::Happy: a0 = 22; a1 = 158; mw = 30; break;
    case Mood::Concerned: tw_ = 13; th_ = 22; a0 = 75; a1 = 105; break;
    case Mood::Sleepy: tw_ = 16; th_ = 4; ty_ = 4; a0 = 70; a1 = 110; break;
    case Mood::Error: tw_ = 12; th_ = 17; mw = 26; my = 31; a0 = 225; a1 = 315; break;
    case Mood::Speaking: tw_ = 13; th_ = 22; mw = 14; my = 16; a0 = 0; a1 = 360; break;
    }
    lv_obj_set_size(mouth_, mw, mw);
    lv_obj_set_pos(mouth_, ORB / 2 - mw / 2, ORB / 2 + my - mw / 2);
    lv_arc_set_bg_angles(mouth_, a0, a1);
    lv_arc_set_angles(mouth_, a0, a1);
}

void Character::set_visible(bool v)
{
    lv_obj_t *all[] = {halo_, ring_back_, orb_, ring_front_, spark_[0], spark_[1]};
    for (lv_obj_t *o : all) {
        if (v) lv_obj_clear_flag(o, LV_OBJ_FLAG_HIDDEN);
        else lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN);
    }
}

void Character::tick(uint32_t now, bool reduce_motion)
{
    float dt = last_ms_ ? (now - last_ms_) / 1000.f : 0.03f;
    if (dt > 0.2f) dt = 0.2f;
    last_ms_ = now;
    float t = now / 1000.f;

    // Gentle bob (the orb floats; the ribbon drifts the other way).
    int bob = reduce_motion ? 0 : (int)lrintf(4.f * sinf(t * 2 * (float)M_PI / 3.4f));
    if (bob != last_bob_) {
        lv_obj_set_y(orb_, cy_ - ORB / 2 + bob);
        lv_obj_set_y(ring_back_, cy_ - art_ring_back.header.h / 2 - bob / 2);
        lv_obj_set_y(ring_front_, cy_ - art_ring_front.header.h / 2 - bob / 2);
        last_bob_ = bob;
    }

    // Breathing halo, quieter when asleep, brighter while listening.
    float base = mood_ == Mood::Sleepy ? 70 : mood_ == Mood::Listening ? 170 : 125;
    float amp = reduce_motion ? 0 : (mood_ == Mood::Sleepy ? 15 : 35);
    int halo = (int)(base + amp * sinf(t * 2 * (float)M_PI / 3.4f));
    if (abs(halo - last_halo_) >= 6) {
        lv_obj_set_style_img_opa(halo_, halo, 0);
        last_halo_ = halo;
    }

    // Blinks every 2.5-6 s (not while asleep or delighted).
    float blink = 1;
    if (mood_ != Mood::Sleepy && mood_ != Mood::Happy) {
        if (now >= next_blink_ && !blink_start_) blink_start_ = now;
        if (blink_start_) {
            float p = (now - blink_start_) / 150.f;
            if (p >= 1) {
                blink_start_ = 0;
                next_blink_ = now + 2500 + esp_random() % 3500;
            } else {
                blink = fabsf(p * 2 - 1);  // 1 -> 0 -> 1
            }
        }
    }
    // Thinking: glance up-left, then up-right.
    if (mood_ == Mood::Thinking && !reduce_motion) {
        if (now - look_ms_ > 1300) {
            look_ms_ = now;
            tx_ = tx_ > 0 ? -5 : 5;
            ty_ = -5;
        }
    }
    float k = fminf(1.f, dt * 14);
    eye_w_ += (tw_ - eye_w_) * k;
    eye_h_ += (th_ - eye_h_) * k;
    eye_x_ += (tx_ - eye_x_) * k;
    eye_y_ += (ty_ - eye_y_) * k;
    int w = (int)lrintf(eye_w_), h = (int)lrintf(fmaxf(3.f, eye_h_ * blink));
    for (int i = 0; i < 2; i++) {
        int ex = ORB / 2 + (i ? EYE_DX : -EYE_DX) + (int)lrintf(eye_x_);
        int ey = ORB / 2 + EYE_DY + (int)lrintf(eye_y_);
        lv_obj_set_size(eye_[i], w, h);
        lv_obj_set_pos(eye_[i], ex - w / 2, ey - h / 2);
    }

    // Speaking: the mouth opens and closes in a talking rhythm.
    if (mood_ == Mood::Speaking) {
        float v = fabsf(sinf(t * 9.0f)) * 0.6f + fabsf(sinf(t * 5.3f + 1.0f)) * 0.4f;
        int mh = reduce_motion ? 12 : 8 + (int)lrintf(v * 9);
        if (mh != last_mouth_) {
            last_mouth_ = mh;
            lv_obj_set_size(mouth_, 14, mh);
            lv_obj_set_pos(mouth_, ORB / 2 - 7, ORB / 2 + 16 - mh / 2);
        }
    } else {
        last_mouth_ = -1;
    }

    // Two sparks ride the ribbon's orbit; dimmer when "behind" the orb.
    float speed = mood_ == Mood::Speaking ? 1.1f : mood_ == Mood::Thinking ? 2.6f : mood_ == Mood::Working ? 1.8f : mood_ == Mood::Sleepy ? 0.15f : 0.55f;
    if (!reduce_motion) spark_theta_ += speed * dt;
    const float tilt = ART_RING_TILT * (float)M_PI / 180.f;
    for (int i = 0; i < 2; i++) {
        float th = spark_theta_ + (i ? 2.6f : 0);
        float u = ART_RING_A * cosf(th), v = ART_RING_B * sinf(th);
        float x = u * cosf(tilt) - v * sinf(tilt), y = u * sinf(tilt) + v * cosf(tilt);
        int d = i ? 4 : 6;
        lv_obj_set_pos(spark_[i], cx_ + (int)x - d / 2, cy_ + (int)y - d / 2 - bob / 2);
        lv_obj_set_style_bg_opa(spark_[i], v > 0 ? LV_OPA_COVER : LV_OPA_40, 0);
    }
}
