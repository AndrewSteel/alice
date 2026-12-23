# HA Voice PE — Alice "Hey Jarvis" firmware (PROJ-42)

This directory holds the **custom ESPHome firmware** for the Home Assistant
Voice PE so that:

- **"Hey Jarvis"** → streams straight to the Alice speech gateway
  (`wyoming_satellite` component, raw Wyoming TCP, **bypasses HA**).
- **"Okay Nabu"** → stock HA Assist, unchanged.

```
espHome.yaml                       # device config (dual wakeword)
components/wyoming_satellite/       # custom Wyoming TCP-client component (C++)
  ├─ __init__.py                    # ESPHome config schema + codegen
  ├─ wyoming_satellite.h / .cpp     # the component
  └─ README.md                      # version-sensitive build notes
```

> ⚠️ **This firmware is authored but has not been compiled or flashed** — that
> requires the physical HA Voice PE. Treat the first flash as a bring-up:
> expect to adjust the three `[VERSION]` spots noted in
> `components/wyoming_satellite/README.md` and to tune the VAD thresholds.

---

## What you need to do (precise procedure)

### 0. Prerequisites (once)

- A machine with the **ESPHome CLI** (`pip install esphome`, or the ESPHome
  Builder add-on in HA). Version should match the one the device currently runs
  — check **Settings → Add-ons → ESPHome** or `esphome version`.
  The pinned package `home-assistant-voice-pe@26.9.0` needs ESPHome ≥ 2026.6.0
  (checked with 2026.12.2). The older `@26.4.0` overrode ESPHome components with
  forks and fails on ESPHome 2026.12 with "Platform missing … stm32".
- A `secrets.yaml` next to `espHome.yaml` (or your global ESPHome secrets) with:
  ```yaml
  wifi_ssid: "<your SSID>"
  wifi_password: "<your wifi password>"
  ```
- The HA Voice PE reachable on Wi-Fi, and a **USB-C cable** for the first flash
  (the very first flash of custom firmware must be over USB; afterwards OTA
  works).

### 1. Pin the upstream package

The `nabu_casa.voice_pe` package in `espHome.yaml` is pinned to `@main`. Change
it to the **release tag that matches the firmware currently on your device** so
an upstream change can't silently break the build:

```yaml
packages:
  nabu_casa.voice_pe: github://esphome/home-assistant-voice-pe/home-assistant-voice.yaml@2025.x.y
```

Find the tag at https://github.com/esphome/home-assistant-voice-pe/releases .

### 2. Set the gateway IP and verify the mic/speaker IDs

In `espHome.yaml` `substitutions:`

- `alice_gateway_host` → the **gateway's fixed IP** (the Docker host). Use an
  IP, not a hostname — the device may not resolve `.lan`/`.local` names.
- `alice_gateway_port` → `10300` (standard Wyoming port; wyoming-whisper container was removed).
- `mic_id` / `speaker_id` → must match the IDs the pinned package declares.
  Confirm them:
  ```bash
  esphome config devices/ha-voice-pe/espHome.yaml | grep -E 'id:.*(mic|speaker|media)'
  ```
  If they differ from `va_mic` / `va_speaker`, set the two substitutions
  accordingly. **No C++ change is needed** — only these two values.

### 3. Validate the config (no hardware needed)

```bash
esphome config devices/ha-voice-pe/espHome.yaml
```

This resolves the package + substitutions and surfaces schema errors early.
Fix any `wyoming_satellite` schema or ID errors here before compiling.

### 4. Compile

```bash
esphome compile devices/ha-voice-pe/espHome.yaml
```

If the C++ fails, jump to the `[VERSION]` notes in
`components/wyoming_satellite/README.md` — the likely culprits are the
microphone callback element type, the socket factory, or `speaker::is_running()`.

### 5. First flash (USB), then confirm both wakewords

```bash
esphome run devices/ha-voice-pe/espHome.yaml          # pick the USB port
```

Then, watch the **gateway logs** and the **device logs** in parallel:

```bash
# device logs
esphome logs devices/ha-voice-pe/espHome.yaml
# gateway logs (on the server)
ssh user@your-server 'docker logs -f alice-speech-gateway'
```

Confirm:

