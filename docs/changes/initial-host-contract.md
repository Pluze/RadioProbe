# Python and Web Studio over USB

<!-- page-id: initial-host-contract | type: change | audience: developer | summary: Understand the host architecture. -->

A shared product version identifies the source distribution. Check the wire protocol and advertised capabilities at runtime. Python implements [protocol 1](../reference/serial-protocol.md) directly. Firmware schedules radio jobs and reports current and minimum free heap. The CLI and local Web Studio share the Python driver.

The native USB driver owns the port from startup. Follow the [board build settings](../use/setup.md) to avoid a second USB owner. The receiver rejects empty, oversized and NUL-containing requests and resumes at the next line boundary.
