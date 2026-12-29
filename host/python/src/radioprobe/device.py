"""RadioProbe serial client. One Device owns one serial session."""
import json
import time

import serial


# Fixed-size jobs must not succeed if the last sample disappears.
_SAMPLE_COUNTS = {
    "rf.energy": 32, "rf.watch": 32, "wifi.csi": 12, "wifi.activity": 22,
    "wpan.frames": 16, "ble.observe": 1, "gatt.read": 1, "sensor.start": 0, "sensor.stop": 0, "sensor.burst": 0,
}


class Device:
    def __init__(self, port, *, background=False):
        from .radiolease import ownership
        self._lease = ownership(port,background)
        self._lease.__enter__()
        try:
            self._open(port)
        except BaseException:
            self.close()
            raise

    def _open(self, port):
        self.stream = serial.Serial(port, 115200, timeout=0.25, write_timeout=2)
        # Allow native USB CDC to settle after opening before the first write.
        time.sleep(0.25)
        self.stream.reset_input_buffer()
        self.next_id = 1
        self._partial = bytearray()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        try:
            if hasattr(self,"stream"):
                self.stream.close()
        finally:
            lease = getattr(self,"_lease",None)
            if lease is not None:
                self._lease = None
                lease.__exit__(None,None,None)

    def send(self, op, **params):
        request_id = self.next_id
        self.next_id += 1
        frame = dict(params, op=op, id=request_id)
        payload = json.dumps(frame, allow_nan=False).encode()
        if len(payload) > 255:
            raise ValueError("Request exceeds 255 bytes")
        sent = self.stream.write(payload + b"\n")
        if isinstance(sent, int) and sent != len(payload)+1:
            raise OSError("Short serial write")
        return request_id

    def receive(self, timeout=12):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self._partial.extend(self.stream.read_until(b"\n", size=1024))
            if len(self._partial) > 2048:
                raise ValueError("oversized serial frame")
            if self._partial.endswith(b"\n"):
                line = bytes(self._partial)
                self._partial.clear()
                try:
                    frame = json.loads(line)
                except (ValueError, UnicodeError):
                    continue  # Boot ROM diagnostic line.
                if isinstance(frame, dict) and "type" in frame and "id" in frame:
                    return frame
        raise TimeoutError("RadioProbe response timeout")

    def run(self, op, *, freeze_event=None, on_poll=None, stop_event=None, **params):
        """Yield one bounded operation's frames. Use send/receive for multiplexing."""
        expected = _SAMPLE_COUNTS.get(op)
        budget = 15
        if op == "wifi.sense":
            expected, budget = 360, 100
        if op in ("wifi.check", "wifi.path"):
            expected = params.get("samples")
            limit = 86400 if op == "wifi.path" and params.get("arp_1hz") is True else 240
            if type(expected) is not int or not 1 <= expected <= limit:
                raise ValueError(f"{op} needs 1 to {limit} samples")
            budget = 20 + 4 * expected
        request_id = self.send(op, **params)
        control = op in ("system.info", "job.cancel", "sdr.freeze")
        accepted = False
        count = 0
        try:
            yield from self._frames(op, request_id, control, accepted, count, budget, expected,
                                    freeze_event, on_poll, stop_event)
        except (GeneratorExit, KeyboardInterrupt, TimeoutError, ValueError):
            if op in ("wifi.check", "wifi.path", "wifi.list", "wifi.sense"):
                self.send("job.cancel", job_id=request_id)
            raise

    def _frames(self, op, request_id, control, accepted, count, budget, expected,
                freeze_event, on_poll, stop_event):
        deadline = time.monotonic() + budget
        idle = min(deadline, time.monotonic()+20) if op in ("wifi.check", "wifi.path", "wifi.sense") else deadline
        cancelling = False
        while True:
            polling = op=="sdr.ring" and accepted and count==0 and freeze_event is not None
            if polling and freeze_event.is_set():
                self.send("sdr.freeze",job_id=request_id)
                freeze_event = None
                polling = False
            if accepted and stop_event is not None and stop_event.is_set() and not cancelling:
                self.send("job.cancel", job_id=request_id)
                cancelling = True
                deadline = min(deadline, time.monotonic()+6)
            if accepted and on_poll is not None and not cancelling:
                on_poll()
            polling = polling or on_poll is not None or stop_event is not None
            wait = min(idle, deadline)-time.monotonic()
            try:
                frame = self.receive(min(wait,.25) if polling else wait)
            except TimeoutError:
                if polling and time.monotonic()<min(idle, deadline):
                    continue
                raise
            if type(frame["id"]) is not int or frame["id"] != request_id:
                continue
            if frame["type"] == "error" or frame.get("status") == "error":
                raise RuntimeError(frame)
            if frame["type"] == "done" and frame.get("status") != "complete":
                raise RuntimeError(frame)
            kind = frame["type"]
            if control:
                if kind != "result":
                    raise RuntimeError("Unexpected control reply")
                if op == "system.info" and (type(frame.get("protocol")) is not int or frame["protocol"] != 1):
                    raise RuntimeError("Unsupported RadioProbe protocol")
            elif kind == "accepted" and not accepted:
                accepted = True
            elif kind == "sample" and accepted:
                if type(frame.get("seq")) is not int or frame["seq"] != count:
                    raise RuntimeError("Invalid sample sequence")
                if op == "wifi.list":
                    from .connectivity import network
                    frame = network(frame)
                if op == "wifi.path":
                    from .connectivity import gateway_fields
                    gateway_fields(frame)
                if op in ("wifi.check", "wifi.path", "wifi.sense"):
                    idle = time.monotonic()+8
                if op == "wifi.path" and expected > 240 and count % 10 == 0:
                    self.send("system.info", job_id=request_id)
                count += 1
                if expected is not None and count > expected:
                    raise RuntimeError("Excess samples")
            elif kind == "done" and accepted:
                if expected is not None and count != expected:
                    raise RuntimeError("Incomplete sample count")
            else:
                raise RuntimeError("Invalid radio reply order")
            yield frame
            if frame["type"] in ("result", "done"):
                return

    def timed_sensor(self, stop):
        """Board timer owns the maximum exposure even if USB goes away."""
        request = self.send("sensor.burst")
        cancel = None
        accepted = False
        deadline = time.monotonic()+15
        while time.monotonic()<deadline:
            if stop.is_set() and cancel is None:
                cancel = self.send("job.cancel",job_id=request)
            try:
                frame = self.receive(.25)
            except TimeoutError:
                continue
            if frame["id"]==request:
                if frame["type"]=="accepted" and not accepted:
                    accepted = True
                elif accepted and frame["type"]=="done" and frame.get("status") in ("complete","cancelled"):
                    return frame["status"]
                else:
                    raise RuntimeError("Sensor job did not confirm shutdown. Check sensor.stop")
        raise TimeoutError("No terminal response from sensor")
