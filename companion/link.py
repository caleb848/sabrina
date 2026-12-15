"""The Mac end of the encrypted device link (protocol: docs/PROTOCOL.md).

Handshake (plain JSON frames): hello{n} -> challenge{n, proof} -> auth{proof}. Each proof is
HMAC-SHA256(pairing key, label || mac_nonce || device_nonce), so both sides prove they hold the
key without sending it. Afterwards every frame is AES-256-GCM: [kind][ciphertext][16-byte tag],
nonce = 4 zero bytes + 64-bit frame counter (per direction, implicit), AAD = kind.
"""
import asyncio
import hashlib
import hmac
import json
import os
import struct

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PORT = 4520
KIND_JSON, KIND_AUDIO, KIND_STREAM = 1, 2, 3  # 3 = hands-free mic stream
MAX_FRAME = 4096


class LinkError(Exception):
    pass


def _mac(key: bytes, label: str, nc: bytes, nd: bytes) -> bytes:
    return hmac.new(key, label.encode() + nc + nd, hashlib.sha256).digest()


def _iv(counter: int) -> bytes:
    return b"\0\0\0\0" + struct.pack(">Q", counter)


class DeviceLink:
    def __init__(self, key: bytes, mac_name: str = "Mac"):
        if len(key) != 32:
            raise ValueError("link key must be 32 bytes")
        self._key = key
        self.mac_name = mac_name
        self.reader = self.writer = None
        self.host = None
        self.fw = None
        self._send_lock = asyncio.Lock()

    async def connect(self, hosts, timeout: float = 6.0):
        last = None
        for host in [h for h in hosts if h]:
            try:
                self.reader, self.writer = await asyncio.wait_for(asyncio.open_connection(host, PORT), timeout)
                self.host = self.writer.get_extra_info("peername")[0]
                await asyncio.wait_for(self._handshake(), timeout)
                return self.host
            except (OSError, asyncio.TimeoutError, LinkError) as e:
                last = e
                await self.close()
        raise LinkError(f"can't reach Sabrina ({last})")

    async def _read_frame(self) -> bytes:
        hdr = await self.reader.readexactly(2)
        n = struct.unpack(">H", hdr)[0]
        if not 0 < n <= MAX_FRAME:
            raise LinkError("bad frame length")
        return await self.reader.readexactly(n)

    def _write_frame(self, payload: bytes):
        self.writer.write(struct.pack(">H", len(payload)) + payload)

    async def _handshake(self):
        nc = os.urandom(16)
        self._write_frame(json.dumps({"t": "hello", "v": 1, "n": nc.hex()}).encode())
        await self.writer.drain()
        msg = json.loads(await self._read_frame())
        if msg.get("t") == "error":
            raise LinkError(f"device refused: {msg.get('reason')}")
        if msg.get("t") != "challenge":
            raise LinkError("unexpected handshake reply")
        nd = bytes.fromhex(msg["n"])
        if not hmac.compare_digest(bytes.fromhex(msg["proof"]), _mac(self._key, "SABRINA1 dev", nc, nd)):
            raise LinkError("device failed to prove it holds our key (not the paired Sabrina?)")
        self.fw = msg.get("fw")
        self._write_frame(json.dumps({"t": "auth", "proof": _mac(self._key, "SABRINA1 mac", nc, nd).hex()}).encode())
        await self.writer.drain()
        self._tx = AESGCM(_mac(self._key, "SABRINA1 c2d", nc, nd))
        self._rx = AESGCM(_mac(self._key, "SABRINA1 d2c", nc, nd))
        self._tx_ctr = self._rx_ctr = 0

    async def send(self, kind: int, data: bytes):
        async with self._send_lock:
            ct = self._tx.encrypt(_iv(self._tx_ctr), data, bytes([kind]))
            self._tx_ctr += 1
            self._write_frame(bytes([kind]) + ct)
            await self.writer.drain()

    async def send_json(self, obj: dict):
        await self.send(KIND_JSON, json.dumps(obj, separators=(",", ":"), ensure_ascii=True).encode())

    async def recv(self):
        """Returns (kind, payload). For JSON frames the payload is the decoded dict."""
        frame = await self._read_frame()
        if len(frame) < 17:
            raise LinkError("short frame")
        kind = frame[0]
        try:
            plain = self._rx.decrypt(_iv(self._rx_ctr), frame[1:], bytes([kind]))
        except Exception:
            raise LinkError("frame failed authentication (tampered or out of order)")
        self._rx_ctr += 1
        return (kind, json.loads(plain)) if kind == KIND_JSON else (kind, plain)

    async def close(self):
        if self.writer:
            self.writer.close()
            try:
                await self.writer.wait_closed()
            except Exception:
                pass
        self.reader = self.writer = None
