# USB wireless survey

Example user request: “Measure the nearby Wi-Fi signal range and count BLE
devices visible during a two-second scan.”

From the repository root, list ports with
`.venv/bin/python -m serial.tools.list_ports -v`. Select the probe port and run:

    .venv/bin/radioprobe --port PORT system.info wifi.scan ble.observe

Inspect the system.info reply for supported operations, group subsequent frames
by id, and verify the final status of each job. Report Wi-Fi result count,
observed channels and RSSI range in dBm, and the BLE observation count. Report
empty results explicitly; BLE counts apply only to the measured window.

When a capability is missing, the CLI exits with an error before issuing that operation. A completed earlier job remains valid. Report incomplete coverage explicitly. If the device cannot be opened, report the connection failure and keep previous observations out of the result.

For a passive channel survey, run:

    .venv/bin/radioprobe --port PORT system.info rf.watch wifi.activity

For a complete watch, report the selected channel center, the maximum of
the 32 peak_dbm values and the ratio of total hits to total samples.
For a complete activity job, sum mgmt, ctrl and data per channel across
the two passes. These observations use separate time windows. Do not
attribute energy peaks to a particular device or Wi-Fi frame.

wpan.frames counts received IEEE 802.15.4 frame classes.
Report empty windows as no frames observed. For ble.trend, retain gaps
and report the observation time and dropped count. Use the client-side
rf.compare or rf.log workflows for energy changes. Report the baseline,
number of completed windows, thresholds and changed channels. Never
interpret a threshold crossing as evidence of a particular device.
