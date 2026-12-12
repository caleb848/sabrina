#!/usr/bin/env python3
"""Generates Sabrina's character artwork as LVGL alpha masks (LV_IMG_CF_ALPHA_8BIT).

Each layer is pure coverage (no colour); the firmware tints it with the theme colours
(img_recolor), so a theme change recolours Sabrina without new art. Run with the project
venv after changing a shape:  .venv/bin/python scripts/gen_assets.py
Writes firmware/sabrina/src/assets/sabrina_art.{c,h} and a preview PNG in build/.
"""
import math
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "firmware/sabrina/src/assets"
SS = 4  # supersampling for smooth edges

# Geometry shared with src/ui/character.cpp (keep in sync).
ORB_R = 56          # body radius in px
ORB_CANVAS = 128
RING_W, RING_H = 300, 150
RING_A, RING_B = 128, 38   # ellipse semi-axes
RING_TILT = -14            # degrees


def grid(w, h):
    ys, xs = np.mgrid[0:h * SS, 0:w * SS].astype(np.float32)
    return (xs + 0.5) / SS - w / 2, (ys + 0.5) / SS - h / 2


def down(a, w, h):
    return a.reshape(h, SS, w, SS).mean(axis=(1, 3))


def to_u8(a):
    return np.clip(np.rint(a * 255), 0, 255).astype(np.uint8)


def body():
    x, y = grid(ORB_CANVAS, ORB_CANVAS)
    r = np.hypot(x, y)
    return down((r <= ORB_R).astype(np.float32), ORB_CANVAS, ORB_CANVAS)


def shade():
    """Soft light from the upper left: the luminous half of the orb."""
    x, y = grid(ORB_CANVAS, ORB_CANVAS)
    r2 = (x * x + y * y) / (ORB_R * ORB_R)
    inside = r2 <= 1
    nz = np.sqrt(np.clip(1 - r2, 0, 1))
    nx, ny = x / ORB_R, y / ORB_R
    L = np.array([-0.42, -0.62, 0.66])
    L = L / np.linalg.norm(L)
    lam = np.clip(nx * L[0] + ny * L[1] + nz * L[2], 0, 1)
    a = np.where(inside, lam ** 1.5, 0)
    return down(a.astype(np.float32), ORB_CANVAS, ORB_CANVAS)


def rim():
    """A crescent of the second accent along the lower right edge."""
    x, y = grid(ORB_CANVAS, ORB_CANVAS)
    r = np.hypot(x, y)
    band = np.clip(1 - np.abs(r - (ORB_R - 4.5)) / 5.5, 0, 1) * (r <= ORB_R)
    d = np.clip((x * 0.55 + y * 0.83) / ORB_R, 0, 1) ** 1.3
    inner = np.clip(1 - (ORB_R - r) / 22, 0, 1) * (r <= ORB_R) * d * 0.35
    return down((np.maximum(band * d, inner)).astype(np.float32), ORB_CANVAS, ORB_CANVAS)


def spec():
    x, y = grid(ORB_CANVAS, ORB_CANVAS)
    g = np.exp(-(((x + 21) / 15) ** 2 + ((y + 25) / 9) ** 2) * 1.6)
    return down(g.astype(np.float32), ORB_CANVAS, ORB_CANVAS)


def halo(size=240):
    x, y = grid(size, size)
    r = np.hypot(x, y)
    a = np.where(r < ORB_R, 1.0, np.exp(-((r - ORB_R) / 30) ** 2 * 1.2) * 0.9 + np.exp(-((r - ORB_R) / 9) ** 2) * 0.1)
    return down(a.astype(np.float32), size, size)


def ring():
    """A tilted orbit ribbon with a fading tail. Returns (back, front) halves."""
    x, y = grid(RING_W, RING_H)
    t = math.radians(RING_TILT)
    # rotate into the ellipse frame
    u = x * math.cos(t) + y * math.sin(t)
    v = -x * math.sin(t) + y * math.cos(t)
    theta = np.arctan2(v / RING_B, u / RING_A)          # parameter angle
    # distance to the ellipse, approximated by the normalised radius error
    rn = np.hypot(u / RING_A, v / RING_B)
    local = np.hypot(RING_A * np.sin(theta), RING_B * np.cos(theta)) / np.hypot(RING_A, RING_B) * 1.4
    dist = np.abs(rn - 1) * np.hypot(RING_A, RING_B) * local / 1.4
    # ribbon head at the front-left, tail fading clockwise around
    head = math.radians(140)
    phase = np.mod(head - theta, 2 * np.pi)              # 0 at the head, grows along the tail
    along = np.clip(1 - phase / (2 * np.pi * 0.86), 0, 1)
    width = 0.9 + 3.4 * along ** 1.3
    head_fade = np.clip(phase / 0.45, 0, 1)            # the leading end tapers in too
    a = np.clip((width - dist) / 1.1, 0, 1) * (0.2 + 0.8 * along ** 0.8) * head_fade
    front = (v > 0).astype(np.float32)
    a = a.astype(np.float32)
    return down(a * (1 - front), RING_W, RING_H), down(a * front, RING_W, RING_H)


