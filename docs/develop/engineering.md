# Engineering and delivery

<!-- page-id: engineering | type: concept | audience: maintainer | summary: Select checks and deliver a reviewed change. -->

The firmware owns the physical radio. Python and MATLAB each implement
the USB protocol directly. Studio separates HTTP and browser interaction
(studio.py and static assets), experiment and journal state (recording.py),
and signal processing (signals.py). Keep each layer testable in isolation.

| Change owner | Invariant | Evidence to run |
|---|---|---|
| Arduino | Keep serial commands responsive while a radio operation runs. Serialize conflicting radio jobs. Document units and hardware limits. | Build the pinned C6 target. Run tests/specs/hardware/device_contract.py with the intended port. Check a physical receiver when claiming over-the-air behavior. |
| Wire contract | Stable operation names, ids, event order, units and terminal status. Additive capabilities are discoverable. Breaking changes need a protocol version and migration instructions. | Update the reference and exercise the same scenario in Python and MATLAB. Compare fields and units; RF environments may change between runs. |
| Python | Keep serial framing in Device. CLI and agent consume the same API. | Run the offline suite and CLI demo; check exit status and observable records. |
| MATLAB | Base MATLAB owns serial access and UI. Keep hardware handles inside Device. Use data-shaped outputs; no Python, eval or shell calls in the product. | Check changed MATLAB files with checkcode. Run survey on hardware. Drive native GUI callbacks in a hidden figure and assert the presented values, including terminal actions. |
| Agent | Keep one discoverable operating skill with a public example. Decide success from the terminal status of each request. | Validate links and execute the example against a board. A well-formed skill alone proves only structure. |

For a measurement feature specify input, observation period, units, output,
failure semantics and an independent expected result. In protocol 1 a Wi-Fi
timestamp marks report time. A BLE result counts distinct scan entries during
two seconds. Tests must not hard-code a particular room's device count.
For a regression, identify a plausible mutation the test would catch. The GUI
journey checks populated cells after each action: accepting a request while
retaining an empty or stale result must fail. Export the hidden native figure
and inspect it after a UI change. Show a window only for an operator-requested
interactive session. Record manual or hardware-only limits in the handoff.

## Local checks

After [setup](../use/setup.md), run `.venv/bin/python tests/verify.py` from the repository root for the offline suite including the portable C++ receiver checks, pinned board build and hidden MATLAB error-recovery check. Add `--port PORT` to exercise the installed firmware, including temperature advertising start and stop, and export the hidden Wi-Fi results. The build stage compiles only. Identify the installed image separately before claiming firmware qualification.

For a focused rerun, use `.venv/bin/python tests/verify.py --offline` for source and protocol changes. The runner prints each stage, reports elapsed time every 25 seconds and fails on the first failed stage. Keep real captures under artifacts/.

## Review and publication

Develop one logical change per task branch. With an origin, fetch main and
isolate deliveries in linked worktrees based on its exact commit. Preserve
user edits. Before a checkpoint inspect the complete diff and staged paths,
run the relevant checks, and use a signed Conventional Commit. Include
scope, rationale, validation and remaining limits in review. Keep feature
work off main. For hosted integration use reviewed PRs, a required CI gate,
linear history and an exact accepted commit. Never infer authorization to
publish, merge or change repository settings from a local task.

README routes to current manuals, docs/reference owns exact protocol fields,
docs/changes owns durable compatibility decisions, and PRs or local test
artifacts own run evidence. Use one product version across the sketch, native hosts and source tree. Wire version changes independently.
A release is a separate operation requiring a verified clean commit, board
identity, tested firmware image, compatible driver versions and interactive
acceptance. Keep original-device backups private and outside release assets.

The repository workflow runs offline Python/contract and documentation checks,
a pinned Arduino-ESP32 build, and Base MATLAB source analysis and a hidden missing-port workflow. The aggregate
job is named CI Gate. The equivalent local MATLAB check is
`addpath('tests'); matlabSourceCheck`. A hosted run cannot establish
RF visibility, serial connectivity or phone-side subscriptions. Keep the
hardware journey as a separate delivery record for these changes.

