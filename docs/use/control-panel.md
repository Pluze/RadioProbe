# MATLAB control panel

<!-- page-id: control-panel | type: task | audience: operator | summary: Connect and collect wireless observations. -->

Connect the XIAO by USB and release its port in other serial clients. From
the project root run `addpath('host/matlab'); radioProbeGUI` in MATLAB.
If multiple devices are attached, pass the exact serial port to radioProbeGUI.
Confirm the displayed firmware and protocol version.

At 560 by 420 pixels, the panel groups controls above the results and keeps
the first measurement rows in view. Scroll down in smaller windows. At 790
by 600 pixels or larger, controls move beside the results and plots.

Scan Wi-Fi to see one row per result, with channel, RSSI in dBm, and the
board's report time in milliseconds. BLE observation returns the number of
distinct entries seen during a two-second passive scan. Start the temperature
peripheral to advertise RadioProbe Demo; stop it when finished. A phone with
a BLE client can inspect service 181A and characteristic 2A6E.

The status line describes the latest attempt. On failure check the cable,
port owner and device firmware. Repeat the operation and confirm the status
and table correspond to that operation.

Each action rechecks firmware compatibility and advertised capabilities. Starting an operation clears previous results. A failed connection leaves controls available for retry after reconnecting the device at the same port.

## Radio observations

BLE packets (3 s) groups repeated legacy broadcasts and scan responses.
Scroll horizontally to inspect payload bytes. The status line reports
discarded callbacks. Tags expire on reboot. Avoid sharing packet captures.

RF energy (16 ch) updates a heat map while the board sweeps. Each row is
one pass from 2405 to 2480 MHz. The scale shows detected power in dBm with
a fixed color range of -100 to -30. Values beyond the range use the end
colors. Use the CLI for exact numbers. Stop the temperature demo first.

## Radio toolbox

Reconnect refreshes the current board and firmware information. Each action
opens a fresh serial session. For a completed job, Save JSON writes the
firmware identity, UTC capture time and original frames under the local
artifacts/captures folder. Exports can contain nearby device identifiers.

- BLE 5 extended shows legacy and extended formats, primary and secondary
  PHYs, connection flags, repeated reports and a short advertising summary.
  Scroll to the right for the original payload.
- Wi-Fi CSI displays 12 time windows. Empty windows are marked explicitly.
  Compare the eight magnitude bins only under similar reception conditions.
- GATT read requires the tag of your own connectable device from BLE 5
  extended. Enter model for the public model number. Cancel the dialog if
  the device cannot be identified. The fixture profile is for testing only.

## Signal monitors

Stop the temperature demo first. Peak watch searches 16 channel centers
and plots minimum and peak energy on the strongest one. A new run can
choose another channel. The percentage counts readings at or above -75 dBm.
Wi-Fi activity stacks management, control and data frame counts over two
short visits per channel. Overlapping channels and weak signals can affect
counts. Save JSON retains individual windows for comparison.

## Passive monitors and change logging

Stop the temperature demo before measuring. Keep board position and antenna
orientation fixed when comparing readings.

- 802.15.4 frames counts beacon, data, acknowledgment, command and other
  frames on channels 11 through 26. Dashes indicate no strength or quality
  measurement. Frame counts cannot distinguish Zigbee from Thread.
- BLE trend shows eight consecutive one-second peak RSSI values per temporary
  tag, sorted by report count. A dash is a missing observation.
- Compare RF measures two consecutive 32-sweep windows. Base and Now are
  median dBm per channel. Hits counts readings at or above -75 dBm out of 32.
- Log changes repeats this comparison against the first window for up to
  one hour. Stop log finishes the current window. Each complete window is
  appended to a new file under artifacts/captures. Hover over the final
  status for the path. Save JSON stores the baseline, last comparison and
  log path. Closing the panel may discard the current unfinished window.

