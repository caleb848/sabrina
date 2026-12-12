"""Where the Mac keeps what it knows about the device.

- The 32-byte link key lives in the macOS Keychain (service "sabrina-link"), never on disk.
- Non-secret facts (chip MACs, last IP, paired Mac name) live in ~/.config/sabrina/device.json (mode 600).
"""
import json
import os
from pathlib import Path

import keyring

SERVICE = "sabrina-link"
CONF_DIR = Path.home() / ".config" / "sabrina"
DEVICE_FILE = CONF_DIR / "device.json"


def load_device() -> dict:
    try:
        return json.loads(DEVICE_FILE.read_text())
    except (OSError, ValueError):
        return {}


def save_device(dev: dict) -> None:
    CONF_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = DEVICE_FILE.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(dev, f, indent=2)
    os.replace(tmp, DEVICE_FILE)


def _account(dev: dict) -> str:
    return dev.get("s3_mac", "sabrina")


def get_key(dev: dict | None = None) -> bytes | None:
    dev = dev if dev is not None else load_device()
    hexkey = keyring.get_password(SERVICE, _account(dev))
    return bytes.fromhex(hexkey) if hexkey else None


def set_key(key: bytes, dev: dict | None = None) -> None:
    dev = dev if dev is not None else load_device()
    keyring.set_password(SERVICE, _account(dev), key.hex())


def delete_key(dev: dict | None = None) -> None:
    dev = dev if dev is not None else load_device()
    try:
        keyring.delete_password(SERVICE, _account(dev))
    except keyring.errors.PasswordDeleteError:
        pass
