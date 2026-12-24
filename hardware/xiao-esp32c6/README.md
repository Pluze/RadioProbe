# XIAO ESP32-C6 firmware

Open [RadioProbe.ino](RadioProbe/RadioProbe.ino) in Arduino IDE or follow
[the pinned build](../../docs/use/setup.md). The sketch owns USB control,
command validation and job dispatch. Arduino compiles the src tree recursively
into one application. The control loop remains available while one FreeRTOS
radio worker owns the active experiment.

| Directory | Responsibility | Start here |
| --- | --- | --- |
| [core](RadioProbe/src/core/) | Request framing, job queue and radio lifecycle | RadioJobs.cpp |
| [network](RadioProbe/src/network/) | Association, gateway ARP, DHCP observations, ICMP and TCP | LinkCheck.cpp, FastPath.cpp |
| [ble](RadioProbe/src/ble/) | Advertising reports, extended scans and GATT | RawScan.cpp, Gatt.cpp |
| [sensing](RadioProbe/src/sensing/) | CSI acquisition and fixed-link measurements | FixedCsi.cpp |
| [sdr](RadioProbe/src/sdr/) | Integrated IQ capture, ring buffer and streaming | IQ.cpp, Stream.cpp |
| [spectrum](RadioProbe/src/spectrum/) | Radio energy, Wi-Fi activity and 802.15.4 observations | Energy.cpp, Activity.cpp, Wpan.cpp |

Keep the sketch root for the entry point. Put each implementation and its
private headers together. Shared job declarations live in core/RadioJobs.h.
For a new command trace the [wire contract](../../docs/reference/serial-protocol.md)
through the dispatch loop, worker, Python Device and consuming application.
Run the portable checks and a clean build after moving files.

## Separate image utility

From the repository root run
`python3 hardware/xiao-esp32c6/tools/prepare_sdr.py` to check cached third-party
ESP-SDR images under `artifacts/sdr/esp32c6`. Only `--fetch` downloads missing
files. This optional utility checks sizes and SHA-256 and never flashes a board.
RadioProbe's integrated SDR uses src/sdr and needs none of these images.