Each window samples 16 centers from 2405 to 2480 MHz in 5 MHz steps.
Flag Changed when median power shifts by at least 10 dB in either direction
or the hit count changes by at least eight. These are heuristic thresholds.
Short bursts can appear in peak_dbm without triggering an alert. Movement
or ordinary traffic may trigger one. A change does not identify a transmitter.
Log rows include UTC completion time, board uptime, boot and firmware digest,
cycle number, median_dbm, peak_dbm, hits, delta_db, delta_hits and
changed_channels (IEEE channel numbers). A board restart ends the run.

## RadioProbe Studio

Follow [setup](setup.md) to launch the local web console. The top controls
configure the next experiment. Live board health updates after each job.
During replay, the metrics correspond to the selected recording and time.

1. Choose Full survey for five consecutive passive jobs or check the modes
   individually. Continuous RF maximizes energy coverage. BLE finder and
   CSI changes favor successive observations on a single radio mode.
   Health reads telemetry alone. Set cycles, rest seconds between cycles
   and the dBm trigger, then Start recording. One experiment owns USB.
2. Select a waterfall column or a center frequency. The vertical axis is
   elapsed host time, with recent sweeps at the bottom. The trace below
   follows the selected channel in sample order. Radio modes take turns.
   A blank region can correspond to a different radio job. No raw IQ or
   demodulated audio is captured. Sound is opt-in. The strongest channel
   sets pitch and detected power sets volume above -85 dBm.
3. The interference table uses up to 32 visible sweeps. Hits are readings
   at or above -75 dBm. Longest counts consecutive hits. Frequent means
   at least half the visible samples. Burst means fewer nonzero hits.
   Each complete acquisition is compared with the median of the last
   nine complete fingerprints using the change rules above. The first
   acquisition seeds the reference. These flags do not establish a cause.
4. A trigger saves up to ten preceding and ten subsequent sweeps around
   the first threshold crossing. Additional peaks during the post window
   are merged. The label reports the strongest channel from the trigger
   onward and actual pre/post counts. Gaps over 500 ms and mode changes
   shorten clips. Select a highlighted event to replay it, then Save clip.
5. Pick a UTC recording and drag the time control. Play, pause, speed and
   View change playback. Latest follows the newest recording. The timeline
   links the newest 200 events. The JSONL files under artifacts/studio
   contain the full stream, including plan, health, sensor windows, clips,
   errors and end status. Use Export JSONL after loading a complete file.
   An interrupted run without a complete end record remains partial.
6. For periodicity choose Continuous RF, collect at least 64 sweeps and
   select a long enough view. Find period fits sinusoidal components to
   the last 4096 visible samples using SciPy Lomb-Scargle with a floating
   mean. The search spans at least three cycles, up to 0.45 divided by
   the median sample interval. Normalized power below 0.15 is labelled
   weak. This is a heuristic, not a significance test. Gaps, scan timing
   and aliases can create spurious peaks. For similarity, pause at one
   time, Mark A, seek to another time and Compare B. The last 32 visible
   sweeps per selection give Pearson correlation and RMS difference in dB.
7. Select a temporary tag of your own BLE device. Signal level is the
   median of the last three available bins. With six or more observed
   bins, a shift of 4 dB between the first and last three indicates
   stronger or weaker reception. Three final missing bins give missing.
   Updates require a new eight-second scan. Rotating addresses, movement
   and obstruction affect readings. Distance in meters is not inferred.
8. CSI displays eight RMS groups over up to 64 windows on one channel.
   Color is relative to the visible maximum. At least three frames and
   two windows within two seconds are needed for a comparison. Variation
   is half the L1 distance between unit-sum magnitude vectors as a percent.
   The first five changes train the gate. It is the larger of 5 percent
   and the median plus five median absolute deviations of up to 24 prior
   changes. A change can reflect motion, path changes or different senders.
   This experimental indicator does not establish presence or identity.

### Recovery and earlier recordings

The header describes the server. The recording selector reports the
selected file's own outcome. A file without its final end record is partial,
even when a later recording completes. Only complete lines appear in replay.
Wait for all pages before exporting. A partial export preserves available
rows without inventing an end record. Stop applies to the live recording
selected by this page. Use Latest before stopping a different recording.
If a worker cannot start, retry after addressing the error. Old recordings
remain available. A new experiment starts with a new file.

