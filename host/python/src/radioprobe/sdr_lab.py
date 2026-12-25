"""Local, opt-in SDR Lab. Never starts Studio, Bark or a firmware update."""
import argparse
from base64 import b64encode
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tarfile
from threading import Lock
import time

import numpy as np

from .playground import simulate, transact
from .sdr import Burst, Receiver, replay, settings, utc


def demo(mhz, rate, count, bits):
    settings(mhz, rate, count, bits)
    t = np.arange(count)/rate
    rng = np.random.default_rng()
    signal = .005*(rng.normal(size=count)+1j*rng.normal(size=count))
    for freq, amp in [(2437, .24), (2444+2*np.sin(time.monotonic()), .06), (2462, .12)]:
        if abs(freq-mhz) < rate/2:
            signal += amp*np.exp(2j*np.pi*(freq-mhz)*t)
    scale = 1 << (bits-1)
    return Burst(mhz, rate, bits, (np.round(signal*scale)/scale).astype("<c8"), "Synthetic", utc())


class LabServer(ThreadingHTTPServer):
    # Browser closure or a failed download must not retain a USB session.
    def service_actions(self):
        if self.receiver and self.guard.acquire(False):
            try:
                if self.receiver.stream.is_open and time.monotonic()-self.receiver.last>4:
                    self.receiver.close()
            except OSError:
                pass
            finally:
                self.guard.release()


class Lab(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, payload, code=200, mime="application/json"):
        if not isinstance(payload, bytes):
            payload = json.dumps(payload, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type",mime)
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(payload)))
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; frame-ancestors 'none'; object-src 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def allowed(self):
        host = "127.0.0.1:"+str(self.server.server_port)
        return self.headers.get("Host")==host and (self.command=="GET" or
            self.headers.get("Origin")=="http://"+host)

    def do_GET(self):
        if not self.allowed():
            return self.reply({},403)
        if self.path=="/mode":
            integrated = hasattr(self.server,"studio")
            return self.reply({"hardware":integrated or self.server.receiver is not None,"integrated":integrated})
        mime = {"/":"text/html; charset=utf-8","/sdr.js":"text/javascript","/sdr.css":"text/css"}
        if self.path not in mime:
            return self.reply({},404)
        path = Path(__file__).with_name(self.path[1:] or "sdr.html")
        self.reply(path.read_bytes(),mime=mime[self.path])

    def do_POST(self):
        if not self.allowed():
            return self.reply({},403)
        studio = getattr(self.server,"studio",None)
        if self.path in ("/burst-stop","/freeze") and studio:
            with studio.lock:
                if studio.radio==("sensor.burst" if self.path=="/burst-stop" else "sdr.ring"):
                    studio.cancel_radio.set()
                    return self.reply({"requested":True})
                return self.reply({"requested":False})
        if not self.server.guard.acquire(False):
            return self.reply({"error":"Receiver busy"},409)
        try:
            receiver = self.server.receiver
            size = int(self.headers.get("Content-Length",0))
            if not 0<size<=(401000 if self.path=="/iq10-file" else 270336 if self.path in ("/lte","/replay") else 160000):
                raise ValueError("Invalid request length")
            self.connection.settimeout(3)
            raw = self.rfile.read(size)
            if len(raw) != size:
                raise ValueError("Incomplete request")
            if self.path in ("/iq10", "/iq10-file"):
                from .iq10 import analyze
                offset = float(self.headers.get("X-Offset-Hz","0"))
                if not np.isfinite(offset) or abs(offset)>7450000:
                    raise ValueError("Offset outside capture")
                center = None
                if self.path=="/iq10":
                    if not studio or raw!=b"one-shot":
                        raise ValueError("Explicit Studio capture required")
                    raw,center = transact(studio,"sdr.trial",())
                result = analyze(raw,offset)
                if center is not None:
                    result.update(mhz=center,archive=b64encode(raw).decode())
                return self.reply(result)
            if self.path in ("/lte","/lte-file","/lte-demo"):
                from .lte import inspect, example
                if self.path == "/lte-demo":
                    return self.reply(inspect(example()))
                if self.path == "/lte-file":
                    if len(raw)%8:
                        raise ValueError("Expected complex float32 little-endian pairs")
                    return self.reply(inspect(np.frombuffer(raw,dtype="<c8")))
                try:
                    burst = replay(raw)
                except (ValueError, TypeError, KeyError, OverflowError, OSError, tarfile.TarError, RecursionError, IndexError):
                    return self.reply({"error":"Expected a RadioProbe burst.sigmf recording"},400)
                offset = float(self.headers.get("X-Offset-Hz","0"))
                return self.reply(inspect(burst.iq,burst.rate*1000000,offset))
            stats = {}
            if self.path=="/stream" and studio and size<=256:
                cfg = json.loads(raw)
                return self.reply(transact(studio,"sdr.stream",(cfg["mhz"],cfg["duration_ms"])))
            if self.path=="/board" and studio:
                return self.reply(transact(studio,"system.info",()))
            if self.path=="/burst" and studio and raw==b'{"demo":"RadioProbe"}':
                return self.reply(transact(studio,"sensor.burst",()))
            if self.path=="/replay":
                try:
                    burst = replay(raw)
                except (ValueError, TypeError, KeyError, OverflowError, OSError, tarfile.TarError, RecursionError, IndexError):
                    return self.reply({"error":"Expected a RadioProbe burst.sigmf recording"},400)
            elif self.path=="/capture" and size<=256:
                config = json.loads(raw)
                args = [config[k] for k in ("mhz","rate","count","bits")]
                if config.get("wave"):
                    burst,stats = simulate(*args,*(config[k] for k in ("wave","snr","offset","text")))
                elif "duration_ms" in config:
                    if not studio:
                        raise ValueError("Rolling IQ requires unified firmware")
                    burst = transact(studio,"sdr.ring",args+[config["duration_ms"]])
                elif studio:
                    burst = transact(studio,"sdr.iq",args+([10] if config.get("decimate")==10 else []))
                else:
                    burst = receiver.capture(*args) if receiver else demo(*args)
            elif self.path=="/release":
                if receiver:
                    receiver.close()
                return self.reply({"released":True})
            else:
                return self.reply({},404)
            self.reply(dict(**burst.spectrum(), link=stats, archive=b64encode(burst.archive()).decode()))
        except (ValueError, KeyError, TypeError, OSError, RuntimeError, OverflowError, RecursionError) as exc:
            message = str(exc) if type(exc) in (TimeoutError, ValueError, RuntimeError) else "Check USB, settings and receiver firmware"
            self.reply({"error":message},400)
        finally:
            self.server.guard.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo",action="store_true")
    source.add_argument("--port",help="Idle native USB port running ESP-SDR, never the active radar")
    parser.add_argument("--listen",type=int,default=8766)
    args = parser.parse_args()
    with LabServer(("127.0.0.1",args.listen),Lab) as server:
        server.guard = Lock()
        server.receiver = Receiver(args.port) if args.port else None
        print(f"http://127.0.0.1:{server.server_port}",flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            with server.guard:
                if server.receiver:
                    server.receiver.close()


if __name__=="__main__":
    main()