## Repository hygiene

The offline gate walks source and guidance, including untracked files, checking
English source text and machine-local paths. Inspect the delivery diff for
abandoned helpers, duplicate entry points, private captures and generated files.
Verify callers before retiring code. Keep temporary diagnostics under artifacts/.
Keep verified original board images in local/backups/ outside disposable build
products. Compare the backup digest before any cleanup involving a recovery image.

## Select evidence from a change

Run `.venv/bin/python tests/verify.py --base main --plan` from a task branch to inspect the impact of staged, unstaged, untracked and committed changes. Omit `--plan` to execute. The catalog selects by product owner and records the contract and environment separately. Protocol changes select both hosts and the connected board. Manual-only changes select governance checks. Unclassified changes or missing specifications stop planning. A plan describes required evidence; a pending connected check still needs the device.

Both clients consume the same synthetic transcript under tests/specs/host. It checks reported units, cancellation, version mismatch, a busy response and a subsequent successful request. MATLAB substitutes the transport below the production Session.run method. Separate connected tests exercise the actual serial port.

## Board endurance

The connected session-continuity contract warms up both radios, closes the port, then runs 30 reconnect, sensor, Wi-Fi and BLE cycles. It rejects a boot change or a median free-heap decrease of at least 4096 bytes between the first and last five cycles. This threshold detects sustained page-scale loss. Use artifacts/stability.jsonl for elapsed time and raw byte counts. Longer soaks and peer reception require separate evidence.

The plan reports selected contracts, contracts outside the requested profile and contracts requiring hardware. Each run writes artifacts/plan.json and artifacts/verification.jsonl. The latter records the start, heartbeat, duration and terminal outcome of each executed stage. A planned check without a passing terminal record is unverified. A partial profile establishes only the stages it executed.

## Radio API coverage for XIAO ESP32-C6

The pinned Arduino-ESP32 3.2.1 build uses ESP-IDF 5.4 libraries. A declaration
in an SDK header does not establish a tested operation. See the
[wire reference](../reference/serial-protocol.md) for the actual client API.

| Layer | Entry point checked | Product boundary |
|---|---|---|
| Transport | usb_serial_jtag_driver_install, read_bytes, write_bytes | One native USB owner. Leave HWCDC off. |
| Wi-Fi | WiFi.scanNetworks, scanDelete, mode | Passive Wi-Fi survey. Release the station before energy detection. |
| BLE discovery | BLEScan::setExtScanParams, startExtScan | Passive count and active device summary. |
| GAP reports | BLEDevice::setCustomGapHandler, ext_adv_report | Active legacy advertisements and scan responses. Use duplicate reports and copy data inside the callback. |
| Extended BLE | esp_ble_gap_set_ext_scan_params, esp_ble_gap_start_ext_scan | ble.ext requests both 1M and Coded PHY. All BLE jobs share the extended HCI command family, including legacy-format demo advertising. |
| GATT | BLEDevice::createServer, esp_ble_gattc_read_char | Local temperature demo plus explicit read-only client for model or fixture. |
| IEEE 802.15.4 | esp_ieee802154_enable, set_channel, energy_detect, energy_detect_done, disable | One pending measurement. ISR queues one dBm result. The worker waits up to 150 ms per callback and discards partial rows on failure. |
| Wi-Fi CSI | esp_wifi_set_csi_rx_cb, esp_wifi_set_csi | Receive-only CSI windows, with eight RMS groups and no stored packet content. |

Do not interpret a callback count as a count of unique transmitters. The
hardware shares an RF path. Test a fresh boot, Wi-Fi followed by energy,
BLE followed by energy and the refusal of energy while the demo advertises.
Check a mid-sweep cancel before accepting new firmware. If energy_timeout
occurs, keep the failed status, repeat the whole job and compare boot IDs.
An empty or partial matrix is not a valid low-energy result.

