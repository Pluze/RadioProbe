---
name: radioprobe
description: Operate a RadioProbe XIAO over USB for Wi-Fi surveys, BLE observations and temperature-peripheral experiments, or develop its Arduino firmware and clients.
---

Run from the repository root. Find candidate ports with
`.venv/bin/python -m serial.tools.list_ports -v`, then identify the device
with `.venv/bin/radioprobe --port PORT system.info`. Check the protocol and
capabilities before composing operations. A second process must release the
port before changing clients.

For the worked example see [wireless survey](../../../agents/examples/wireless-survey.md). Run `.venv/bin/radioprobe --port PORT system.info wifi.scan ble.observe`.
Read frames by request id. Summarize observed channel counts, RSSI range and
the two-second BLE device count. An empty survey is valid. For a sensor demo
use sensor.start, then sensor.stop when the experiment ends.

For firmware changes read docs/use/setup.md and docs/reference/serial-protocol.md. Build for the pinned
board/core and partition scheme. Exercise affected operations through each host
client. Keep captures in artifacts/ and verified Flash backups in local/backups/. Flash only the intended board
with authorization; retain its original backup when iterating.

For maintenance, trace the affected scope in [governance coverage](../../../docs/develop/governance.md). Expected agent behavior is recorded in evals.json. Judge results from observed runs when reporting behavioral qualification.

Run `.venv/bin/python tests/verify.py` for local acceptance. Add `--port PORT` for the connected workflow. Report any stage that was skipped and distinguish the built image from installed firmware.

For Studio, inspect the selected recording's own end status. The server
can be idle or running another job. A partial stream is not a complete
measurement. Test failed startup, retry and replay with synthetic inputs.
For a public contract change, reconcile both native readers with the
shared transcript, including a rejected sequence followed by a valid
empty scan and a new handshake. A local pass describes the tested tree,
not the index, another host or a release. Consult the project entry for
unresolved design decisions.