| Say          | Expect on device logs                         | Expect on gateway logs            |
|--------------|-----------------------------------------------|-----------------------------------|
| "Okay Nabu"  | HA Assist starts (`voice_assistant`)          | *(nothing — HA path)*             |
| "Hey Jarvis" | `connecting to Alice gateway …`, `Utterance start` | `Wyoming session start` for this device's IP |

If "Hey Jarvis" connects but Alice says *"Dieses Gerät ist nicht bei Alice
registriert"*, the device IP isn't mapped — see step 7.

### 6. Tune the on-device VAD

Defaults are conservative. In `espHome.yaml` under `wyoming_satellite:`:

- `silence_threshold` (RMS, 0–32767): raise if a noisy room keeps the mic open;
  lower if quiet speech is cut off.
- `silence_ms`: trailing silence that ends one utterance (lower = snappier, but
  may clip slow speakers).
- `listen_timeout_ms` (default 4000): how long the device waits for speech, both
  after the wake word and for a follow-up after Alice replies, before it ends the
  session silently and returns to wake-word mode.
- `max_utterance_ms` (default 15000, PROJ-169): maximum length of one utterance,
  counted from the first speech, so thinking time before speaking does not count.
  When reached, the utterance is processed like a normal end of sentence. Constant
  noise counts as speech at once, so this also caps such captures (PROJ-57).
- `media_player`, `wake_sound_tail_ms` (default 200), `wake_sound_max_ms`
  (default 2000) (PROJ-171): only after the wake word, not before a follow-up, no
  frame counts as speech while the media player plays the wake sound, plus
  `wake_sound_tail_ms` for the buffered tail, and never longer than
  `wake_sound_max_ms` from the start of the utterance. Without it the wake sound
  itself could count as speech and end the capture after ~1 s. Audio still streams
  to the gateway during the gate, so words spoken into the wake sound are kept.
  `listen_timeout_ms` starts when the gate ends. Without `media_player` the gate
  always lasts `wake_sound_max_ms`.
- `mic_during_output` (default true) and `stop_word_model` (PROJ-172): the mic
  keeps running while Alice thinks and replies, and the package's `stop` model is
  switched on for that time. Any wake word then stops Alice silently (ring off,
  back to wake-word mode); "Hey Jarvis" also plays the wake sound and starts a new
  session. The device's XMOS echo cancellation keeps Alice's own voice from
  triggering it. The stop model is an English on-device model ("stop"); German
  "Stopp" works only in part. If Alice interrupts herself too often, set
  `mic_during_output: false` (old behaviour: mic off until the follow-up). This
  needs the wake-word handler from `espHome.example.yaml`, which replaces the
  package's handler (dict form) — compare it after re-pinning the package.

Re-flash over OTA after the first USB flash:
```bash
esphome run devices/ha-voice-pe/espHome.yaml --device <device-ip>
```

### 7. Map the device IP on the gateway

The gateway identifies the device by its **source IP**. Give the Voice PE a
**DHCP reservation** in your router, then add it to
`docker/compose/communication/alice-speech-gateway/config/device-mapping.yaml`:

```yaml
devices:
  "192.168.1.42":            # the Voice PE's reserved IP
    user_id: "<alice user uuid>"
    name: "Büro HA Voice PE"
    room: "Büro"
```

Restart the gateway to pick it up (`docker restart alice-speech-gateway`).

---

## Firmware-update procedure (recap)

A Voice PE OTA update **from Home Assistant** replaces the firmware and undoes
this custom config. To restore it: repeat steps 1–5 (re-pin the package tag,
re-validate, re-compile, re-flash). The inline procedure block at the top of
`espHome.yaml` has the short version.

## Known limitations (device side)

- **Interrupting only by wake word (PROJ-172):** while Alice thinks or replies,
  only the wake words and the on-device `stop` model are heard, not free speech
  (no barge-in with a new request without "Hey Jarvis"). German stop words in
  the follow-up are handled by the gateway (PROJ-170).
- **Continued-conversation end is timeout-driven:** the gateway's internal
  `conversation_end` is not signalled back over Wyoming, so after a control
  command ("Licht aus") the device listens for `listen_timeout_ms` of silence,
  then returns to wake-word mode. A future enhancement could add a Wyoming event
  from the gateway to end the session immediately (gateway-side change).
