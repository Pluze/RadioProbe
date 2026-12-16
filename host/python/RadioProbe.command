#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
url=http://127.0.0.1:8765
if curl --silent --fail "$url/" | grep -q '<title>RadioProbe Studio</title>'; then
    open "$url/"
    exit 0
fi
port=$(.venv/bin/python - <<'PY'
from serial.tools.list_ports import comports
ports = [p.device for p in comports() if (p.vid,p.pid)==(0x303a,0x1001) and 'usbmodem' in p.device]
if len(ports)!=1:
    raise SystemExit('Connect exactly one native USB RadioProbe or use the CLI with --port.')
print(ports[0])
PY
)
(for attempt in {1..25}; do
    if curl --silent --fail "$url/" | grep -q '<title>RadioProbe Studio</title>'; then
        open "$url/"
        break
    fi
    sleep 1
done) &
exec .venv/bin/python -m radioprobe.studio --port "$port"
