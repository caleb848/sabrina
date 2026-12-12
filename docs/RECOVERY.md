# Backups, recovery and going back to the old firmware

## What is on disk

| File | What it is |
|---|---|
| `backups/esp32s3_44bd8d79c464_full16MB_20261211-014530.bin` | All 16 MB of the ESP32-S3 as it came from Waveshare (factory firmware). |
| `backups/esp32s3_44bd8d79c464_full16MB_20261211-230805_caleb-smart-knob-1.0.0.bin` | All 16 MB of the ESP32-S3 right before Sabrina was flashed (Caleb Smart Knob 1.0.0 with its settings). |
| `backups/secondary-esp32-u4wdh_483fdad495a0_full4MB_20261211-010455.bin` | The secondary ESP32 (never written by us). |
| `backups/SHA256SUMS.txt` | Checksums. `cd backups && shasum -a 256 -c SHA256SUMS.txt` |
| `~/Downloads/ESP32-S3-Knob-Touch-LCD-1.8-Demo/Firmware/WX-ESP32S3-KNOB_V1.2.bin` | Waveshare's own factory image for the ESP32-S3. |

Every backup was checked against the chip's own MD5 (`esptool verify-flash`) before it got its final name. `backups/` is git-ignored, so keep a copy somewhere else too.

## Put something else back on the ESP32-S3

```sh
./sabrina restore backups/esp32s3_44bd8d79c464_full16MB_20261211-230805_caleb-smart-knob-1.0.0.bin --yes   # last night's knob firmware
./sabrina restore backups/esp32s3_44bd8d79c464_full16MB_20261211-014530.bin --yes                          # Waveshare factory
./sabrina deploy                                                                                            # Sabrina again
```

`restore` refuses files that aren't ESP32-S3 boot images, and refuses any port that doesn't lead to the recorded ESP32-S3 (`44:bd:8d:79:c4:64`). A full restore also brings back that image's saved settings and Wi-Fi (the Caleb Smart Knob image has none).

## If Sabrina looks dead after a flash

1. Unplug and replug USB-C at the knob. Then run `./sabrina monitor --seconds 15 --reset` and read the log.
2. If `./sabrina ports` shows only `/dev/cu.usbserial-*` ("secondary ESP32"), the plug is the wrong way up. Turn it over: the ESP32-S3 appears as `/dev/cu.usbmodem*`.
3. If the ESP32-S3 doesn't answer at all, hold the board's **BOOT** button while plugging in, release it, then run `./sabrina restore ... --yes` or `./sabrina deploy`. ROM download mode lives in the chip and can't be erased by a bad flash.
4. Bad settings can't brick it: invalid saved settings are ignored at boot.

## Wi-Fi and pairing

- `./sabrina unpair` makes Sabrina and the Keychain both forget this Mac (Wi-Fi is kept). `./sabrina unpair --forget-wifi` also forgets the network.
- `./sabrina setup` pairs again (and optionally re-enters Wi-Fi).
- Lost the Mac? Plug Sabrina into any Mac with this project and run `./sabrina unpair` over USB. A new pairing replaces the old key, and the lost Mac's key stops working immediately.

## The secondary ESP32

Never written by these tools. If it ever needs recovery, its backup and Waveshare's image (`ESP32-KNOB_ESP32_0.bin`) are listed above. Writing it is a deliberate manual `esptool --chip esp32` step with the plug in the secondary orientation.
