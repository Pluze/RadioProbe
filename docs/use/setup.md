# Setup and first survey

<!-- page-id: setup | type: task | audience: operator | summary: Build the pinned firmware and run Python and Web Studio. -->

## Build

Use Arduino-ESP32 3.2.1. In Arduino IDE open hardware/xiao-esp32c6/RadioProbe/RadioProbe.ino,
select XIAO_ESP32C6, USB CDC on boot disabled and Huge APP (3 MB, no OTA).
The equivalent CLI build is:

    arduino-cli compile --fqbn esp32:esp32:XIAO_ESP32C6:PartitionScheme=huge_app,CDCOnBoot=default --build-path artifacts/build hardware/xiao-esp32c6/RadioProbe
    python3 tests/check_image.py

On macOS the Arduino IDE bundles arduino-cli under
Contents/Resources/app/lib/backend/resources. For an existing RadioProbe with the same
partition layout, install the host client below and put the board into ROM
download mode (hold BOOT, tap RESET, release BOOT). Close other serial clients.
Use the guarded update from the repository root with esptool 5.x:

    .venv/bin/python tests/upload.py --port PORT --esptool PATH_TO_ESPTOOL

The update expects a verified 4 MiB backup in local/backups/ named
original-<12 lowercase MAC digits>.bin with an original.sha256 checksum file.
It checks the application digest, USB driver, backup, board identity and
installed partition table before writing only app0. It does not initialize
new boards or change the partition layout. Direct IDE uploads skip these checks.

After the upload completes, tap RESET once with BOOT released if prompted.
Manual download mode can persist across a USB serial reset on ESP32-C6.
If the check times out, tap RESET and run the following without reflashing:

    .venv/bin/python tests/upload.py --port PORT --verify-only

The running application must return the expected ELF digest and the same boot ID across three USB sessions.
Keep Arduino USB CDC disabled and never call Serial.end() to transfer USB
ownership. HWCDC teardown can drive the USB data pins low.

## Host demos

    python3 -m venv .venv
    .venv/bin/pip install -e host/python
    .venv/bin/python -m serial.tools.list_ports -v
    .venv/bin/radioprobe --port PORT system.info wifi.scan ble.observe
    .venv/bin/python host/python/examples/survey.py PORT

Replace PORT with the USB serial device. Close the first host before opening
another. For a phone test send sensor.start, connect a BLE client to RadioProbe
Demo and subscribe to characteristic 2A6E; issue sensor.stop when finished.

## USB recovery

The sketch uses the USB Serial/JTAG driver included with Arduino-ESP32. Disable USB CDC on boot so the Arduino runtime leaves that peripheral available. If the application port disappears, keep USB connected, hold BOOT, tap and release RESET, then release BOOT. Find the ROM port again, verify the board identity, and upload the validated build. After restart check system.info before running an experiment.

## Detailed BLE survey

Choose ble.scan in [Studio Tools](control-panel.md) or run:

    .venv/bin/radioprobe --port PORT system.info ble.scan

This requests scan responses without pairing. The CLI includes name bytes and decoded text. Use ble.observe for a passive two-second count.

## Packet details and channel energy

Use the [control panel](control-panel.md) or run:

    .venv/bin/radioprobe --port PORT system.info rf.energy
    .venv/bin/radioprobe --port PORT system.info ble.raw

Capture the JSON lines only in a private destination. The command prints
the original advertising bytes as well as the parsed fields. Check the final
status and dropped count before interpreting a run. See the
[wire reference](../reference/serial-protocol.md) for limits and units.

## Wireless toolbox

    .venv/bin/radioprobe --port PORT system.info ble.ext
    .venv/bin/radioprobe --port PORT system.info wifi.csi
    .venv/bin/radioprobe --port PORT --tag TAG --profile model system.info gatt.read

Replace TAG with a recent connectable tag from your authorized peripheral.
The client does not attempt a connection during a scan. See the
[protocol](../reference/serial-protocol.md) for report and privacy limits.

Run both passive monitors after stopping the sensor demo.

    .venv/bin/radioprobe --port PORT system.info rf.watch wifi.activity

## Trend and change detection

Stop the sensor demo first.

    .venv/bin/radioprobe --port PORT system.info wpan.frames ble.trend
    .venv/bin/radioprobe --port PORT rf.compare
    .venv/bin/radioprobe --port PORT --cycles 1200 --log artifacts/captures/session.jsonl rf.log

The last two commands use complete rf.energy jobs on the host. rf.compare
returns a baseline and a second observation. rf.log requires a new path,
uses the first observation as its fixed baseline and defaults to 1200
windows. Runtime depends on the board. Ctrl+C releases the port. Completed
rows remain on disk and the current board job can take a few seconds to end.
See [interpretation and thresholds](control-panel.md).

