# RadioProbe

**0.1** · [MIT](LICENSE) · USB protocol 1 · Seeed Studio XIAO ESP32C6

Measure 2.4 GHz radio activity over USB. Run a survey from Python, explore
live readings in MATLAB, or record and replay experiments in a local browser.
The two native clients work independently.

| Question | Tool |
| --- | --- |
| Which networks are nearby and can both paths connect? | [Wi-Fi names and host comparison](docs/use/setup.md#independent-wi-fi-check) |
| Did a fixed Wi-Fi link change? | [Experimental motion and breathing candidates](docs/use/setup.md#fixed-link-sensing) |
| Which channels are busy? | Wi-Fi activity counts, IEEE 802.15.4 energy and frame counts |
| How does reception change as I move? | BLE advertisements, extended scans, RSSI trends and a proximity view |
| What changed during a recording? | Studio waterfall, channel comparisons, CSI and playback |
| Can I test a link? | Offline modem loopback or an explicit ten-second BLE temperature demo |
| Is the board healthy? | Boot identity, heap, temperature and timing reports |
| Can I capture raw IQ? | [Radio Playground](docs/use/sdr.md) with on-board C6 IQ, spectrum, waterfall and SigMF replay |

Use only authorized devices and environments. BLE observations can contain
identifiers. Read-only GATT still connects to a peer. Keep recordings private.
An absent advertisement cannot establish that a device is absent.

## Start with a configured board

For board preparation and MATLAB instructions see [setup](docs/use/setup.md).
This source distribution does not certify a particular flashed image.
With Python 3.10 or newer, replace PORT with the listed serial port.

    python3 -m venv .venv
    .venv/bin/python -m pip install -e host/python
    .venv/bin/python -m serial.tools.list_ports -v
    .venv/bin/radioprobe --port PORT system.info
    .venv/bin/python -m radioprobe.studio --port PORT

Open [Studio](http://127.0.0.1:8765) on the same computer. Use one serial
client at a time. The [control panel guide](docs/use/control-panel.md)
covers recording, replay and MATLAB controls.

## Project layout

    hardware/xiao-esp32c6/RadioProbe/   Arduino sketch for the connected board
    host/python/                       Installable Python driver and CLI
      src/radioprobe/                  Package implementation
      examples/survey.py               Python host demo
    host/matlab/                       MATLAB path root
      +radioprobe/                     MATLAB package
      examples/survey.m                 MATLAB host demo
    docs/reference/serial-protocol.md            Shared wire contract for all languages
    tests/specs/                       Contracts grouped by product owner
    agents/examples/                   Ready-to-run agent scenarios
    .agents/skills/radioprobe/          Discoverable operating skill
    artifacts/                         Local builds and measurements
    local/backups/                     Private verified board recovery images

To build the firmware or connect either host, follow [setup and first survey](docs/use/setup.md).

See [protocol](docs/reference/serial-protocol.md) and [agent skill](.agents/skills/radioprobe/SKILL.md).

[MATLAB control panel](docs/use/control-panel.md) ·
[Engineering and validation](docs/develop/engineering.md) ·
[Design decision](docs/changes/initial-host-contract.md)

[Governance coverage](docs/develop/governance.md)

## Development

See [Contributing](CONTRIBUTING.md) for checks and distribution steps.
Third-party dependencies retain their own licenses. See the
[implementation references](docs/develop/engineering.md#studio-implementation-references).

### Continuous monitoring

Open **Presence radar** in Studio to watch passive BLE signal levels,
review appearances and losses, label familiar signals and compare Wi-Fi
channel counts. The [monitor guide](docs/use/control-panel.md#presence-radar)
explains local SQLite retention, calibration and the limits of a single receiver.