## Presence radar

In Studio open **Presence radar** at [/radar](http://127.0.0.1:8765/radar)
and choose Start monitor. Keep the host process running. Closing the browser
leaves monitoring active. Stop monitor waits for the current job to finish.
Stop it before using Studio recording, another client or a firmware updater.
The service starts idle after a host restart. Never expose it on the network.

Each passive ble.trend job observes eight seconds followed by a one-second
rest. The host schedules a passive Wi-Fi survey about once a minute if
available. Wi-Fi rows count scan results on each channel, not client devices.
BLE tags represent broadcasts in range, including signals through walls.
The board reports no bearing. Dot angles only separate signals. The radius
shows smoothed RSSI. Use authorized environments and label only known devices.

- Select a dot or row. First and last times are host scan completion times.
  Received time sums one-second bins with reports. Hourly meters show the
  number of distinct minutes with reception in each trailing hour.
- The median of nonempty one-second peaks updates the previous level with
  weight 0.45. Near starts at -55 dBm and Mid at -72 dBm. Optionally enter
  the measured level at one meter for this transmitter. The indoor model
  uses 10 raised to (reference minus level) divided by 25 as the exponent.
  This heuristic cannot provide precise distance or occupancy.
- A missed scan fades a dot. Three missed scans without dropped reports
  mark signal loss. Dropped scans do not increment misses. A subsequent
  observation increments visits. Gaps over 35 seconds, USB retries and stops
  pause observation without creating departures. A changed boot or image
  requires operator review and a fresh start. Reconnect delays grow from
  five to sixty seconds. No reset or flash operation is issued.
- A first visit is New. Repeat indicates multiple visits. Regular takes
  precedence after 60 scans spanning 15 minutes or more. Only a nonempty
  label marks a signal Familiar. Clear the label to undo. Address rotation
  and reboot may split one device into several tags. Never infer identity
  or trust from repeated reception.
- Search History for inactive entries. The local SQLite database under
  artifacts/studio/presence.sqlite3 contains hashed per-boot keys, user
  labels, calibrations, signal statistics and channel aggregates. It stores
  no raw addresses or advertisement payloads. During monitoring, hourly
  cleanup retains roughly a day of scans and minute levels, seven days of
  events, and cumulative summaries until seven days of inactivity. Pausing
  also pauses cleanup. Stop monitoring and confirm Clear history to delete
  radar records without changing Studio recordings. Protect local backups.

### Local reports and optional Bark delivery

The radar shows a Chinese preview for today and this week. Typical simultaneous
BLE counts use the 10th and 90th percentiles of completed scans. The count of
distinct tags over time can be much larger because of address rotation. Coverage
counts local minutes with at least one observation, including partial minutes.
The Wi-Fi peak uses stored survey counts only. At migration only the latest
Wi-Fi survey is available. Earlier peak values cannot be reconstructed.

To opt into delivery, put only your own Bark device key in a private file
named artifacts/studio/bark.key, readable and writable by its owner only
(mode 0600). Never paste it into an issue, URL, commit or capture. The worker
reads the file for each delivery. Remove it to disable external delivery.
The [Bark JSON API](https://github.com/Finb/Bark/blob/master/docs/en-us/tutorial.md)
receives the key and a Chinese message over HTTPS. Messages include summary
counts, dates, times, local signal numbers and possible categories or brands. They omit device keys from the displayed text,
raw or hashed radio identifiers, labels, radio payloads and serial port details.

All three switches default on when configured. Change each in Reports & alerts.

- After starting or reconnecting, the first two minutes establish a baseline.
  Only previously unseen, unlabeled BLE tags first observed after this window
  qualify. They must reach a median of at least -65 dBm in three consecutive
  scans during their first 20 minutes. Lost reception resets the streak.
  An increase in concurrent strong signals must also persist (see below).
  The notifier groups currently qualifying signals and sends at most one
  alert every 15 minutes. A transient signal may appear in a report without
  generating an alert. Neither a strong signal nor a new tag proves entry.
- Daily at 08:00 local time, report yesterday. Monday at 08:05, report the
  last Monday through Sunday. Reports count qualifying new tags even if
  immediate delivery is muted. The dashboard also shows technical counters.
  Weekly totals deduplicate tags across days. The first period can be partial.
- Keep Studio running and the computer awake. The sender uses a separate
  thread and checks every 12 seconds. It retries failures with delays starting
  at one minute, capped at one hour, for the current report or a still-present
  alert. Missed runs catch up for the latest eligible period only. Local
  receipts suppress repeats after success. A timeout after server acceptance
  may still duplicate a push. A server receipt cannot confirm phone display.
- The local database retains daily counts and hashed per-day membership for
  today and the previous 15 calendar dates during monitoring. Clear history
  deletes these records and delivery receipts, preserving switches and the key.
  It does not recall messages already sent to Bark.


### Signal notes in reports

Open a radar row for a seven-calendar-day summary. The same local number
links it to a notification. A report highlights up to two signals. It favors
strong new signals, then labeled or frequent observations. The second slot
favors specific type evidence, then returns. First sightings and returns after three missed clean scans
count as appearances. Restarting a receiver is a resumption. Times describe
radio reception and inferred loss, never a person's movements. Day and week
counts use only data inside the named interval. A recurring hour requires
the same event in that hour on three distinct dates in the interval. Minutes
with any reception count once. Partial data can hide or split patterns.

A label marks a signal familiar. A newly confirmed strong unlabeled signal
can be highlighted even if immediate alerts were muted. Reports describe
other frequent reception as common after three days or 15 distinct minutes
of reception. Frequency does not establish trust. Rotating tags are never
joined, including across board boots.

Enable Request public BLE details for optional brand and type hints. This
setting defaults off and persists locally. While enabled, a capable board
performs an active three-second ble.raw about once per minute with a
four-second ble.scan fallback for boards without raw support. It sends
scan requests without pairing or connecting. Only use this for authorized
surveys. Disabling it stops future requests after a pending scan. Historical
hints remain until expiry or Clear history. Company identifiers and appearance
use a subset of [Bluetooth SIG Assigned Numbers](https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/Assigned_Numbers/out/en/index-en.html).
Recognized public name prefixes or a generic input service may supply a type.
A company ID alone cannot determine the product or manufacturer. Conflicting
claims yield unknown. Raw names and payloads are discarded. Signal numbers,
category hints, daily reception summaries and transition times use the
same retention as daily report data. The original minute history is used
when upgrading, and cannot recover earlier brand claims or exact times.

### Product hints and quiet tag changes

The roster and detail panel separate a company hint from a product
estimate. Search by family or company. Raw advertisements and responses
are reduced in memory, using only the board's existing per-boot tag within
a survey. No pairing, GATT connection or address resolution is involved.
The receiver discards packet bytes and names. A company number alone
never justifies an iPhone, Apple Watch or AirPods label.

- Apple company data plus a phone or watch appearance can suggest an
  iPhone or Apple Watch. Explicit product terms in local names are weak
  hints. The generic audio appearance alone does not establish AirPods.
- A complete, recognized [public audio product announcement](https://github.com/feyzullahdemir/Apple-airpods/blob/main/Proximity%20Pairing%20Message.md)
  can suggest a specific AirPods family. Unrecognized codes stay generic.
  Conflicting category evidence is marked uncertain. These fields can be
  absent, incorrect or imitated. Test coverage for synthetic packets does
  not establish that a specific product is present.
- A new strong tag is compared with room totals, without assigning it an
  old tag's identity, trust, range calibration or history. Each qualifying
  scan must exceed the upper median of up to five strong counts preceding
  first observation (at least three in 90 seconds). The smallest increase
  across the last three scans limits the number of new alerts in that
  batch. Without a sustained increase, the change stays in local history
  and contributes to Quiet tag changes instead of a new alert.
- The trade-off is deliberate. Two different devices can replace each
  other without a notification. Unrelated changes in reception or a
  long overlap during rotation can still cause a notification. This
  filter cannot count unique physical devices or guarantee deduplication.

### Interpreting evidence in the radar and reports

Select a signal to see its evidence and reception quality. The host uses
the existing detail scan and standard [Bluetooth assigned numbers](https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/Assigned_Numbers/out/en/index-en.html).
It combines the company, device appearance, recognized product words,
audio product codes, advertised services and service-data identifiers.
A solicitation is a request, so it does not establish a capability.

A keyboard appearance plus a matching input service offers two supporting
clues. An input service alone gives a function and cannot establish a
keyboard. An environmental service, an audio service or [Fast Pair](https://developers.google.com/nearby/fast-pair/specifications/characteristics)
can indicate functionality. An iBeacon frame or [Apple Nearby Info](https://github.com/furiousMAC/continuity/blob/master/messages/nearby_info.md)
suggests a broadcast purpose only. Incompatible specific types produce a
conflict. Repetition alone never upgrades confidence or familiarity.
Support labels describe evidence, not probabilities or verified identity.

Reception describes eight-second windows in which the tag was heard.
Coverage divides the number of one-second bins with reception by the
total bins in those positive windows. At least 75 percent is continuous,
at most 35 percent intermittent. A majority of window medians at or above
-55 dBm is strong, a majority below -72 dBm weak. Missing windows are
excluded from this metric. It cannot determine how long someone stayed.
RSSI and Wi-Fi channel counts are never used to identify or join devices.

Daily and weekly reports count distinct observed tags with type, function,
broadcast family, company-only or conflicting evidence. Counts may be
partial during upgrades. Evidence and reception summaries start at
collection and are scoped to the requested dates. The current roster can
retain older hints. Only fixed category labels and aggregate counts are
added to the private SQLite database. These follow the daily retention and
Clear history rules. No new network service or hardware is required.

### Room patterns and alert context

The radar refreshes the room panel with the report previews every 30 seconds.
Select a recurring tag to inspect its last seven calendar days. Four starts
(first observation or return) with three similar gaps suggest a cycle.
The median interval must be 5 minutes to 24 hours, with each gap within
5 percent or two minutes, whichever is smaller. Resuming a paused scan
does not count as a new arrival. A prediction covers one interval only.
Daily and weekly summaries use only observations within the reported dates.

Hourly bars show mean tags per scan. The host weights each tag's smoothed
minute RSSI by hits, separating strong (at least -55 dBm) and weak (below
-72 dBm) observations. A separate -65 dBm threshold matches alert strength.
The last-hour view counts scans with omitted reports and gaps over 35
seconds between scans. Room patterns shows the number of completed
minutes usable for comparison. Minutes with any omitted reports, fewer
than three scans or unknown drop counts stay in the descriptive history
and cannot establish a baseline or a sustained rise. Old minute totals
regain coverage only when all their original scan counts are available.
A partial scan also breaks an alert streak and resets the net-increase
comparison. An omission can reflect an anonymous report or local overflow.
It does not prove a change in the room.

After three prior dates
with at least ten such minutes each at the same local hour, it uses those
hours. Until then it needs ten usable minutes in the preceding half hour.
The last two completed minutes stay out of the sample. Two consecutive
minute averages above the rounded-up 90th percentile count as a rise.
Overlapping windows count once. Missing intervals break a rise.

The existing three-scan net increase and cooldown still apply. With a
baseline, an immediate alert also requires all three recent scan counts
to exceed the reference limit. Other qualifying tags must remain strong
for six scans before delivery. Daily confirmation counts still use three
scans. A rise alone never triggers a push. Reports prioritize a specific
type clue for the second example before falling back to frequent returns.
Higher type confidence requires compatible supporting sources and three
positive reception windows. A service alone remains a capability. Rotating
tags never inherit labels, calibration or evidence from another address.

Studio backfills available completed minutes from retained observations.
Minute totals contain no tag identifiers and follow the 16-date report
retention and clear policy. SQLite uses write-ahead logging. Keep its
sidecar files private and use SQLite backup for a consistent live copy.
A busy write is retried on the same USB session. Check the last scan time
for interruptions. A gap cannot establish a device's departure.