## RadioProbe Studio

Use Studio for chip telemetry and BLE gap statistics. From the
repository root, install the updated package and run the local server.

    .venv/bin/python -m pip install -e host/python
    .venv/bin/python -m radioprobe.studio --port PORT

Visit http://127.0.0.1:8765 on the host computer. On macOS, double-click
host/python/RadioProbe.command after setup to detect one native Espressif
USB serial port and open the page. If several are connected, specify PORT
on the command line. The optional --listen argument changes the local port.
Use only one serial application at a time. Stop the temperature demo first.

Keep the terminal open. Closing a tab does not cancel recording. Use Stop
to finish the present job. Ctrl+C in the terminal stops the server after
the current job. A firmware update is not needed to restart the server.
The dashboard is local to the computer. Anybody with local access could
read captures, which include temporary BLE tags. Keep recordings private.

## Independent Wi-Fi check

Use an authorized open 2.4 GHz network. The board joins independently
of the host and its VPN. Check the name with the operator first. Open
access points do not authenticate their identity. The name can appear
in shell history and USB requests. Keep real captures private.

    .venv/bin/radioprobe --port PORT --open-ssid Lab --samples 120 system.info wifi.check

Replace Lab with the exact SSID. The default is ten rounds. A 120-round
run covers about six minutes. From Studio, open **Wi-Fi checks**, select **Show names** and choose an
authorized open network. **Join and compare** connects only the probe.
The host retains its route, including any VPN. Stop the experiment before
leaving the page. Save JSON exports results without network names.

    .venv/bin/radioprobe --port PORT system.info wifi.list
    .venv/bin/radioprobe --port PORT --open-ssid Lab --samples 120 wifi.compare

The first command prints nearby names. Keep that output private.
The second measures the same two destinations concurrently on the host.
It aligns board uptime with the midpoint of a USB handshake and pairs
each round with the nearest unused host pair by its earlier worker start.
That round's first probe attempt and both actual host worker starts must
fit in one 900 ms interval. The two entries in `host_offsets_ms` follow
target order. Each is relative to the first probe attempt, and `skew_ms`
is the earlier offset. Positive means later. Missing pairs have null
offsets and host times. Slow handshakes and board restarts
invalidate the comparison. Unpaired rounds do not establish simultaneous
failure. Even paired failures cannot identify the faulty equipment.
The probe tests the destinations sequentially, so inspect the second
start offset when available. USB receipt time includes both waits.

To check the probe’s first hop, enable **Ping the probe’s gateway** in
Studio or add `--gateway` to `wifi.compare`. Pick a probe channel to
restrict the strongest match to that channel. Omit the channel to let the
probe choose. For board-only measurements use `wifi.path`.

    .venv/bin/radioprobe --port PORT --open-ssid Lab --samples 120 --gateway --probe-channel 6 wifi.compare

The `comparison` summary uses only paired rounds. It reports the largest
absolute host offset, counts of successful and failed handshakes per path
and target, and nearest-rank P50 and P95 times for successes in milliseconds.
Target 1 is 1.1.1.1 and target 2 is 8.8.8.8. A missing percentile means
no successful timing. Small samples give unstable tail estimates.

Gateway replies, no replies and unavailable measurements are counted
separately. With the gateway option, `gateway_by_outcome` breaks down
these totals by TCP result, including unpaired rounds. Echo can be filtered. The probe and computer may use different
gateways. A `both_failed` round can occur when one path never worked.
The summary also lists `recovered_runs`, consecutive shared TCP failures
with a fully successful round on each side and no gap over five seconds.
One partial round can occur at each edge when the destinations recover
at slightly different times. These edge rounds are counted separately.
An unpaired round or a failure limited to one path breaks the comparison.
These are observed start times and recovery bounds, without a causal claim.

