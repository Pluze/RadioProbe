# USB protocol 1

<!-- page-id: serial-protocol | type: reference | audience: driver author | summary: Implement protocol 1 operations and events. -->

Use UTF-8 JSON objects with LF terminators, 115200 8N1 and one host per port.
Host requests fit in 255 bytes before LF. Use a positive signed 32-bit integer
id unique in the session and a case-sensitive op. Open a fresh session after a
board reset. Serial boot diagnostics can precede the first JSON object.

    {"id":1,"op":"system.info"}
    {"id":2,"op":"wifi.scan"}
    {"id":3,"op":"job.cancel","job_id":2}

Each reply has id and type. system.info returns result with protocol, firmware,
boot and capabilities. A radio request emits accepted, zero or more sample
objects and one done with status complete, cancelled or error. Its request id
is its job ID. One radio job runs at a time. Control requests can be interleaved
by id. Errors use type error with code busy, unknown_op, unknown_job or
invalid_request. Invalid frames without a usable id return id zero.
Cancellation suppresses subsequent observations and completes after the current
bounded driver call returns. A control result acknowledges the cancellation
request. Consumers should wait for the target job's terminal frame.

| Operation | Meaning |
|---|---|
| wifi.check | Associate with a specified open network, measure two TCP handshakes per round and disconnect. |
| wifi.path | Opt in to a local gateway echo before each pair of TCP handshakes. |
| wifi.list | Explicit passive survey with network names and authentication mode. |
| wifi.scan | Passive survey. One sample per scan result, with zero-based seq, channel, rssi_dbm and t_ms (32-bit board uptime at result reporting). |
| ble.observe | Two-second passive scan. A single summary gives devices (distinct scan entries) and report time. |
| ble.scan | Four-second active BLE scan with scan requests, no connections. One sample per scan entry. |
| ble.raw | Three-second active scan. Group identical legacy GAP reports and retain both payloads. |
| rf.watch | Search 16 channel centers, then monitor one for 32 windows. |
| wifi.activity | Receive Wi-Fi frame class counts across channels 1 to 11 twice. |
| rf.energy | 32 sequential rows of 16 channel power measurements in dBm. |
| ble.ext | Five-second active BLE 5 extended scan with both 1M and Coded PHY requested. |
| wifi.sense | 360 fixed-link CSI windows at nominal 200 ms intervals. |
| wifi.csi | Twelve 250 ms windows of Wi-Fi coefficient summaries, rotating channels 1, 6 and 11. |
| gatt.read | One explicit, read-only GATT request for a recent connectable tag and profile. |
| sdr.ring | Roll a raw IQ buffer and return one window. |
| sdr.freeze | Request an early window for the active ring job. |
| sdr.stream | Collect timestamped integrated IQ readings. |
| sdr.iq | One bounded C6 raw IQ burst. Requires integer mhz, rate and count. |
| sensor.burst | Ten-second RadioProbe Demo peripheral with a board-side timeout. |
| sensor.start | Start the RadioProbe Demo Environmental Sensing GATT service, UUID 181A, temperature 2A6E in hundredths of a degree Celsius. The demo varies the value while its worker is idle. |
| sensor.stop | Stop advertising and pause updates. Existing clients may stay connected. |

The sensor remains enabled after its start job finishes until stopped or reset.
A connected demo peer or active advertising blocks non-BLE jobs with
sensor_active. Before switching radios the worker releases only an idle BLE
stack. The next BLE job initializes it again. The device boot ID is unchanged.
Host cancellation and serial disconnection do not undo previously applied state.

## Host behavior

The Python driver rejects requests exceeding the byte limit before writing. A system.info result must declare protocol 1. A cancelled job raises an error in run; low-level receive returns the terminal frame for callers managing their own jobs. For a CLI sequence, place system.info first so a protocol mismatch stops subsequent commands.