References: [Espressif coexistence](https://docs.espressif.com/projects/esp-idf/en/v5.4/esp32c6/api-guides/coexist.html),
[GAP reports](https://docs.espressif.com/projects/esp-idf/en/v5.4/esp32c6/api-reference/bluetooth/esp_gap_ble.html),
[IEEE 802.15.4 interface](https://github.com/espressif/esp-idf/blob/v5.4/components/ieee802154/include/esp_ieee802154.h)
and [Bluetooth AD type assignments](https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/Assigned_Numbers/out/en/index-en.html).

### Optional macOS GATT check

Close other serial clients. From the repository root, build and run a temporary
CoreBluetooth peripheral on a Mac with Bluetooth access enabled.

```sh
mkdir -p artifacts
swiftc tests/Fixture.swift -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker tests/Fixture.plist -o artifacts/Fixture
artifacts/Fixture
```

After Ready, run `.venv/bin/python tests/fixture_read.py /dev/cu.YOUR_PORT`
in another terminal with the board's actual port. The peripheral stops after
50 seconds. The test requires a single connectable fixture service, reads
RadioProbe-OK and checks the board boot ID. The fixture UUID is public.
Use a controlled test area with only your fixture advertising that UUID.

### Native USB recovery after an application update

If esptool 5.x confirmed the app write but the first handshake timed out,
check that the same board still enumerates, the port is idle, the build
has not changed and BOOT is released. On the XIAO ESP32-C6 native USB
port, a read-only flash comparison with USB reset and hard reset can
restore application startup. This restarts the board and ends active jobs.

    .venv/bin/python tests/check_image.py
    esptool --chip esp32c6 --port PORT --before usb-reset --after hard-reset --no-stub verify-flash 0x10000 artifacts/build/RadioProbe.ino.bin
    .venv/bin/python tests/upload.py --port PORT --verify-only

Require a matching digest and three successful sessions with one boot ID.
Stop on mismatch. Do not repeat the write to diagnose a missing handshake.

## Studio implementation references

- [SciPy](https://github.com/scipy/scipy) (BSD-3-Clause) is a runtime
  dependency for [Lomb-Scargle](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.lombscargle.html).
  Studio uses the floating mean option for uneven sampling.
- [Espressif ESP-CSI](https://github.com/espressif/esp-csi) (Apache-2.0)
  informed the CSI experiment. Studio uses the existing eight-group RMS
  stream, without installing esp-radar or requiring a second transmitter.
- [ESPresense](https://github.com/ESPresense/ESPresense) (AGPL-3.0)
  informed smoothing and missing-device handling. Studio uses a short
  median window and per-boot tags, without a location server.
- [OpenWebRX](https://github.com/jketterl/openwebrx) (AGPL-3.0) informed
  the use of Canvas and Web Audio. Studio plots discrete channel readings.

The three reference applications are not bundled or linked. No firmware
images or application source from them are installed on the board.

## Reconcile acceptance with delivery

Use a clean Python install for distribution checks. The portable suites import
the candidate sources directly so a different editable checkout cannot
satisfy them. CI also checks the installed CLI and Studio assets. Run the
[selection procedure](governance.md) before relying on a focused result.

Each invocation writes artifacts/candidate.json, plan.json and
verification.jsonl. Match the run identifier and source_sha256, then require
one passed terminal event for every planned stage in order. A timeout,
missing event, mismatched identity or source change invalidates that claim.
A stage failure stops later work. A partial profile leaves excluded
environments open. Copy receipts aside before another run. Do not run two
writers in the same checkout. The digest covers the working files and
executable flags, excluding Git internals, dependency and build directories,
caches and local backups. It is not a signature, Git tree or firmware hash.
Keep the image digest and board evidence separate.

For Studio validation, use a separate localhost port and a synthetic folder.
Read an interrupted recording and a 1024-row completed file. Check that the
last exported row is the original end. Force one simulated connection error,
retry without restarting the page and reselect the earlier incomplete file.
The result, controls and displayed telemetry must belong to the selected run.
