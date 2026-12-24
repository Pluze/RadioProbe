# Optional active Wi-Fi measurements

<!-- page-id: wifi-check | type: change | audience: developer | summary: Keep association explicit and preserve passive surveys. -->

`wifi.scan` remains passive and never joins a network. The separate
[Wi-Fi check](../reference/serial-protocol.md#independent-wi-fi-check)
requires an explicit target and discloses the station address to that
network. Automatic surveys must not schedule it. No new dependency or
persistent Wi-Fi profile is required.

USB protocol 1 clients discover `wifi.check` through `system.info`.
Older firmware lacks this capability. Older clients have a 15-second
deadline, so update the host before requesting longer measurements.
Both native clients now derive the deadline and required sample count
from this request alone. A failed TCP connection occupies its original
sample slot so consumers can distinguish reachability loss from a
truncated recording.

Named discovery has its own capability, `wifi.list`. The passive
recording path remains anonymous. Host-only `wifi.compare` works with
the original check capability. It uses board round starts because USB
arrival is delayed by failed connection attempts. Python stops waiting
after 20 seconds without the first sample or eight seconds between
samples, within the existing overall deadline.

A first-hop measurement uses the separate `wifi.path` capability. A host
must explicitly opt in. Legacy comparisons remain TCP-only. The probe
can narrow an open network by channel without recording an access point
address. ICMP outcomes never change the TCP classification. Shared
failure counts remain available even if missing coverage or a persistently
unreachable probe prevents establishing a recovered run.