The optional system.info fields free_heap_bytes, min_heap_bytes and
largest_block_bytes report current free internal heap, the low-water mark
since boot and the largest currently allocatable internal block in bytes.
Read them between jobs in the same boot after both stacks have warmed up.
Older images may omit fields. Missing values are unknown.

The Python CLI validates subsequent operations against the capabilities array returned by system.info. An unavailable operation returns exit status 1 before transmission. Earlier completed results remain on standard output. A failed connection yields no measurements.

The firmware reports elf_sha256 as 64 lowercase hexadecimal digits in system.info. Connected firmware acceptance compares this value with the local Arduino ELF before exercising radio jobs. This identifies the application build and does not authenticate the board or cover the bootloader.

## BLE details

Each ble.scan sample has zero-based seq, report uptime t_ms, rssi_dbm and
a 12-digit hexadecimal tag derived from the address with a random per-boot
salt. An address rotation may create a new tag. Tags do not identify people
or determine which room a transmitter is in. name_hex contains up to 29
bytes of the complete local name encoded in hex. The Python CLI also decodes
it as name with UTF-8 replacement. company_id is the little-endian company
identifier from manufacturer data. appearance is the BLE appearance code.
Missing numeric identifiers use -1. service and service_data_uuid give the
first advertised service UUID and first service data UUID, respectively.
Missing strings are empty. Treat all advertised values as untrusted claims.

## Lower-level observations

Discover both operations in system.info before requesting them. Both use the
same single-job, cancellation and terminal-status rules as wifi.scan.

### ble.raw

A three-second active legacy GAP scan requests scan responses without pairing.
The common extended controller path reports legacy advertisements
and scan responses separately. Each sample retains its event type and fills
adv_hex or rsp_hex. Correlate by tag within the scan. The driver keeps up to 128 combinations in first-seen order.
The per-boot tag uses the same salt as ble.scan. For each zero-based seq:

- adv_hex and rsp_hex encode the exact advertising and response data provided
  by GAP, each 0 to 31 bytes. They exclude link headers and CRC. A payload
  can contain a device name or persistent identifier. Keep captures private.
- event is the SDK esp_ble_evt_type_t value. first_ms and last_ms are callback
  times in unsigned 32-bit board uptime. reports counts host GAP observations,
  including repeats. peak_dbm is the strongest reported RSSI for the group.
- done.dropped counts rejected callback reports (invalid lengths or full
  table). This counter cannot measure over-the-air loss or controller filtering.
  Cancellation suppresses output and may wait for the scan window to finish.

The Python CLI adds advertising and response arrays. Each AD structure has a
numeric type and hex value unless truncated. Decoded fields include short and
complete names, UUID lists, service data UUIDs, company identifiers, appearance
and TX power. Unknown fields retain hex. A truncated structure is marked
malformed and parsing stops at that payload boundary.

### rf.energy

Each job reports 32 sequential sweeps (seq 0 through 31). The 16 power_dbm
values in each row follow ascending IEEE 802.15.4 channels 11 through 26.
Center frequency in MHz is 2405 + 5 * (channel - 11). Each dwell_us is
2048 (128 symbols of 16 microseconds). t_ms marks sweep start and span_ms
includes tuning and callback time. There is a nominal 50 ms pause between
sweeps. A cancelled partial row is discarded. The receiver reports aggregate
in-band energy. It cannot assign power to a device or decode a BLE connection.

The job releases the Wi-Fi station, which wifi.scan reopens on demand.
An active sensor demo is preserved and returns sensor_active. Radio setup,
tuning, callback or teardown failures return error with a code. Discard
incomplete runs. Neither operation captures raw I/Q or connected traffic.

## BLE 5 and channel tools

The wire version remains 1. Check system.info capabilities first. All three
new jobs return sensor_active while the temperature demo is advertising.
A busy board rejects a second job. Finish cancellation before sending another.

### ble.ext