def mini(size=44, r=17):
    """Small orb for panel headers: body + light baked into one mask."""
    x, y = grid(size, size)
    rr = np.hypot(x, y)
    disc = rr <= r
    lam = np.clip(1 - np.hypot(x + r * 0.35, y + r * 0.45) / (r * 2.1), 0, 1)
    glow = np.exp(-((rr - r) / 5) ** 2) * (rr > r) * 0.35
    a = np.where(disc, 0.45 + 0.55 * lam, glow)
    return down(a.astype(np.float32), size, size)


def c_array(name, a):
    h, w = a.shape
    data = to_u8(a).tobytes()
    lines = []
    for i in range(0, len(data), 24):
        lines.append("  " + ",".join(f"0x{b:02x}" for b in data[i:i + 24]) + ",")
    return (
        f"static const uint8_t {name}_map[] = {{\n" + "\n".join(lines) + "\n};\n"
        f"const lv_img_dsc_t {name} = {{\n"
        f"  .header = {{.cf = LV_IMG_CF_ALPHA_8BIT, .always_zero = 0, .reserved = 0, .w = {w}, .h = {h}}},\n"
        f"  .data_size = sizeof({name}_map),\n  .data = {name}_map,\n}};\n"
    )


def main():
    layers = {"art_halo": halo(), "art_body": body(), "art_shade": shade(), "art_rim": rim(), "art_spec": spec()}
    back, front = ring()
    layers["art_ring_back"] = back
    layers["art_ring_front"] = front
    layers["art_mini"] = mini()
    OUT.mkdir(parents=True, exist_ok=True)
    src = ["// Generated by scripts/gen_assets.py - do not edit by hand.", '#include "sabrina_art.h"', ""]
    hdr = ["// Generated by scripts/gen_assets.py - do not edit by hand.", "#pragma once", '#include "lvgl.h"', ""]
    for name, a in layers.items():
        src.append(c_array(name, a))
        hdr.append(f"extern const lv_img_dsc_t {name};  // {a.shape[1]}x{a.shape[0]} A8")
    hdr += ["", f"#define ART_ORB_R {ORB_R}", f"#define ART_RING_A {RING_A}", f"#define ART_RING_B {RING_B}",
            f"#define ART_RING_TILT {RING_TILT}"]
    (OUT / "sabrina_art.c").write_text("\n".join(src))
    (OUT / "sabrina_art.h").write_text("\n".join(hdr) + "\n")
    preview(layers)
    print("wrote", OUT / "sabrina_art.c", f"({sum(a.size for a in layers.values()) // 1024} KB of masks)")


def preview(layers, accent=(0x39, 0xD7, 0xCF), accent2=(0xA6, 0x9B, 0xFF), bg=(0x09, 0x0D, 0x13)):
    """Rough Mac-side composite for eyeballing shapes (NOT the device rendering)."""
    W = 360
    img = np.zeros((W, W, 3), np.float32) + np.array(bg, np.float32)
    deep = np.array(accent, np.float32) * 0.22 + np.array(bg, np.float32) * 0.78

    def put(a, color, opa, cx, cy):
        h, w = a.shape
        x0, y0 = cx - w // 2, cy - h // 2
        al = a[..., None] * opa
        img[y0:y0 + h, x0:x0 + w] = img[y0:y0 + h, x0:x0 + w] * (1 - al) + np.array(color, np.float32) * al

    cx, cy = 180, 158
    put(layers["art_halo"], accent, 0.45, cx, cy)
    put(layers["art_ring_back"], accent2, 0.75, cx, cy)
    put(layers["art_body"], deep, 1.0, cx, cy)
    put(layers["art_shade"], accent, 0.9, cx, cy)
    put(layers["art_rim"], accent2, 0.95, cx, cy)
    put(layers["art_spec"], (255, 255, 255), 0.55, cx, cy)
    put(layers["art_ring_front"], accent2, 0.85, cx, cy)
    out = ROOT / "build/preview"
    out.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).save(out / "art_preview.png")


if __name__ == "__main__":
    main()
