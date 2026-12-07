# v0.2.0 — SAFE+ compatibility update

- Hardware sample: i-soft SAFE+ 0x33, firmware 2.20j. Confirmed water totals, operating time, hardness unit, and raw commissioning date.
- Default 5 seconds between request starts; configurable 1–30 seconds in Options. Polling interval default remains 60 seconds. A slow update can take longer than the configured polling interval.
- One retry on HTTP 429, respecting Retry-After; isolated command failures do not discard other valid sensor readings. Identity/authentication failure still aborts the update.
- Optional commands rejected with HTTP 400 are deferred for 24 hours; other optional read failures are deferred for one hour. Reload the entry to reset discovery. Entities remain registered and unavailable while their data are missing.
- SAFE+ first refresh prioritizes confirmed core reads; optional hardness/salt requests are attempted on subsequent refreshes.
- Commissioning date exposed as raw hexadecimal only, as encoding is not documented. Historical reads are not implemented (hardware returned HTTP 400).
- Regeneration and opt-in valve buttons are unchanged; physical write acceptance remains untested.
- Upgrade by replacing custom_components/judo_local and restarting HA. Existing config and unique IDs are retained.

# JUDO Local 0.2.0

Custom Home Assistant integration for the local JUDO REST API, based on the August 2026 command reference. No cloud account is used. Designed for modern Home Assistant (2026.x); actual HA runtime and hardware testing are still required.

## Installation

1. Copy `custom_components/judo_local` from this archive into your Home Assistant configuration directory, so the path is `/config/custom_components/judo_local/manifest.json` (or the corresponding host-mounted configuration directory in Docker).
2. Restart Home Assistant.
3. Open **Settings → Devices & services → Add integration → JUDO Local**.
4. Enter the local IP/hostname and the username/password of the JUDO connectivity module's web interface. The documented factory credentials are `admin` / `Connectivity`; change them if still in use. Use a DHCP reservation. HTTP Basic credentials travel unencrypted, so use a trusted LAN and do not expose the module to the internet.
5. Optional: open the integration's options to select a polling interval (30–3600 seconds, default 60) and explicitly enable valve and microleak controls.

The device code and serial are checked during setup, polling and immediately before every write. Multiple devices can be configured independently. Credentials and IP can be changed via Reconfigure; authentication failures trigger reauthentication during polling. English and German UI translations are provided.

## Compatibility / feature matrix

| Device | IDs (hex) | Read | Control |
|---|---|---|---|
| i-soft | 32, 53 | Hardness, salt, water meters, operating hours | Regeneration, hardness, salt and warning threshold |
| i-soft K | 43, 54 | same | same |
| i-soft SAFE+ | 33, 57 | same | same + optional water valve buttons |
| i-soft K SAFE+ | 42, 67 | same | same + optional water valve buttons |
| i-soft PRO | 58 | same + status (firmware >1.5.31) | regeneration and settings |
| i-soft PRO with leakage protection / PRO L | 4B, 4C | same + status | regeneration, settings, optional valve buttons |
| i-soft PRO XL 70 / 140 | 6E, 69 | same + status, 32-bit salt mass | regeneration, hardness, warning threshold, optional valve buttons (salt mass read-only) |
| SOFTwell P/S/K/KP/KS | 34,59 / 35,63 / 36,5A / 47,62 / 48,64 | soft water meter, operating hours | none documented |
| ZEWA i-SAFE / FILT / PROM-i-SAFE | 44 | total water, status (where supported), absence limits and sleep/microleak settings | optional valve and microleak-test buttons |

i-dos eco, i-fill and unknown device codes are intentionally rejected in this first version. The ZEWA variants share the same ID; firmware/variant-specific optional reads may return unavailable. No control command is issued on setup or during polling.

## Entities

Entities depend on the device profile. `sensor` includes cumulative water counters (m³, water device class, total_increasing, for the HA water dashboard), remaining salt supply (kg) and days, target hardness (°dH), hardness unit and raw hardness value, operating hours, and PRO live status (flow, draw duration, draw volume, temperature, leakage flags and scene). ZEWA provides valve state, status flags and configured limits where supported. `binary_sensor` includes low salt (remaining days <= warning threshold), and model-dependent leak/limit alarms and protection/mode flags. Manual valve closure is not itself labeled as a leak.