Five seconds of active scanning on 1M and Coded PHY, no connections. A
legacy-format report may arrive through this API. legacy and connectable are
the controller event flags 0x10 and 0x01. Event bit 0x08 indicates a scan
response. primary_phy and secondary_phy use 0 for none, 1 for 1M, 2 for 2M
and 3 for Coded. sid is the controller advertising set identifier. data_hex
holds one GAP report (up to 251 bytes). Only data_status 0 is complete.
Keep incomplete fragments separate. No fragment reassembly is implied.

Each of up to 96 distinct combinations of address, type, SID, PHYs, event,
data status and payload has seq, per-boot tag, first_ms, last_ms, reports and
peak_dbm. The terminal dropped count covers local overflow only. Local names,
company IDs and assigned service UUIDs are claims, not authenticated device
identities. Keep raw exports private.

### wifi.sense

    {"id":26,"op":"wifi.sense","ssid_hex":"4c6162"}

Explicit, passive, single-job operation. Use the same SSID encoding as
wifi.check. No association or authentication occurs. After passive discovery,
pin the strongest visible match by transmitter address and channel in RAM.
Learn the most frequent PHY and coefficient length for about two seconds
(up to 16 combinations). Only matching packets contribute. A name cannot
establish ownership. The sensor demo must be off.

The host allows 100 seconds for 360 ordered samples. Each contains zero-based
seq, channel, driver phy code, coefficient buffer length in bytes (`bytes`),
window start t_ms, span_ms, accepted frames, rejected count (different
format or above 512 per window from this source), first accepted sample_ms,
mean rssi_dbm truncated toward zero and rms. Timestamps wrap at 2^32 ms.
The first four bytes are always skipped. Each of 32 equal-index groups
reports RMS complex magnitude over all remaining pairs in that group and
all accepted frames, in driver units. Empty windows retain null sample_ms,
rssi_dbm and rms. No identifiers, headers, payloads or phase are emitted.

Cancellation is checked after the scan, during learning and between short
waits. The worker disables reception and releases Wi-Fi before completion.
Errors include invalid_target, ap_missing, no_csi, scan_failed, csi_config,
capture_stalled and wifi_release. Retry only after terminal status or USB
recovery. A sparse but complete capture is distinct from a transport fault.

### wifi.csi

Each sample has seq, channel, start t_ms, actual span_ms, frames, pairs,
mean_dbm and rms. Four passes use channels 1, 6 and 11. The station listens
without joining a network and releases Wi-Fi after the job. No Wi-Fi packet
headers, addresses or payloads are copied into results. The CSI callback skips
an invalid initial word when flagged. It divides each coefficient buffer into
eight equal index ranges and accumulates squared complex magnitudes. rms is
the square root of each group's mean squared magnitude in driver units, not
calibrated power or a fixed subcarrier index. mean_dbm is the arithmetic mean
of per-frame RSSI in dBm. Empty windows have zero frames, null mean and null
bins. Wi-Fi CSI cannot attribute BLE signals to devices.

### gatt.read

    {"op":"gatt.read","id":7,"tag":"0123456789ab","profile":"model"}

Provide a 12-character lowercase hexadecimal tag from the last complete
ble.ext within 60 seconds, for an authorized connectable peer. New extended
scans invalidate the previous list. A reboot changes the tag salt. There is
no automatic peer selection. The model profile reads Device Information
0x180A / Model Number 0x2A24. The fixture profile reads only the project
test service 5b67a930-67be-44a5-925e-e76b3331ed01 and its characteristic
ending ed02. No write, pairing, subscription or protected data request is
implemented. A successful response contains one sample with seq, tag, profile,
value_hex (1 to 64 bytes) and t_ms, then done. The client closes its connection.
Cancellation can wait for the current bounded connection or attribute call.

Invalid arguments return invalid_target. An expired, missing or ambiguous
target returns unknown_or_expired_tag. Missing services, denied reads or link
failures are errors, not evidence of device identity or absence.

