# Shared settings for all project scripts. Source this file; don't run it.
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
cli() { arduino-cli --config-file "$PROJECT_DIR/arduino-cli.yaml" "$@"; }
# ESP32-S3R8 on the Waveshare Knob: 16 MB flash (DIO 80 MHz, as in Waveshare's ESP-IDF
# sdkconfig), 8 MB octal PSRAM, 240 MHz. The Mac reaches the S3 through its native
# USB-Serial/JTAG (/dev/cu.usbmodem*), so Serial goes there (CDC on boot).
# Partitions match Waveshare's factory layout: 2 x 3 MB app slots (OTA-ready), FAT, coredump.
FQBN="esp32:esp32:esp32s3:FlashSize=16M,FlashMode=dio,PSRAM=opi,PartitionScheme=app3M_fat9M_16MB,CPUFreq=240,USBMode=hwcdc,CDCOnBoot=cdc,UploadMode=default,EraseFlash=none,DebugLevel=info,UploadSpeed=921600"
ESPTOOL="$(ls -d "$HOME"/Library/Arduino15/packages/esp32/tools/esptool_py/*/esptool 2>/dev/null | tail -1)"
SKETCH_DIR="$PROJECT_DIR/firmware/sabrina"
BUILD_DIR="$PROJECT_DIR/build/sabrina"
