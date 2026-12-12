#!/usr/bin/env python3
"""sabrina: build, flash, set up and talk to Sabrina from the terminal.

Run it through the ./sabrina wrapper in the project root. `./sabrina -h` lists commands.
Device facts live in ~/.config/sabrina/device.json (mode 600); the link key lives in the
macOS Keychain. Nothing secret is written to the project folder or printed.
"""
import argparse
import asyncio
import base64
import getpass
import glob
import json
import os
import re
import secrets
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave
import zlib
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from companion import keystore  # noqa: E402

BACKUPS = ROOT / "backups"
LOGS = ROOT / "logs"
SHOTS = ROOT / "screenshots"
HOSTNAME = "sabrina.local"
FACTORY_IMAGE = Path.home() / "Downloads/ESP32-S3-Knob-Touch-LCD-1.8-Demo/Firmware/WX-ESP32S3-KNOB_V1.2.bin"
S3_FLASH_ARGS = ["--flash-mode", "dio", "--flash-freq", "80m", "--flash-size", "16MB"]
COMPANION_FILE = keystore.CONF_DIR / "companion.json"


class SabrinaError(Exception):
    pass


def die(msg):
    print(f"\n  {msg}\n", file=sys.stderr)
    sys.exit(1)


def esptool_path():
    hits = sorted(glob.glob(os.path.expanduser("~/Library/Arduino15/packages/esp32/tools/esptool_py/*/esptool")))
    if not hits:
        die("esptool not found. Is the ESP32 Arduino core installed?")
    return hits[-1]