## Passive monitors

Both use accepted, zero-based sample seq, board uptime t_ms at window start,
elapsed span_ms and done. Reject sensor_active. Cancellation takes effect
between energy readings or Wi-Fi windows. Discard incomplete jobs on failure.
Both release their radio mode before done.

### rf.watch

Eight preliminary sweeps use the rf.energy channel order and dwell. Select
the first maximum even in a quiet room. Return 32 windows on that fixed
channel (11 through 26), each with center_mhz, search_dbm (initial maximum),
min_dbm, peak_dbm, hits (readings at or above threshold_dbm of -75),
samples (32) and dwell_us (2048). Search readings are excluded from hits.
There are gaps between readings. The sample fraction is not airtime.
Energy errors match rf.energy. The channel center is not a carrier estimate.

### wifi.activity

Two passes on channels 1 through 11, with 10 ms settling then 200 ms
reception per channel. Each sample reports mgmt, ctrl, data and their sum
frames for matching driver callbacks with zero RX error. peak_dbm is null
when empty. Counts can include retransmissions. Only RX metadata is used.
Errors include activity_wifi, activity_config, activity_channel and wifi_release.

## Passive frame and trend surveys

Both reject sensor_active. Cancel between 250 ms windows for wpan.frames,
or request a scan stop for ble.trend. A cancelled acquisition is incomplete.
Neither operation returns payloads or addresses.

### wpan.frames

Receive once on each IEEE 802.15.4 channel from 11 through 26. Each row
has zero-based seq, channel, t_ms at window start, span_ms (nominal 250 ms),
frames, beacon, data, ack, command, other, peak_dbm and mean_lqi. The five
counts partition driver-reported frames by the low three frame control bits
(0, 1, 2, 3, remaining). LQI is a unitless driver value from 0 to 255.
Both strength and quality are null for an empty window. A zero count does
not establish a quiet channel or rule out a network. The receiver cannot
identify a higher-layer protocol from frame type alone. Errors include
wpan_enable, wpan_config, wpan_receive, wpan_sleep, wpan_disable and wifi_release.

### ble.trend

One passive 1M scan over eight seconds. Each sample has seq, per-boot tag,
reports, t_ms (scan start), bin_ms (1000) and eight peaks_dbm values. Each
is the strongest report in a one-second bin or null if absent. Group by
advertiser address, up to 96 rows. done.dropped counts omitted reports
(including unavailable RSSI, anonymous, late or overflow). Uses the same
controller errors as ble.ext and can return tag_failed. Rotating addresses
can split a device across tags. Observations do not authorize a GATT read.

### Host operations

rf.compare and rf.log are client workflows over rf.energy and system.info.
They are not serial op names. See the [control panel](../use/control-panel.md)
for the shared change detection rules and [setup](../use/setup.md) for CLI use.

## Health and received report timing

system.info adds uptime_ms (unsigned 32-bit milliseconds, wraps), die_c
(chip temperature in degrees Celsius, null if unavailable) and reset_reason
(numeric ESP-IDF esp_reset_reason value). A changed boot value means the
prior session ended. The reason alone does not prove a failure.

ble.trend adds gap_ms and jitter_ms. They are the arithmetic mean and
population standard deviation of milliseconds between successive GAP
callbacks for the same tag within the scan. Both are null with one report.
These include duplicates and missed advertisements. They are not the
transmitter's configured advertising interval. Using 32-bit integer sums
of squared gaps is safe because their sum of durations is at most 8000 ms.

The local [Studio dashboard](../use/control-panel.md) uses the existing
passive operations. Scheduled experiments and replay are host workflows.

### Native client acceptance

The bounded run method accepts one result for system.info or job.cancel.
For radio jobs it requires one accepted frame before any sample, contiguous
integer sample sequence numbers starting at zero and a complete terminal
frame. Only samples for the current request count. Status errors and
cancellations terminate the run as failures. Control traffic interleaved
by other request IDs belongs to the low-level caller.

