#!/usr/bin/env bash
# Compile the Sabrina firmware into build/sabrina. The sketch's own lv_conf.h is handed to
# LVGL via LV_CONF_PATH so the library and the sketch compile against the same settings.
set -euo pipefail
source "$(dirname "$0")/env.sh"
# A per-build stamp (only status.cpp includes it, so it costs one small recompile).
printf '#pragma once\n#define BUILD_STAMP "%s"\n' "$(date '+%Y-%m-%d %H:%M:%S')" > "$SKETCH_DIR/src/app/build_info.h"
echo "Building Sabrina for ESP32-S3 (16 MB flash, 8 MB OPI PSRAM)..."
cli compile --fqbn "$FQBN" --build-path "$BUILD_DIR" --warnings default \
  --build-property "compiler.c.extra_flags=-DLV_CONF_PATH=$SKETCH_DIR/lv_conf.h" \
  --build-property "compiler.cpp.extra_flags=-DLV_CONF_PATH=$SKETCH_DIR/lv_conf.h" \
  "$SKETCH_DIR"
echo "Firmware: $BUILD_DIR/sabrina.ino.bin"
