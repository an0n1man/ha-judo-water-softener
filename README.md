# JUDO Connectivity — Home Assistant custom integration 0.1.0

Local HTTP REST API for internet-capable JUDO appliances. No JU-Control cloud login, no additional Python requirements. This is a custom integration, not an official JUDO or Home Assistant component. Intended for contemporary Home Assistant Core with config entries and `runtime_data`; not yet tested inside a running Home Assistant installation or against real hardware.

## Installation

1. Extract the archive. Copy `custom_components/judo_connectivity` to `<HA config>/custom_components/judo_connectivity` (for Docker installations, the directory mounted as `/config`).
2. Restart Home Assistant. Open **Settings → Devices & services → Add integration → JUDO Connectivity**.
3. Enter the connectivity module IP address (literal IPv4 or IPv6), web-interface username and password. Select the module software version shown in its web interface. These are NOT the JU-Control cloud account credentials or the appliance firmware version.
4. The integration reads `FF00` and `0600` to identify the appliance and prevent duplicate entries. Reconfigure the entry to change IP/credentials without changing its identity.
5. For debugging, disable or unload the integration while using the standalone tool to avoid competing requests.

The module software selection can be changed under **Settings → Devices & services → JUDO Connectivity → Configure**. Existing installations default to **Other or unknown**, preserving their previous behavior. The **3.04** profile is experimental: for the tested i-soft SAFE+ (device type `0x33`), it skips the failed hardness, salt, salt-warning and service-phone reads and the unverified historical water reads. It also removes their dependent entities and setting controls; other models and the standalone debugger are unchanged. Selecting 3.04 removes previously registered affected entities, including their registry customizations; changing back recreates them with defaults. Writes were not tested and other controls remain unchanged. The manufacturer specifies connectivity-module software **3.20 or later** and hardware **4.0 or later** for the REST API; the profile does not guarantee 3.04 support.

Credentials are stored in the HA config entry; protect the HA configuration and backups. HTTP Basic authentication is unencrypted on the wire. Use only a trusted local network; never expose or forward the JUDO HTTP interface to the internet. Prefer a DHCP reservation. No passwords are logged by this package; raw appliance response bodies and serial numbers are logged by the CLI and may be sensitive.

## Sources and interpretation

- `RESTAPI_Kommandos.pdf` pp. 1–12: model-specific command inventory and payloads.
- `MANUAL_1703667_202405.pdf` pp. 22–23: HTTP GET, Basic auth, hex JSON, errors.
- `MANUAL_1702574_202601.pdf` pp. 24–25: same protocol; connectivity module minimum SW 3.20/HW 4.0, i-soft PRO minimum SW 1.4.1. PRO status 69 requires SW >1.5.31 per command table. These are module/PRO firmware requirements, not necessarily the appliance firmware read by command 01.
- Manufacturer reference: https://judo.eu/produkte/api/
- HA architecture reference: https://developers.home-assistant.io/docs/config_entries_index/ and https://developers.home-assistant.io/docs/integration_fetching_data/

### Model-specific coverage

| Device group                     | IDs (hex)                     | Entities / controls                                                                                                             |
| -------------------------------- | ----------------------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| i-soft SAFE+ / K SAFE+           | 33,57,42,67                   | water counters, salt stock/range, hardness, threshold, operating time, identity; regeneration and water shutoff/open            |
| i-soft / K                       | 32,53,43,54                   | similar monitoring; regeneration and leakage alarm set/reset, not valve control                                                 |
| i-soft PRO / PRO L               | 58,4B,4C                      | above plus flow, temperature, scene, leakage masks and current draw, readable leakage limits; regeneration / water shutoff/open |
| i-soft PRO XL                    | 6E,69                         | status, four-byte salt mass, water counters, regeneration, water shutoff/open; no undocumented salt mass write                  |
| SOFTwell P/S/K/KP/KS             | 34,59,35,63,36,5A,47,62,48,64 | identity, operating time, soft water counter; no documented regeneration call                                                   |
| ZEWA i-SAFE / FILT / PROM-i-SAFE | 44                            | valve and leakage states, limits, sleep, holiday, learning, water consumption; model-specific controls                          |
| i-dos eco                        | 41                            | pump mode, dosing fields, error/warning codes, water flow and counter; raw dosing units where unclear                           |
| i-fill                           | 3C                            | water counter and documented fill-limit read; water shutoff/open buttons                                                        |

Only regeneration is enabled by default among buttons. Other actions (especially opening after a leak) and setting numbers must be enabled explicitly in the entity registry; use only after checking conditions at the appliance. An HTTP success does not prove a regeneration has completed or a valve moved. No automatic regeneration, valve opening, or safety-setting changes are installed.

The HA number entities allow desired hardness (only when the device reports °dH, conservative UI range 1–20 °dH), salt warning threshold (1–255 days, byte-sized conservative UI range), and ZEWA sleep duration (1–10 h). These are explicit user changes, not automated changes. Hardness UI range and salt warning range are integration design choices; the command table does not specify complete appliance-specific limits. Actual allowed settings depend on model and installer guidance. Other parameterized writes and historical reads are available via the standalone debugger, not HA entities in this version. All writes are model-dependent.

### Polling and data handling