A successful rf.energy or rf.watch has 32 samples, wifi.activity has 22,
wifi.sense has 360, wifi.csi has 12 and wpan.frames has 16. ble.observe and gatt.read have
one sample. Sensor start and stop have none. Variable scans may return
zero rows. Sequence validation cannot reveal a missing final sample in
a variable scan without a count reported independently by the producer.
A sample callback is provisional until the terminal frame passes.


### sdr.iq

    {"id":42,"op":"sdr.iq","mhz":2437,"rate":40,"count":4096}

Use a center of 2412 to 2462 MHz in steps of 5, a rate of 16, 40 or 80
MS/s and 256 to 16380 complex samples. Invalid requests return invalid_iq
before acceptance. An active sensor returns sensor_active. BLE and Wi-Fi
measurements are serialized. Wi-Fi station mode is released before sending
chunks. A hardware timeout or failed buffer guard returns iq_incomplete.

With iq_wide in system.info, sdr.iq accepts wide=true for integer centers
1960 through 2670 MHz. This is a tuning request without lock confirmation.
With iq_dual, count=28672 selects a two-bank shot at rate=16 and pair20=true.
The first sample includes start_index and next_index (0..16383) and handoff
(14000..15500 pairs). Require (start_index + handoff) modulo 16384 to equal
next_index. The hardware cursor advances without a restart. Reject a broken
arc, missing marker boundary or insufficient combined length. The low 20
bits of an incrementing test counter trigger iq_counter. Other modes retain
their original limits.

With iq_frame, request sdr.iq with rate=16, decimate=10 and no pair20
field. Count is output pairs at 1.6 MS/s. For count=16000, each pair is
two little-endian unsigned 16-bit sums of ten biased I and negative Q
components. Subtract 5120 per lane and divide by 8192. For count=32000,
each lane is one byte containing floor(sum / 40). Subtract 128 and divide
by 128. Negate the second component in both modes. The 64,000 bytes
arrive in 288-byte chunks with a shorter final chunk, zero-based seq,
output pair offset and CRC32 per chunk. Each chunk repeats decimate,
rate, count, mhz, visits (15 or 29), source (input pairs including the
discarded tail, within 48 of visits times 11200) and worst (maximum
processing cycles before a switch, below 111800). Reject inconsistent
metadata, gaps, CRC failures and incomplete jobs. The worker checks
cursor age, adjacent marker transitions and processing deadlines while
the modem fills alternating banks. Failure invalidates the whole shot.

For ordinary raw captures, sample seq starts at zero. Each chunk echoes mhz, rate and count, and
includes offset in complex samples, iq in lowercase hexadecimal and crc
as the unsigned decimal CRC32 (zlib) of the decoded chunk bytes. Each
sample uses three little-endian bytes. Bits 0 to 9 are signed I and 10
to 19 signed negative Q. Bits 20 to 23 are zero. Normalize by 512 after
sign extension. All but the final chunk hold 112 samples. Discard the
burst on missing, corrupt or inconsistent chunks or incomplete terminal
status. Cancellation is observed after bounded driver work and between
chunks. USB speed limits update frequency independently of sample rate.

### sdr.ring and sdr.freeze

    {"id":43,"op":"sdr.ring","mhz":2437,"rate":40,"count":8192,"duration_ms":2000}
    {"id":44,"op":"sdr.freeze","job_id":43}

Use Wi-Fi centers (2412–2462 MHz, step 5) and sdr.iq rates, 256 to 8192 pairs and 100 to 8000 ms.
The first chunk adds ring_us, probes, stalls (unchanged pointer checks),
cursor and frozen (early stop). Chunks hold up to 96 pairs with the same
packing and CRC as sdr.iq. Freeze preserves the window. Use job.cancel
to discard it. Wait for the original job to finish before switching modes.

