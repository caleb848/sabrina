#!/usr/bin/env bash
# Regenerates Sabrina's custom LVGL fonts in firmware/sabrina/src/fonts.
# Only needed when you add glyphs or sizes. Icon source ships inside the pinned LVGL.
set -euo pipefail
source "$(dirname "$0")/env.sh"
SRC="$PROJECT_DIR/libraries/lvgl/scripts/built_in_font"
LIGHT="$PROJECT_DIR/scripts/font-sources/Montserrat-Light.ttf"   # OFL, see font-sources/OFL.txt
OUT="$PROJECT_DIR/firmware/sabrina/src/fonts"
CONV="npx -y lv_font_conv@1.5.3"
mkdir -p "$OUT"

# Greeting / titles: thin Montserrat, printable ASCII.
$CONV --no-compress --format lvgl --bpp 4 --size 30 --lv-include lvgl.h \
  --font "$LIGHT" -r 0x20-0x7E -o "$OUT/font_light_30.c"
# Big numbers (pairing code, prices, versions): space $ , - . / 0-9 :
$CONV --no-compress --format lvgl --bpp 4 --size 56 --lv-include lvgl.h \
  --font "$LIGHT" -r 0x20,0x24,0x2C-0x3A -o "$OUT/font_light_56.c"

# FontAwesome 5 icons. Keep this list in sync with src/ui/icons.h.
ICONS=0xf1eb,0xf109,0xf1e6,0xf242,0xf130,0xf131,0xf013,0xf120,0xf00c,0xf00d,0xf071,0xf021,0xf290,0xf002,0xf07c,0xf04d,0xf04b,0xf0e7,0xf121,0xf023,0xf0c1,0xf127,0xf186,0xf0d0,0xf53f,0xf185,0xf028,0xf35d,0xf3ed,0xf05a,0xf544
for SIZE in 18 30; do
  $CONV --no-compress --format lvgl --bpp 4 --size $SIZE --lv-include lvgl.h \
    --font "$SRC/FontAwesome5-Solid+Brands+Regular.woff" -r $ICONS \
    -o "$OUT/font_icons_$SIZE.c"
done
ls -la "$OUT"