- Shared `DataUpdateCoordinator`, 180-second polling interval; one request at a time, five seconds between requests by default. Some models take about a minute or more per full update.
- Static metadata is read once per successful setup/poll; operating values are refreshed on each poll. Failed individual values become unavailable rather than being replaced with zero. API read errors diagnostic sensor includes failed command names and errors.
- HTTP 429: up to two read retries respecting `Retry-After` (at least two seconds), no automatic write retries. 400/500 errors and `FF0000`–`FF0005` device responses reported separately.
- The device identity is checked before each control operation. No undocumented commands are probed.
- Water counter units are liters, with `total_increasing` state class for HA long-term statistics and Water dashboard. Salt weight is kg; salt remaining is days. No percentage is fabricated without a known capacity.
- The SAFE+ table does not document live flow, valve feedback, regeneration-in-progress, total regeneration count, or leakage status reads. App features do not imply local API support. These are not invented as entities. PRO and ZEWA status layouts differ.
- Model 44 is shared by several products; some calls on p. 8 are not repeated on p. 10 (status, leakage settings, learning acknowledgement and priority). The catalog is the union; a variant may reject them. Never assume a successful valve movement without independent confirmation.
- The legacy commissioning date format is unspecified except ZEWA/i-dos timestamp and PRO date format; legacy softener date stays raw. Legacy statistics date request year is big-endian by example, PRO/XL little-endian. Legacy statistic record byte order is not explicitly specified, so records are kept in raw hex. PRO/XL indexed three-byte statistics are decoded as big-endian from examples. Flow/salt statistic aggregation and salt units are not inferred. The PRO scene activation example contains an inconsistent hex string; use the documented 3-byte payload (scene ID plus two time bytes) only after verifying the desired duration. For older models the `3F`/`40` labels and units are inconsistent; the debugger uses `limit_3f`/`limit_40` rather than guessing. The PRO status example is shorter than its stated length; 15 or 16 bytes are accepted. i-dos dosing read length is stated as 6 but example has 2; both accepted. i-fill multi-byte limits have inconsistent examples and ambiguous endianness; raw data is preserved. Some examples in the PDF contain inconsistent decimal/hex values; raw responses are retained in CLI logs.

## Standalone API debugger

The Python 3.10+ script uses only the standard library. The shell wrapper is optional. It can run outside HA, on Linux, macOS or Windows with Python. Set all three environment variables:

```bash
export JUDO_CONNECTIVITY_MODULE_IP_ADDRESS=192.168.1.219
export JUDO_CONNECTIVITY_MODULE_USERNAME=admin
read -rsp 'JUDO password: ' JUDO_CONNECTIVITY_MODULE_PASSWORD; echo
export JUDO_CONNECTIVITY_MODULE_PASSWORD
```

```bash
python3 judo_api_debug.py --help
python3 judo_api_debug.py --model 33 --list        # offline catalog, hex type
python3 judo_api_debug.py --list                   # identify actual device
python3 judo_api_debug.py --all-read --log-file judo_read.log
python3 judo_api_debug.py --call salt --call total_water --call hardness
python3 judo_api_debug.py --call water_day --date 2026-12-07
python3 judo_api_debug.py --call water_week --date 2026-12-07
python3 judo_api_debug.py --model 33 --dry-run --call regenerate
```

`--all-read` is the default when no `--call` is supplied. Statistics use the reference date (default: today's local date). All scene/absence slots are included for the relevant device. A single selected call still sends the initial `FF00` for safe model detection. No arbitrary raw URLs, opcode scanning, or bulk write mode.

To test a physical action deliberately, first check the appliance, ensure the action is appropriate, then use:

```bash
python3 judo_api_debug.py --model 33 --call regenerate --allow-write --execute-write
```

Parameterized writes require explicit hex payload bytes, e.g. **only when 7 °dH is a suitable setting for the particular device**:

```bash
python3 judo_api_debug.py --model 33 --dry-run --call set_hardness=07
```

Remove `--dry-run` and add both write flags to actually change a setting. For actions affecting leak protection, valves, filling, dosing or settings, verify model-specific payload meaning and safe conditions against the supplied table. The tool checks payload length and hex syntax, not every semantic value or appliance-specific setting limit. No implicit test values, rollback, retries or automatic reopen. A write failure stops the sequence; verify appliance state before manually repeating.

Logs append to `judo_api_debug.log` by default, include timestamps, paths, read/write classification, attempt number, HTTP status, latency in milliseconds, Retry-After, raw response body, decoded response and error text. Final summary counts successes/failures; exit 0 success, 1 failure, 2 invalid CLI input, 130 interrupted. The log may contain serial, service phone, consumption and settings; redact before sharing. `--delay` defaults to 5 seconds (minimum 2), `--timeout` to 10 seconds, `--retries` to 2. `--dry-run` requires `--model`, never connects.

## HA example

Find the actual regeneration button entity ID in the device page. Example only:

```yaml
action: button.press
target:
  entity_id: button.judo_i_soft_safe_start_regeneration
```

Add a dashboard confirmation for buttons if desired. To show water use in the Energy dashboard, add the total water consumption sensor (liters). Use the soft water counter separately; do not sum overlapping counters.

## Tests

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q custom_components judo_api_debug.py
```

The tests check examples, payload byte order, model collisions, device error detection, and mocked HTTP 429 retry behavior (read retries, write never retried). Full HA lifecycle and actual JUDO behavior require testing against your installation.