The [protocol](../reference/serial-protocol.md#independent-wi-fi-check)
defines the two fixed addresses, units and errors. A successful handshake
does not prove DNS, TLS or captive portal access. Simultaneous failures on
independent paths warrant checking shared upstream infrastructure.

## Fixed link sensing

Use a stationary board and your own 2.4 GHz access point in a controlled
space with consent from everyone present. This mode listens without joining
and requires no password. Choose a unique network name. Keep the path still
during setup and the first 12 seconds of calibration. Observe for another
60 seconds. Other radio jobs must wait.

In Studio open **Wi-Fi checks**, **Show names**, **Passive link**, then
**Measure CSI**. Stop cancels the job. Save JSON contains only the result.
For the Python CLI, replace Lab with your network name. Shell history can
retain that name.

    .venv/bin/radioprobe --port PORT --sense-ssid Lab wifi.sense

To collect raw [fixed windows](../reference/serial-protocol.md#wifisense) in Python:

    from radioprobe import Device
    with Device("PORT") as board:
        info, = board.run("system.info")
        if "wifi.sense" in info["capabilities"]:
            frames = list(board.run("wifi.sense", ssid_hex="Lab".encode().hex()))

Python and Studio normalize each window by mean magnitude, interpolate
short gaps on the board clock and compare shape changes with a robust
baseline. Three large changes in five windows suggest motion. The
`motion_intervals` list bounds clusters of large changes in milliseconds
from capture start. A null list means the motion test could not run.
`max_gap_ms` includes the gaps at the edges of the capture. Quiet cannot
establish absence. Poor coverage, an unstable baseline or a transient can
prevent a breathing estimate. A candidate in cycles per minute requires a
shared peak from 0.12 to 0.50 Hz across coefficient groups and agreement
between the two halves. For this test each group is scaled to its baseline
and the median relative gain is removed before interpolation. This keeps
one oscillating group from imprinting its period on otherwise steady groups.
The result shows how many groups supported the peak. At least four and
at least 20 percent must support it. Accepted estimates include the rates
from both halves for comparison. A null rate means no reliable estimate. Mechanical
vibration can produce a similar peak. These experimental signals cannot
identify a person or support medical decisions.

If no matching CSI arrives, check that the selected AP is transmitting
compatible Wi-Fi frames. Try a busier dedicated link or reposition it.
Ordinary background surveys never start this operation.

## Review network and sensing quality

In Wi-Fi checks, open a local pathwatch JSONL recording under Network
timeline. Review the latest 100 observed events. ARP runs continue across
skipped TCP checks. A reboot, missing round or long timing gap splits a
run. A host-only entry requires both host TCP attempts to fail and both
probe attempts to succeed. The page reads the file locally.

CSI results show usable samples across six equal time intervals. Sparse
intervals indicate limited evidence. In the radar detail view, the median
signal change uses adjacent minute buckets only. Missing minutes never
contribute a change.

## Full-rate capture and LTE replay

Open /play in Web Studio, enable DSP and find Full-rate IQ10 in the LTE
section. Replay accepts a raw .iq10 packet without using USB. Supply
channel minus receiver center in kHz. For example, enter -5000 for a
2115 MHz channel with a 2120 MHz center. Record the center separately
when saving. The packet has no frequency metadata. A single sync peak
and a verified broadcast CRC are different observations.

Live capture requires an idle, prequalified dual-slot C6. Stop other
serial clients first. Restart & capture once pauses Bluetooth and
monitoring during a watchdog-backed trial. The same primary must return
on a new boot. Do not retry automatically if recovery is unverified.
No application image is uploaded by Studio. Each capture writes boot
selection metadata. Ordinary single-slot builds support replay only.

## Network monitoring on macOS

Open **Network** in Studio. The dashboard reads local summaries, refreshes
every 30 seconds and distinguishes skipped tests from failed requests.
Time ranges cover up to 14 days. Losing a probe does not stop host checks.
ARP timeouts alone cannot identify a switch or a gateway fault.

Set RP_NETWORK_HOME to the same private directory for Studio and all
workers (default `artifacts/network` in a checkout). Use mode 700 and
a mode 600 config.json. Do not put this directory in source control.
Configure these fields locally.

- `interface` is the host network interface, `service` the scutil service.
  Public host checks require a connected service and a tunnel default
  path to the test address. Local ping continues independently.
- Optional router checks require `gateway`, the UPnP description path
  `prefix` and `pin` (SHA-256 hex of the first UDN in rootDesc.xml).
  This checks identity for accidental changes, without authenticating HTTP.
- For the optional probe use `port`, USB `serial` and `ssid_hex` for
  an authorized open test network. The board joins that network directly.
  Paired TCP checks run from the host every five seconds independently
  of the host sampler. Disable auto-resume to keep the port free.
- `key` is the path to a private Bark key file. Set `group` if needed.
  Create an empty file named `armed` only after retiring previous senders.
  Muting pauses delivery and retains queued notifications.

Run each worker under a separate user service with the same environment
and interpreter as Studio. Use a single instance per role.

    python -m radioprobe.netwatch host
    python -m radioprobe.netwatch probe
    python -m radioprobe.netwatch alerts

The default policy reports simultaneous HTTP and public ping failure
and recovery. A trusted private Python file passed with `--policy` may
supply tick(rows, router, state, now, load_report) for custom scheduling.
This executes local code. Never use an untrusted policy.

For migration, call radioprobe.netstore.ingest(db, name, path) with a
connection from database(root) and a stable relative archive name per file.
Dated CSV and router TSV records and arp-live.jsonl samples are indexed.
Other files are retained as exact compressed bytes. Repeat after stopping
the old writer, retain the original backups and transfer compatible alert
state to alerts.json before arming. The database grows with use. Keep free
disk space available and use SQLite backup for live copies.
