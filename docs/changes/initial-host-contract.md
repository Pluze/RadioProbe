# Independent native drivers over USB

<!-- page-id: initial-host-contract | type: change | audience: developer | summary: Understand the independent native host decision. -->

A shared product version identifies the source distribution. Check the wire protocol and advertised capabilities at runtime. Both Python and MATLAB speak [protocol 1](../reference/serial-protocol.md) directly. Firmware schedules radio jobs and reports current and minimum free heap. Each host controls presentation and reporting.

The native USB driver owns the port from startup. Follow the [board build settings](../use/setup.md) to avoid a second USB owner. The receiver rejects empty, oversized and NUL-containing requests and resumes at the next line boundary.