### sdr.stream

    {"id":45,"op":"sdr.stream","mhz":2442,"duration_ms":500}

Use Wi-Fi centers (2412–2462 MHz, step 5) and 100 to 8000 ms. Expect four readings per ms.
Chunks carry seq, offset in readings, mhz, period_us (250), crc and
samples. Decode hexadecimal samples into up to 24 little-endian triples
of uint32 elapsed microseconds, int32 I sum and int32 Q sum. Check CRC32
over decoded bytes. Reject incomplete jobs, including stream_overflow
when USB falls behind the 8192-reading queue. Timer jitter and integrator
rearming affect the effective time covered by each reading.

### sensor.burst

No parameters or sample frames. An active peripheral returns sensor_active.
On an idle radio, start the existing demo and update its simulated value at
500 ms intervals for up to ten seconds. A job.cancel request ends the wait
early. The worker requests advertising shutdown before the terminal frame.
Check for demo_stop on shutdown failure. Existing sensor.start behavior is
unchanged.

## Named Wi-Fi survey

Request `wifi.list` only when the operator wants names. It adds
`ssid_hex` (up to 32 bytes of lowercase hexadecimal as returned by the
driver), `auth_mode` (nonnegative SDK authentication code) and `open`
(true for mode zero) to each anonymous survey sample. Neither survey
reports BSSIDs. Match bytes, since decoded text can be lossy.
Names do not authenticate an access point.

Both surveys discard their scan rows and switch the station off before
sending done, including after cancellation or a failed scan. Cancellation
waits for the bounded driver call to return. A station shutdown failure
reports done with status error and code wifi_release. A completed empty
survey or zero BLE observations is a valid measurement.

## Independent Wi-Fi check

    {"id":23,"op":"wifi.check","ssid_hex":"4c6162","samples":2}

Supply 1–32 nonzero SSID bytes as lowercase hexadecimal and an integer
sample count from 1 through 240. Invalid targets fail before acceptance
with `invalid_target`. The worker passively scans, chooses the strongest
visible open match and pins that BSSID for this job. It uses RAM storage.
Association and IPv4 acquisition have a combined ten-second wait after
the scan. A running demo sensor prevents association.

Each sample has zero-based `seq`, round start `t_ms` (32-bit board uptime),
`channel`, `rssi_dbm`, `tcp1_ms` and `tcp2_ms`. TCP connects run in order to
1.1.1.1 and 8.8.8.8 on port 443 with a 1200 ms timeout each. A value of
-1 means connect failed, including refusal or timeout. No payload is sent.
Newer firmware includes `tcp2_offset_ms` (second start relative to
round start) and `span_ms` (elapsed through both attempts). Both include
time spent waiting on failures. Accept older frames without these fields.
Round starts are approximately three seconds apart. The Python driver allows
20 seconds plus four seconds per requested round and require the full count.

Cancellation takes effect between blocking calls, including after the scan
or an in-flight connect. The worker disconnects and stops Wi-Fi on exit.
Closing USB alone leaves the bounded job running. Errors include
`sensor_active`, `station_setup`, `scan_failed`, `open_ap_missing`, `join_timeout`,
`link_lost` and `wifi_release`. A complete job may contain failed connects.

### Optional first hop

    {"id":28,"op":"wifi.path","ssid_hex":"4c6162","samples":2,"channel":6}

Use the same target, sample count and timing budget as `wifi.check`.
An optional integer `channel` from 1 through 14 narrows the scan to
visible open matches on that channel. The strongest eligible match wins.
There is no fallback to another channel. Only use locally permitted channels.
An association still present at the ten-second deadline without IPv4
readiness returns `address_timeout`. Other join timeouts return `join_timeout`.

