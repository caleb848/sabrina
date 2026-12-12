# Power: why the screen goes dark when USB is unplugged

## What we know (checked)

- The ESP32-S3 board's own schematic (Waveshare's `ESP32-S3-Knob-Touch-LCD-1.8-schematic`) runs everything from a **5 V rail** that comes in through the 10-pin board-to-board connector (CN1) from the base board. A TLV62569 makes 3.3 V from it.
- The battery socket, charger and power button are on the **base board**, which isn't in the published schematic.
- GPIO 1 ("BATT_ADC") measures the **5 V rail** through a 10k/10k divider, not a battery cell. On USB it reads 4.80-4.86 V. Firmware can't tell from this pin whether a battery exists.
- Waveshare sells the board **with** a 3.7 V 102035 lithium cell (about 800 mAh, "assembled before shipment") and **without** one (`-EN` / `B-EN` part names). The wiki calls the socket both "MX1.25" and "PH1.25"; it's a small 2-pin plug.
- The screen going dark the instant USB is removed is what a board **without a battery** does. A flat battery would do the same.

## The three cases

| Case | Works? |
|---|---|
| A. USB power from any source (Mac, wall adapter, power bank) but **no data cable to the Mac** | **Yes.** Sabrina only needs Wi-Fi to talk to the Mac. Plug her into a USB-C wall adapter or power bank and she links over Wi-Fi as usual. Flashing still needs the data cable, unless OTA is added later. |
| B. **No USB cable at all** | Only with a working battery fitted. |
| C. No power source at all | Impossible. |

## What to do

1. **Now:** use any USB-C phone charger or power bank for cable-free-from-the-Mac use. Some power banks switch off when the current draw is low. If yours does, use one with an "always on" / low-current mode.
2. **Check for a battery** (physical, about 2 minutes): open the back cover and look for a flat silver pouch cell on a small 2-pin plug. Also check your order for the `-EN` name, which means no battery.
3. **Only if there is no battery** and you want one: use Waveshare's own matched cell. Don't buy a random cell. Before plugging any cell in, check the socket's polarity marking against the cell's red (+) and black (-) wires, because small 2-pin JST-style cells are often wired the opposite way. Never bypass the charger or protection circuit. Ask me to look at photos of the board and the cell before connecting anything.
4. Once a battery is in, test: unplug USB, press the power button, and see whether the screen stays on. Measure runtime from full: the firmware's uptime counter at shutdown gives the number. Wi-Fi on with the screen on will probably last a few hours on 800 mAh, but that's an estimate until measured.