`number` entities support integer target hardness (0–20 °dH, conservative integration limit, not a claim about device capabilities), salt warning days (0–255) and absolute salt mass (0–65.535 kg, only non-XL i-soft). These are encoding limits, not necessarily your appliance's allowed or recommended settings. Check its manual and physical capacity. The API's non-dH read scaling is ambiguous, so the °dH sensor and hardness control are unavailable if the configured unit is not °dH. Raw hardness and its unit remain visible. Never enter an amount just added into the salt supply control: it sets the absolute remaining mass. Numeric controls use actual readback, not optimistic states.

`button` exposes start regeneration for i-soft devices. Opt-in water valve controls are separate open/close buttons, not an optimistic switch. Never automatically reopen a valve after a leak without investigating the cause. Microleak testing is opt-in and only for ZEWA. The device's own leak protection is not disabled by this integration.

## Automation example

Entity IDs depend on your model, HA language and entity registry. Replace the example with the actual entity ID from your installation. This script submits a regeneration request only when invoked:

```yaml
alias: JUDO - Start regeneration
mode: single
sequence:
  - action: button.press
    target:
      entity_id: button.judo_i_soft_start_regeneration
```

In a dashboard, use a button with a confirmation dialog:

```yaml
type: button
entity: button.judo_i_soft_start_regeneration
name: Start regeneration
icon: mdi:refresh
tap_action:
  action: perform-action
  perform_action: button.press
  target:
    entity_id: button.judo_i_soft_start_regeneration
  confirmation:
    text: Start a regeneration cycle now?
```

## Transport / failure handling

- Local HTTP GET with Basic Authentication, no redirects, 8-second request timeout.
- Each device's request batches and writes use a single async lock; no concurrent commands from the integration for a device.
- HTTP 429 reads retry up to twice, honoring Retry-After (bounded 2–10 seconds); writes are not retried. Writes use a dedicated session with aiohttp's automatic connection retry disabled when present. After a timeout or lost reply, check the physical appliance before repeating an action.
- Unavailable optional registers do not prevent other sensors updating; failed values are not replaced by zero. A transport failure makes the coordinator unavailable.
- Device type and serial are verified before any model-specific polling/writes. In particular, ZEWA `5100` is never issued as a read.
- Diagnostics export includes decoded status and model/firmware, but no credentials, serial or host. Device telemetry may still be sensitive.

## Limitations

- The official documents show HTTP success but do not define a write-specific acknowledgement payload or a regeneration-running/completed register. An accepted button call is not confirmation that physical regeneration started or finished.
- The official PRO status length is 16 bytes, while the printed example for regular PRO is shorter. The parser accepts the documented field prefix (12–16 bytes). Firmware-specific layouts must be checked against a real device. No actual valve position is inferred from PRO leakage reason flags.
- Historical API statistics, editing scenes, changing leakage safety limits, resetting alarms, changing pump/relay modes and other unimplemented commands are excluded; HA records its own history starting at installation. Older models may not expose live flow or leakage status.
- The hardware model has not been provided. The profiles reflect the command tables, not a verified compatibility list. The integration has not been installed in a live Home Assistant instance or used against actual equipment.
- Tested here with Python compilation and standalone pytest protocol and mock HTTP tests. No third-party runtime requirements beyond HA's own aiohttp/voluptuous.

## Test

```bash
python -m pip install pytest aiohttp
python -m pytest -q
```

## Official sources

- https://judo.eu/app/uploads/2025/09/MANUAL_1703667_202405.pdf — chapter 7
- https://judo.eu/ftp-upload/download/REST-API/RESTAPI_Kommandos.pdf — August 2026 model-specific register tables
- https://developers.home-assistant.io/docs/integration_fetching_data/
- https://developers.home-assistant.io/docs/config_entries_config_flow_handler/