Before each TCP pair the board attempts one IPv4 ICMP echo to its assigned
on-link gateway with TTL 1 and a 400 ms reply window. No command can set
the destination. Each sample adds two fields. `gateway_ms` is an integer
round trip in milliseconds including zero, -1 for no matching reply, or
null when the measurement was unavailable. `gateway_lead_ms` is the
nonnegative time from the start of the gateway check to `t_ms`, which
still marks the TCP pair. Subtract the lead modulo 2^32 for the check
start. The board checks cancellation while waiting and releases the socket
before TCP. No gateway or station address appears in the result.
A silent gateway may filter ICMP. Compare replies with working rounds on
the same link before interpreting missed replies.

See the [Wi-Fi compatibility decision](../changes/wifi-check.md) before adding automatic surveys.

### One-second first-hop observations

Require system.info field `path_arp_hz: 1` before opting in. Older boards
may ignore extra parameters. Example for an authorized open network:

    {"id":29,"op":"wifi.path","ssid_hex":"4c6162","samples":60,"arp_1hz":true}

The CLI accepts `wifi.path --arp-1hz --open-ssid Lab --samples 60`.
When system.info advertises `path_tcp_every`, add `--tcp-every 10` to
attempt both TCP targets on sequences 0, 10, 20 and so on. Zero disables
TCP. The wire field `tcp_every` accepts integers 0 through 60 with
`arp_1hz` and defaults to 1. Scheduled omissions have `tcp_skipped=true`
and null TCP times, offset and span. ARP and gateway ICMP remain active.
Python pathwatch.watch accepts the same keyword and schedules the host
pair on matching rounds after calibration. Other monitoring processes
are independent. The summary counts skipped rounds separately and
reports consecutive ARP timeouts in gateway_segments even without TCP.
A missed board round or boot change breaks the segment.
The default limit is 240 samples unless extended as described below. Without this flag timing is unchanged.
One request per round targets only the assigned on-link gateway. The radio
matches a downlink ARP reply for this station and AP within 400 ms. No
address or packet data is returned. ARP has no transaction identifier;
a late, unsolicited or proxy reply is possible. A missing observation
cannot distinguish radio loss, filtering and gateway failure.
`arp_ms` is 0–399 ms from round start, -1 for no matching reply, null if
the request could not be issued. ICMP runs during that window. The two
fixed TCP attempts start after ICMP and share a 450 ms budget. The
`gateway_lead_ms` field now includes ARP setup. `round_ms` covers the whole
round before USB output. Check cadence with (t_ms - gateway_lead_ms) modulo
2^32. Cancellation is checked between socket polls and during idle waits.
Setup or socket failures may end a job with gateway_unavailable, arp_setup
or socket_unavailable. Rejoining between jobs leaves unmeasured time.

Python radioprobe.pathwatch.watch uses the previous sample's USB arrival
minus round_ms to schedule the next pair of host connections. skew_ms
estimates host start offsets relative to round start, not TCP start.
Transport latency limits precision. The first row or either absolute offset
over 100 ms produces null host_ms. summarize(rows, origin, period, window)
takes Unix seconds and a fixed half-window in seconds. It separates
fully paired samples, partial results and missing observations. Gaps
break segments. Only observed_onset segments have a preceding paired
success. Studio comparison and legacy agent workflows retain their
existing slower timing and do not request this opt-in mode.

The Python watcher keeps both measured host results in host_raw_ms even
if clock alignment fails. pairing is paired, calibration (first round),
missed_deadline, skew (either offset exceeds 100 ms), or unavailable
(a local socket error). Only paired rounds populate host_ms. First rounds
establish phase and must not be counted as scheduler failures. The host
uses progressively shorter sleeps to reduce timer coalescing. Neither
the cadence nor the alignment threshold guarantees real-time execution.

### Continuous gateway diagnostics