def run(cmd, **kw):
    print("$ " + " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], **kw)


# ---------------------------------------------------------------- hardware identity

def list_ports():
    """usbmodem first: that is the ESP32-S3's native USB. usbserial is the CH340 (secondary ESP32)."""
    pats = ["/dev/cu.usbmodem*", "/dev/cu.usbserial*", "/dev/cu.wchusbserial*"]
    return [p for pat in pats for p in sorted(glob.glob(pat))]


def wait_for_port(port, timeout=15.0):
    """The S3's native USB disconnects and reconnects on every reset."""
    end = time.time() + timeout
    while not os.path.exists(port) and time.time() < end:
        time.sleep(0.2)
    if not os.path.exists(port):
        raise SabrinaError(f"{port} did not come back. Unplug and re-plug Sabrina.")
    time.sleep(0.5)


# Ports whose chip we put into download mode through the firmware's @bootloader command
# (the USB reset lines don't get through while our firmware runs). Flash those with
# --before no-reset and restart them with the watchdog afterwards.
IN_BOOTLOADER = set()


def chip_id(port, before="default-reset"):
    """Read-only identity check. It briefly resets the chip on that port."""
    extra = ["--no-stub", "--after", "no-reset"] if before == "no-reset" else []
    out = subprocess.run([esptool_path(), "--port", port, "--baud", "115200", "--before", before, *extra, "chip-id"],
                         capture_output=True, text=True).stdout
    chip = re.search(r"^Chip type:\s*(.+)$", out, re.M)
    mac = re.search(r"^MAC:\s*([0-9a-f:]{17})", out, re.M)
    return (chip.group(1).strip() if chip else None), (mac.group(1) if mac else None)


def enter_bootloader_via_firmware(port):
    """Ask the running firmware (Sabrina or Caleb Smart Knob) to restart into ROM download mode."""
    try:
        link = SerialLink(port)
        link.call("@bootloader", timeout=2)
        link.s.close()
    except (SabrinaError, OSError):
        return False
    print("USB reset didn't reach the chip; restarted it into download mode through the firmware instead.")
    time.sleep(1.5)
    wait_for_port(port)
    return True


def find_s3(port=None, allow_new=False):
    """Return (port, mac) of the ESP32-S3, refusing anything else."""
    ports = [port] if port else list_ports()
    if not ports:
        die("No USB serial port found. Is Sabrina plugged in with a data cable?")
    dev = keystore.load_device()
    seen = []
    for p in ports:
        chip, mac = (None, None)
        if "usbmodem" in p and enter_bootloader_via_firmware(p):
            chip, mac = chip_id(p, before="no-reset")
            if chip:
                IN_BOOTLOADER.add(p)
        if not chip:
            chip, mac = chip_id(p)
        seen.append((p, chip, mac))
        if chip and "ESP32-S3" in chip:
            known = dev.get("s3_mac")
            if known and known != mac and not allow_new:
                die(f"{p} is an ESP32-S3 but not the one on record ({known}); got {mac}.\n"
                    "  If this is a different device on purpose, re-run with --new-device.")
            if not known:
                dev["s3_mac"] = mac
                keystore.save_device(dev)
            return p, mac
    for p, chip, mac in seen:
        if chip and "ESP32-S3" not in chip:
            die(f"{p} is connected to the SECONDARY chip ({chip}, {mac}), not the ESP32-S3.\n"
                "  Unplug the USB-C cable at the knob, turn the plug upside down and plug it back in.\n"
                "  The ESP32-S3 shows up as /dev/cu.usbmodem... Nothing was written.")
    die(f"No chip answered on {', '.join(ports)}. Try unplugging and re-plugging Sabrina.")


def verified_backup_for(mac):
    tag = mac.replace(":", "")
    files = sorted(BACKUPS.glob(f"esp32s3_{tag}_full16MB_*.bin"))
    return files[-1] if files else None


def release_bootloader(port):
    """Restart a chip we left in download mode (e.g. after a read-only identity check)."""
    if port in IN_BOOTLOADER:
        subprocess.run([esptool_path(), "--chip", "esp32s3", "--port", port, "--before", "no-reset",
                        "--after", "watchdog-reset", "--no-stub", "chip-id"], capture_output=True)
        IN_BOOTLOADER.discard(port)
        time.sleep(1.5)


# ---------------------------------------------------------------- USB console

# On the ESP32-S3's USB-Serial/JTAG, RTS=1 with DTR=0 resets the chip. macOS raises both lines
# when a port opens; pyserial then applies DTR before RTS, so DTR=0/RTS=0 passes through the
# reset state. DTR=1/RTS=0 never does.
SAFE_DTR, SAFE_RTS = True, False


class SerialLink:
    """USB serial console. Opens without resetting the chip."""

    def __init__(self, port=None):
        import serial
        port = port or next((p for p in list_ports() if "usbmodem" in p), None)
        if not port:
            raise SabrinaError("No USB connection to Sabrina's ESP32-S3 (/dev/cu.usbmodem*).")
        self.port = port
        wait_for_port(port)
        self.s = serial.Serial()
        self.s.port, self.s.baudrate, self.s.timeout = port, 115200, 0.1
        self.s.dtr, self.s.rts = SAFE_DTR, SAFE_RTS
        try:
            self.s.open()
        except serial.SerialException as e:
            raise SabrinaError(f"Can't open {port}: {e}. Is a monitor using it?")
        self.kind = f"USB ({port})"

    def _exchange(self, line, timeout, want=("@@ok ", "@@err ")):
        self.s.reset_input_buffer()
        self.s.write((line + "\n").encode())
        deadline, buf = time.time() + timeout, b""
        while time.time() < deadline:
            buf += self.s.read(4096)
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                text = raw.decode(errors="replace").strip()
                for prefix in want:
                    if text.startswith(prefix):
                        return prefix, text[len(prefix):]
        raise SabrinaError("No reply over USB. Is the Sabrina firmware running on the ESP32-S3?")

    def call(self, line, timeout=5.0):
        prefix, body = self._exchange(line, timeout)
        data = json.loads(body)
        if prefix == "@@err ":
            raise SabrinaError(data.get("error", body))
        return data

    def download(self, start_cmd, chunk_cmd, timeout=10):
        meta = self.call(start_cmd, timeout=timeout)
        blob = bytearray()
        for i in range(meta["chunks"]):
            for _ in range(6):
                try:
                    _, body = self._exchange(f"{chunk_cmd} {i}", 3, want=("@@chunk ",))
                    idx, crc, b64 = body.split(" ", 2)
                    data = base64.b64decode(b64)
                    if int(idx) == i and zlib.crc32(data) == int(crc, 16):
                        blob += data
                        break
                except (SabrinaError, ValueError):
                    pass
            else:
                raise SabrinaError(f"chunk {i} kept failing")
        if format(zlib.crc32(bytes(blob)), "x") != meta["crc"].lower():
            raise SabrinaError("download checksum mismatch")
        return meta, bytes(blob)


# ---------------------------------------------------------------- companion API (when it is running)

def companion_api(method, path, body=None, timeout=10):
    """Talks to a running companion on 127.0.0.1. Returns None if it isn't running."""
    try:
        info = json.loads(COMPANION_FILE.read_text())
    except (OSError, ValueError):
        return None
    req = urllib.request.Request(f"http://127.0.0.1:{info['port']}{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {info['token']}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 503:
            return None  # companion is up but Sabrina isn't linked over Wi-Fi: use USB instead
        raise SabrinaError(json.loads(e.read() or b"{}").get("error", str(e)))
    except (urllib.error.URLError, OSError):
        return None


# ---------------------------------------------------------------- screenshots

def decode_shot(blob):
    if blob[:4] != b"KSH1":
        raise SabrinaError("not a screenshot blob")
    w, h = struct.unpack_from("<HH", blob, 4)
    rows, row, filled = [], bytearray(), 0
    for off in range(8, len(blob), 4):
        run_len, px = struct.unpack_from("<HH", blob, off)
        v = ((px & 0xFF) << 8) | (px >> 8)  # undo LV_COLOR_16_SWAP
        rgb = bytes((((v >> 11) & 0x1F) * 255 // 31, ((v >> 5) & 0x3F) * 255 // 63, (v & 0x1F) * 255 // 31))
        for _ in range(run_len):
            row += rgb
            filled += 1
            if filled == w:
                rows.append(bytes(row))
                row, filled = bytearray(), 0
    if len(rows) != h:
        raise SabrinaError(f"screenshot decoded {len(rows)} rows, expected {h}")
    return w, h, rows


def write_png(path, w, h, rows):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + r for r in rows)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    Path(path).write_bytes(png)


# ---------------------------------------------------------------- build / flash

def cmd_build(args):
    if run([ROOT / "scripts/build.sh"]).returncode:
        die("Build failed (errors above).")


def cmd_ports(args):
    ports = list_ports()
    if not ports:
        print("No USB serial ports found.")
    for p in ports:
        chip, mac = chip_id(p)
        if not chip and "usbmodem" in p and enter_bootloader_via_firmware(p):
            chip, mac = chip_id(p, before="no-reset")
            IN_BOOTLOADER.add(p)
            release_bootloader(p)
        role = "ESP32-S3 (main, flash target)" if chip and "ESP32-S3" in chip else \
               "secondary ESP32 (never flashed)" if chip else "no answer"
        print(f"{p}: {chip or '-'}  {mac or ''}  -> {role}")


def flash_parts():
    b = ROOT / "build" / "sabrina"
    parts = [("0x0", b / "sabrina.ino.bootloader.bin"), ("0x8000", b / "sabrina.ino.partitions.bin"),
             ("0xe000", b / "boot_app0.bin"), ("0x10000", b / "sabrina.ino.bin")]
    missing = [str(p) for _, p in parts if not p.exists()]
    if missing:
        die("Build output missing (run ./sabrina build first): " + ", ".join(missing))
    return parts


def write_flash(port, items, label):
    """items: [(offset, file)]. Tries 460800 baud, falls back to 115200."""
    for baud in ("460800", "115200"):
        before, after = ("no-reset", "watchdog-reset") if port in IN_BOOTLOADER else ("default-reset", "hard-reset")
        if not os.path.exists(port):
            print("Sabrina's USB dropped out. Waiting up to 30 s for it to come back (keep the cable still)...")
            try:
                wait_for_port(port, 30)
            except SabrinaError:
                break
        cmd = [esptool_path(), "--chip", "esp32s3", "--port", port, "--baud", baud,
               "--before", before, "--after", after, "write-flash", "-z", *S3_FLASH_ARGS]
        for off, f in items:
            cmd += [off, str(f)]
        if run(cmd).returncode == 0:
            IN_BOOTLOADER.discard(port)
            print(f"\n{label}: written and verified by esptool at {baud} baud.")
            return
        print(f"\nWrite at {baud} baud failed; retrying slower...", flush=True)
    die("Flashing did not complete. The USB link kept dropping (check the cable is pushed fully in and not\n"
        "  moving). The chip's ROM download mode can't be damaged: run ./sabrina deploy again, or\n"
        "  ./sabrina restore with a backup (see docs/RECOVERY.md).")


def cmd_flash(args):
    parts = flash_parts()
    port, mac = find_s3(args.port, args.new_device)
    backup = verified_backup_for(mac)
    if not backup and not args.skip_backup_check:
        release_bootloader(port)
        die(f"No verified backup of this ESP32-S3 ({mac}) in backups/. Run ./sabrina backup first.")
    print(f"Target: ESP32-S3 {mac} on {port}" + (f"; backup on file: {backup.name}" if backup else ""))
    write_flash(port, parts, "Sabrina firmware")
    return port


def open_quiet(port):
    import serial
    wait_for_port(port)
    s = serial.Serial()
    s.port, s.baudrate, s.timeout = port, 115200, 0.1
    s.dtr, s.rts = SAFE_DTR, SAFE_RTS
    s.open()
    return s


def read_until_ready(port, seconds, reset):
    """Print serial output; return (saw_ready, problems). Survives USB re-enumeration."""
    import serial
    s = open_quiet(port)
    if reset:  # DTR low, then RTS high = reset; release with DTR low = normal boot
        s.dtr = False
        s.rts = True
        time.sleep(0.15)
        s.rts = False
        s.close()
        time.sleep(0.6)
        s = open_quiet(port)
    patterns = {"crash": r"Guru Meditation|abort\(\) was called|Backtrace:|panic'ed",
                "watchdog": r"(Task|Interrupt) watchdog got triggered|rst:0x[0-9a-f]+ \((?:TG|RTC)WDT",
                "brownout": r"Brownout detector", "psram": r"PSRAM.*(fail|not found)|E \(\d+\) (quad_)?psram"}
    problems, saw_ready, buf = set(), False, b""
    deadline = time.time() + seconds
    try:
        while time.time() < deadline:
            try:
                buf += s.read(4096)
            except (serial.SerialException, OSError):
                print(f"[{datetime.now():%H:%M:%S}] (USB reconnecting...)", flush=True)
                s.close()
                time.sleep(0.5)
                try:
                    s = open_quiet(port)
                except SabrinaError:
                    continue
                continue
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                line = raw.decode(errors="replace").rstrip()
                print(f"[{datetime.now():%H:%M:%S}] {line}", flush=True)
                for name, pat in patterns.items():
                    if re.search(pat, line):
                        problems.add(name)
                if line.startswith("@@ready"):
                    saw_ready = True
    except KeyboardInterrupt:
        pass
    finally:
        s.close()
    return saw_ready, problems


def cmd_monitor(args):
    ports = [args.port] if args.port else list_ports()
    if not ports:
        die("No USB serial port found.")
    _, problems = read_until_ready(ports[0], args.seconds, args.reset)
    if problems:
        print(f"\nProblems spotted in the log: {', '.join(sorted(problems))}")


def summarize_status(st):
    w, m, t, ui, hw, cfg = st["wifi"], st["mac"], st["time"], st["ui"], st["hardware"], st["config"]
    print(f"Sabrina {st['fw']} (built {st['built']}), up {st['uptime_s']} s, last reset: {st['reset']}")
    print(f"Screen: {ui['screen']}; theme {cfg['theme']}, brightness {cfg['brightness']}%; "
          f"last frame {ui['last_frame_ms']} ms (max {ui['max_frame_ms']} ms)")
    print(f"Hardware: touch {'ok' if hw['touch'] else 'not detected'}, haptics {'ok' if hw['haptics'] else 'not detected'}, "
          f"mic {'ok' if hw['mic'] else 'not detected'}; supply rail {st['supply_v']:.2f} V")
    print(f"Memory: {st['heap_kb']} KB internal free (lowest {st['heap_min_kb']} KB), {st['psram_kb']} KB PSRAM free")
    wifi = "not set up" if not w["configured"] else (f"connected to {w['ssid']} as {w['ip']} ({w['rssi']} dBm)"
                                                     if w["connected"] else "configured, not connected")
    print(f"Wi-Fi: {wifi}")
    mac = "not paired" if not m["paired"] else (f"paired with {m['name']}; " +
                                                ("linked (encrypted)" if m["linked"] else "not linked"))
    print(f"Mac: {mac}")
    when = datetime.fromtimestamp(t["epoch"]).strftime("%a %b %d %I:%M %p") if t.get("epoch") else "not set"
    print(f"Time: {when} (source: {t['source'] or 'none'})")


def cmd_deploy(args):
    if not args.no_build:
        cmd_build(args)
    api = companion_api("POST", "/api/firmware-status", {"stage": "flashing"}, timeout=3)
    port = cmd_flash(args)
    time.sleep(1.0)
    print("\nRebooting and watching the boot log...")
    saw_ready, problems = read_until_ready(port, 20, reset=True)
    if problems:
        die(f"Firmware booted with problems: {', '.join(sorted(problems))}. See the log above.")
    try:
        st = SerialLink(port).call("@status")
    except SabrinaError:
        die("The firmware is not answering after the flash. See the log above.")
    if not saw_ready:
        print("(Missed the boot banner while USB reconnected, but the firmware is answering.)")
    summarize_status(st)
    if api is not None:
        companion_api("POST", "/api/firmware-status", {"stage": "done", "fw": st["fw"]}, timeout=3)
    print("\nDeploy finished.")


def cmd_backup(args):
    port, mac = find_s3(args.port, args.new_device)
    BACKUPS.mkdir(exist_ok=True)
    out = BACKUPS / f"esp32s3_{mac.replace(':', '')}_full16MB_{datetime.now():%Y%m%d-%H%M%S}.bin"
    part = Path(str(out) + ".part")
    before = "no-reset" if port in IN_BOOTLOADER else "default-reset"
    print(f"Backing up all 16 MB of the ESP32-S3 {mac} on {port} (read-only, about 2 minutes)...")
    rc = run([esptool_path(), "--chip", "esp32s3", "--port", port, "--before", before, "--after", "no-reset",
              "read-flash", "0", "0x1000000", part]).returncode
    if rc == 0:
        rc = run([esptool_path(), "--chip", "esp32s3", "--port", port, "--before", "no-reset",
                  "--after", "watchdog-reset", "verify-flash", "0x0", part]).returncode
    IN_BOOTLOADER.discard(port)
    if rc:
        part.unlink(missing_ok=True)
        die("Backup failed; nothing was written to the device.")
    part.rename(out)
    digest = subprocess.run(["shasum", "-a", "256", out.name], cwd=BACKUPS, capture_output=True, text=True).stdout
    with open(BACKUPS / "SHA256SUMS.txt", "a") as f:
        f.write(digest)
    print(f"\nBACKUP VERIFIED (on-chip MD5): {out}")


def cmd_restore(args):
    img = Path(args.image).expanduser()
    if not img.exists():
        die(f"No such file: {img}")
    head = img.read_bytes()[:16]
    if len(head) < 16 or head[0] != 0xE9 or struct.unpack_from("<H", head, 12)[0] != 9:
        die(f"{img.name} doesn't start with an ESP32-S3 boot image (written at 0x0). Refusing.")
    if not args.yes:
        die(f"This overwrites the ESP32-S3 with {img.name}. Re-run with --yes to confirm.")
    port, mac = find_s3(args.port, args.new_device)
    write_flash(port, [("0x0", img)], f"Restore of {img.name}")


# ---------------------------------------------------------------- setup / pairing

def mac_display_name():
    name = subprocess.run(["scutil", "--get", "ComputerName"], capture_output=True, text=True).stdout.strip()
    name = name.replace("’", "'").encode("ascii", "ignore").decode() or "Mac"
    return name[:40]


def cmd_setup(args):
    if not sys.stdin.isatty():
        die("Run ./sabrina setup in your own Terminal: it asks for the Wi-Fi password and the code on Sabrina's screen.")
    link = SerialLink(args.port)
    st = link.call("@status")
    dev = keystore.load_device()
    if not dev.get("s3_mac"):
        die("Run ./sabrina ports first so the ESP32-S3 is identified.")
    print("Sabrina setup (USB). Nothing typed here is shown or saved in the project.\n")
    if not args.pair_only:
        current = st["wifi"].get("ssid") if st["wifi"]["configured"] else None
        ssid = input(f"Wi-Fi network name (2.4 GHz){f' [{current}]' if current else ''}: ").strip() or current
        if ssid:
            pw = getpass.getpass(f"Password for {ssid} (hidden, Enter for an open network): ")
            link.call("@wifi " + json.dumps({"ssid": ssid, "pass": pw}, separators=(",", ":")))
            pw = None
            print("Saved on Sabrina; she is joining the network.")
    link.call("@pair-begin")
    key = secrets.token_bytes(32)
    name = mac_display_name()
    for attempt in range(3):
        code = input("\nType the 6-digit code shown on Sabrina's screen: ").replace(" ", "").strip()
        try:
            link.call("@pair-finish " + json.dumps({"code": code, "key": key.hex(), "mac": name}, separators=(",", ":")))
            break
        except SabrinaError as e:
            print(f"  {e}")
            if "cancelled" in str(e) or "expired" in str(e):
                die("Pairing stopped. Run ./sabrina setup --pair-only to try again.")
    else:
        die("Pairing failed.")
    keystore.set_key(key, dev)
    dev["mac_name"] = name
    dev["paired_at"] = datetime.now().isoformat(timespec="seconds")
    keystore.save_device(dev)
    key = None
    print(f"\nPaired. The link key is in your macOS Keychain (\"{keystore.SERVICE}\") and on Sabrina only.")
    for _ in range(20):
        st = link.call("@status")
        if st["wifi"]["connected"]:
            dev["ip"] = st["wifi"]["ip"]
            keystore.save_device(dev)
            print(f"Sabrina is on Wi-Fi as {st['wifi']['ip']} ({HOSTNAME}). Next: ./sabrina companion")
            return
        time.sleep(1)
    print("Sabrina hasn't joined Wi-Fi yet. Check the network name/password (2.4 GHz only) and run ./sabrina status.")


def cmd_unpair(args):
    try:
        SerialLink(args.port).call("@unpair" + (" all" if args.forget_wifi else ""))
        print("Sabrina forgot this Mac" + (" and the Wi-Fi network." if args.forget_wifi else "."))
    except SabrinaError as e:
        print(f"Couldn't reach Sabrina over USB ({e}); removing the Mac's copy anyway.")
        print("  Sabrina will refuse this Mac from now on because the key is gone from the Keychain;")
        print("  run ./sabrina unpair again over USB to wipe her copy too.")
    keystore.delete_key()
    dev = keystore.load_device()
    dev.pop("paired_at", None)
    keystore.save_device(dev)
    print("Link key removed from the macOS Keychain.")


# ---------------------------------------------------------------- talking to the device

def parse_settings(pairs):
    patch = {}
    for p in pairs:
        if "=" not in p:
            die(f"Expected key=value, got '{p}'")
        k, v = p.split("=", 1)
        if v.lower() in ("true", "on", "yes"):
            v = True
        elif v.lower() in ("false", "off", "no"):
            v = False
        elif re.fullmatch(r"-?\d+", v):
            v = int(v)
        patch[k] = v
    return patch


def via_companion_or_usb(method, path, body, usb_line):
    r = companion_api(method, path, body)
    if r is not None:
        return r, "companion (Wi-Fi)"
    return SerialLink().call(usb_line), "USB"


def cmd_status(args):
    try:
        st, via = via_companion_or_usb("GET", "/api/device", None, "@status")
    except SabrinaError as e:
        die(str(e))
    print(f"Connected via {via}")
    summarize_status(st)


def cmd_set(args):
    patch = parse_settings(args.pairs) if args.pairs else json.loads(args.json)
    try:
        cfg, via = via_companion_or_usb("POST", "/api/config", patch,
                                        "@config " + json.dumps(patch, separators=(",", ":")))
    except SabrinaError as e:
        die(f"Rejected: {e}")
    print(f"Applied via {via}: {json.dumps(cfg)}")


def cmd_ui(args):
    msg = json.loads(args.json)
    try:
        r, via = via_companion_or_usb("POST", "/api/ui", msg, "@ui " + json.dumps(msg, separators=(",", ":")))
    except SabrinaError as e:
        die(str(e))
    print(f"Sent via {via}")


def cmd_shot(args):
    link = SerialLink(args.port)
    meta, blob = link.download("@shot", "@shot-chunk")
    link.call("@shot-free")
    w, h, rows = decode_shot(blob)
    SHOTS.mkdir(exist_ok=True)
    out = Path(args.out) if args.out else SHOTS / f"sabrina_{datetime.now():%Y%m%d-%H%M%S}.png"
    write_png(out, w, h, rows)
    print(f"Saved {w}x{h} LVGL frame (what the firmware drew, not a camera photo): {out}")


def cmd_mic_test(args):
    link = SerialLink(args.port)
    print(f"Recording {args.ms} ms from Sabrina's microphone... speak now.")
    meta, pcm = link.download(f"@mic-test {args.ms}", "@mic-chunk", timeout=args.ms / 1000 + 5)
    LOGS.mkdir(exist_ok=True)
    out = LOGS / f"mic-test_{datetime.now():%Y%m%d-%H%M%S}.wav"
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(meta["rate"])
        w.writeframes(pcm)
    import array
    a = array.array("h", pcm)
    rms = (sum(x * x for x in a) / max(1, len(a))) ** 0.5
    print(f"Got {len(a) / meta['rate']:.2f} s, peak {meta['peak']} / 32767, RMS {rms:.0f}. Saved {out}")
    if args.transcribe:
        from companion.voice import transcribe
        print("Transcript:", transcribe(str(out)) or "(nothing recognised)")


def cmd_api_key(args):
    from companion import llm
    if args.remove:
        llm.delete_key()
        print("Removed Sabrina's Anthropic API key from the macOS Keychain.")
        return
    if not sys.stdin.isatty():
        die("Run ./sabrina api-key in your own Terminal: it asks for the key with hidden input.")
    print("Paste your Anthropic API key (it stays hidden; stored only in the macOS Keychain,")
    print("service 'sabrina-anthropic'; never sent to the device, the project or logs).")
    key = getpass.getpass("API key: ").strip()
    if not key.startswith("sk-ant-") or len(key) < 40:
        die("That doesn't look like an Anthropic API key (they start with sk-ant-). Nothing saved.")
    if key.startswith("sk-ant-admin"):
        die("That's an Admin API key. Sabrina needs a normal API key for Claude requests. Nothing saved.")
    llm.set_key(key)
    key = None
    print("Saved. Checking access...")
    cmd_api_check(args)


def cmd_api_check(args):
    import asyncio
    from companion import llm
    r = asyncio.run(llm.check_access())
    if not r["ok"]:
        die(f"API check failed: {r['error']}")
    print(f"The key works and can see {r['available']} models.")
    for role, (mid, ok) in r["models"].items():
        print(f"  {role:<6} {mid:<20} {'available' if ok else 'NOT available to this key'}")
    v = asyncio.run(llm.verify_call())
    print(f"Test request to {llm.FAST}: replied {v['reply']!r} in {v['latency_ms']} ms (estimated cost ${v['cost_usd']:.6f}).")
    s = llm.usage_summary()
    print(f"Monthly limit ${s['limit_usd']:.2f}; Sabrina has used about ${s['month_usd']:.4f} this month (estimate).")
    print("Note: a normal API key can't read your credit balance; see docs/CLAUDE_USAGE.md.")


def cmd_api_limit(args):
    from companion import llm
    c = llm.save_conf({"monthly_limit_usd": args.usd})
    print(f"Sabrina's monthly API limit is now ${c['monthly_limit_usd']:.2f}.")


def cmd_dashboard(args):
    try:
        info = json.loads(COMPANION_FILE.read_text())
    except (OSError, ValueError):
        die("The companion isn't running. Start it with ./sabrina companion")
    subprocess.run(["open", f"http://127.0.0.1:{info['port']}/?t={info['token']}"])


def cmd_companion(args):
    from companion.main import main as companion_main
    companion_main(args)


def main():
    ap = argparse.ArgumentParser(prog="sabrina", description="Build, flash, set up and talk to Sabrina.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_):
        p = sub.add_parser(name, help=help_)
        p.set_defaults(fn=fn)
        p.add_argument("--port", help="serial port (default: auto)")
        return p

    add("build", cmd_build, "compile the firmware")
    add("ports", cmd_ports, "identify the chips on the USB ports (read-only)")
    for name, fn, h in (("flash", cmd_flash, "flash the built firmware to the ESP32-S3"),
                        ("deploy", cmd_deploy, "build + flash + check the boot + status")):
        p = add(name, fn, h)
        p.add_argument("--new-device", action="store_true")
        p.add_argument("--skip-backup-check", action="store_true")
        if name == "deploy":
            p.add_argument("--no-build", action="store_true", help="flash the existing build")
    p = add("monitor", cmd_monitor, "show the serial log")
    p.add_argument("--seconds", type=float, default=15)
    p.add_argument("--reset", action="store_true", help="reset first to see the boot log")
    p = add("backup", cmd_backup, "read all 16 MB of the ESP32-S3 into backups/ (read-only)")
    p.add_argument("--new-device", action="store_true")
    p = add("restore", cmd_restore, "write a full 16 MB image back to the ESP32-S3")
    p.add_argument("image")
    p.add_argument("--yes", action="store_true")
    p.add_argument("--new-device", action="store_true")
    p = add("setup", cmd_setup, "Wi-Fi + pair this Mac over USB (interactive)")
    p.add_argument("--pair-only", action="store_true")
    p = add("unpair", cmd_unpair, "forget this Mac on the device and in the Keychain")
    p.add_argument("--forget-wifi", action="store_true")
    add("status", cmd_status, "show live device status")
    p = add("set", cmd_set, "change runtime settings, e.g. theme=violet brightness=60")
    p.add_argument("pairs", nargs="*")
    p.add_argument("--json", default="{}")
    p = add("ui", cmd_ui, "send a UI message (testing), e.g. '{\"t\":\"assist\",\"state\":\"thinking\"}'")
    p.add_argument("json")
    p = add("shot", cmd_shot, "save what the screen is drawing as a PNG (USB)")
    p.add_argument("--out")
    p = add("mic-test", cmd_mic_test, "record from the device microphone to a WAV (USB)")
    p.add_argument("--ms", type=int, default=3000)
    p.add_argument("--transcribe", action="store_true")
    p = add("api-key", cmd_api_key, "store Sabrina's Anthropic API key in the macOS Keychain (hidden input)")
    p.add_argument("--remove", action="store_true")
    add("api-check", cmd_api_check, "check which models the key can use + one tiny test request")
    p = add("api-limit", cmd_api_limit, "set Sabrina's monthly API spending limit in USD")
    p.add_argument("usd", type=float)
    add("dashboard", cmd_dashboard, "open the running companion's dashboard in your browser")
    p = add("companion", cmd_companion, "run the Mac companion (dashboard, voice, Claude sessions)")
    p.add_argument("--no-open", action="store_true", help="don't open the dashboard in the browser")
    args = ap.parse_args()
    try:
        args.fn(args)
    except SabrinaError as e:
        die(str(e))


if __name__ == "__main__":
    main()
