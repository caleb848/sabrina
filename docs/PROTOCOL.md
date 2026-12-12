# Device link protocol (v1)

The Mac connects to the device: `sabrina.local` (mDNS, service `_sabrina._tcp`) or the last known IP, TCP port **4520**. The Mac has no listening network port, so nothing on it is exposed. The device accepts one session at a time and only on the LAN; it is never port-forwarded or tunnelled.

## Framing

Every frame is `[u16 big-endian length][payload]`, with a payload of at most 4096 bytes.

## Handshake (plain JSON frames)

```
Mac    -> {"t":"hello","v":1,"n":"<16 random bytes, hex>"}                       (nc)
Device -> {"t":"challenge","n":"<16 random bytes, hex>","proof":"<hex>","fw":"0.1.0"} (nd)
Mac    -> {"t":"auth","proof":"<hex>"}
```

- `K` is the 32-byte pairing key: on the device in NVS, on the Mac in the Keychain (`sabrina-link`).
- Device proof = HMAC-SHA256(K, `"SABRINA1 dev"` ‖ nc ‖ nd). Mac proof = HMAC-SHA256(K, `"SABRINA1 mac"` ‖ nc ‖ nd). Both sides compare in constant time, so the key never crosses the network.
- Session keys: `k_c2d` = HMAC(K, `"SABRINA1 c2d"` ‖ nc ‖ nd), `k_d2c` = HMAC(K, `"SABRINA1 d2c"` ‖ nc ‖ nd).
- A failed handshake closes the socket. Five failures within 60 s lock the device's port for 60 s. An unpaired device refuses everyone.

## Encrypted frames

Payload = `[kind u8][AES-256-GCM ciphertext][16-byte tag]`.

- Nonce = 4 zero bytes + a 64-bit big-endian frame counter. The counter is per direction, starts at 0 and is never sent.
- AAD = the kind byte.
- Any frame that fails authentication (tampered, replayed, reordered) drops the session.
- Kinds: `1` = JSON object, `2` = 16 kHz 16-bit mono PCM (push-to-talk audio).
- The device uses the ESP32-S3 hardware AES through mbedtls. The Mac uses `cryptography`'s AESGCM.

## Liveness

- The Mac sends `{"t":"ping","epoch":<unix>}` every 2 s. The device answers `pong` and uses `epoch` as its clock until NTP syncs.
- The device sends `status` every 5 s.
- Either side drops the session after 8 s of silence, and the Mac reconnects with backoff (1 s up to 8 s). Mac sleep, Wi-Fi drops and router reboots all recover through this.

## Messages: Mac to device

| `t` | Fields | Effect |
|---|---|---|
| `ping` | `epoch` | keep-alive + clock |
| `config` | `id`, `patch` | runtime setting change, answered with `config.result {id, ok, error?, config}` |
| `assist` | `state` (idle, thinking, working, done, error, updating), `title`, `detail`, `progress` (-1 = spinner) | Home screen state |
| `voice.ack` | `text` | shows what was heard while thinking |
| `card` | `header`, `items[] {title, value, unit, meta}`, `text` | result card (knob scrolls, tap opens on the Mac) |
| `approval` | `id`, `kicker`, `title`, `detail`, `approve`, `deny`, `danger` | approval card; Deny is preselected |
| `approval.close` | `id` | closes it (answered elsewhere or timed out) |
| `sessions` | `items[] {id, name, state, last}` | Claude Code page |
| `page` | `page` (home, sessions, settings) | navigate |
| `toast` | `text` | short note under the title |
| `status?` | | device replies with `status` |

## Messages: device to Mac

| `t` | Fields |
|---|---|
| `hello` / `status` | firmware, build stamp, uptime, Wi-Fi, link, time, hardware, current screen, settings |
| `pong` | |
| `voice.start` | `id`, `rate`, `bits`, `channels`, followed by kind-2 audio frames |
| `voice.end` / `voice.cancel` | `id`, `ms` |
| `request.cancel` | |
| `approval.response` | `id`, `approve`, `via` |
| `session.stop` | `id` (already confirmed on the device) |
| `sessions.refresh` | |
| `result.open` | `index` |
| `config` | `source`, `config` (a setting was changed on the device) |

The same JSON messages can be injected over USB for testing: `./sabrina ui '{"t":"assist","state":"thinking"}'`.

## Pairing (USB only)

`./sabrina setup`:

1. Sends `@wifi {ssid, pass}` (optional).
2. Sends `@pair-begin`. The device shows a fresh 6-digit code for 2 minutes. The code is only on the screen.
3. Caleb types the code on the Mac.
4. Sends `@pair-finish {code, key, mac}`. The device stores the key only if the code matches. Three wrong codes cancel the pairing.

USB access implies physical access, and the code proves Caleb is looking at this device. `./sabrina unpair` wipes the key on both sides; any open session drops immediately.