Only wifi.path with arp_1hz true can exceed 240 rounds. Require
system.info path_max_samples (86400) before requesting an extended
job. Python pathwatch.watch(board, ssid_hex, samples=3600) keeps one
association, sequence and lease across the old batch boundary. The
ordinary CLI and Studio keep their short limits. For extended jobs
Device sends system.info with job_id matching the active request every
ten samples. Without a matching heartbeat for more than 30 seconds
the firmware exits with host_timeout at a round boundary. job.cancel
still works. Loss of association terminates the job. A retry starts a
new sequence and the gap is unmeasured.

Each fast sample reports beacons from the associated BSSID between
round starts (first interval incomplete), dhcp_state and dhcp_tries
from the station DHCP client, lease_age_s in coarse timer increments,
and lease_s from the offered lease. State 10 is bound, 5 renewing,
4 rebinding, -1 unavailable (ignore lease values). Healthy beacons
indicate AP transmissions, not successful uplink forwarding. A bound
lease does not imply that a DHCP server is currently reachable.
Neither a silent ARP target nor an empty beacon interval identifies
a failed switch or gateway.

### Link evidence on one-second jobs

Newer fast samples include mac_changes (cumulative changes in the sender
hardware address of the first matching gateway ARP reply in each round)
and virtual_kind (last observed prefix: -1 unknown, 0 other, 1 IPv4 VRRP,
2 HSRP v1/v2). A missed reply retains the last classification. Compare
only within a job. A virtual address may survive failover.

For the preceding interval between round starts, group_arp counts group
ARP frames from this AP and gateway_announce counts those with both IPs
equal to the gateway. bpdu counts recognized standard bridge-group
configuration, rapid, MST common-header and notification frames.
topology_flags counts notifications or frames with the topology change
flag; root_changes counts observed root ID transitions. The first
interval is partial. Counts are observations, not authenticated events.
Repeated frames may be counted. AP filtering, sleep and loss may hide
frames entirely. These are not router WAN packet classifications.
Only counters and prefix classes leave the probe. No MACs or bridge IDs
are exported. Legacy frames without these fields have unknown coverage.

### Optional compact C6 burst transfer

If system.info advertises iq_pair20 true, a client can request pair20 true
for sdr.iq or sdr.ring with an even count. Studio negotiates this automatically.
Without the option the legacy layout and chunk sizes remain unchanged.
Each compact sample frame echoes pair20 true. Two successive words are
encoded in five little-endian bytes, low to high: I0, Q0, I1, Q1, ten bits
per signed lane. No quantization occurs on the board. CRC32 covers the
packed bytes before hex encoding. Offset and count remain complex sample
units. A full burst chunk holds 128 samples, a ring chunk 112. Only the last
chunk can be shorter. A wrong format, offset, size or CRC invalidates the burst.
Capture timing, freeze and cancellation are unchanged. Integrated stream
readings are not IQ pairs and do not support this option.

Studio uses a Hann FFT peak to resolve half-record phase ambiguity for
isolated tones. The offset is relative to the nominal center, not a measured
oscillator error. Estimates require at least 95% of windowed power in three
bins and 0.98 normalized coherence, away from DC, clipping and band edges.
Center tone sets the digital mixer and analyzes a copy; stored IQ and tuner
settings remain unchanged. No LTE waveform, reference cell or S31-specific
DMA engine is required.

### Optional resident capture trial

Only provisioned builds accept the control request
`{"id":3,"op":"sdr.trial","boot":123,"confirm":"one-shot"}`.
Use the current system.info boot identifier. This operation cannot run
with a job, advertisement or peripheral connection. Ordinary builds
reject it. A result with restarting=true and mhz acknowledges a pending
one-shot reboot. It does not prove capture. The client sends the four
ASCII bytes IQ10 during the trial's short receive window and validates
the length-prefixed visits and CRC described in the capture README.
The primary returns by watchdog rollback. Verify a new boot with the
same primary ELF digest before accepting the packet. Never reissue the
reboot request on timeout. Each trial updates OTA metadata in flash.
