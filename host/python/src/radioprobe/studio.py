"""Loopback-only RadioProbe dashboard."""
import argparse
from threading import Lock, Thread
from .sdr_lab import Lab, LabServer
import json
import mimetypes
import sqlite3
from pathlib import Path
import time
from urllib.parse import urlsplit, parse_qs

from .recording import Studio, MODES, RUN, stamp
from .tools import OPERATIONS, measure
from .signals import periodicity
from .connectivity import experiment
from .bulletins import Bulletins

ASSETS = Path(__file__).parent


class Handler(Lab):
    def log_message(self, *args):
        pass

    def reply(self, data, code=200, mime="application/json"):
        body = data if isinstance(data, bytes) else json.dumps(data, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; frame-ancestors 'none'; object-src 'none'")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_api(self):
        host = "127.0.0.1:"+str(self.server.server_port)
        if self.headers.get("Host") != host or self.headers.get("Origin","http://"+host) != "http://"+host:
            return self.reply({"error":"Local only"},403)
        studio = self.server.studio
        monitor = studio.monitor
        url = urlsplit(self.path)
        if self.command=="POST" and url.path in ("/iq10","/iq10-file","/lte","/lte-file","/lte-demo","/stream","/burst","/burst-stop","/freeze","/capture","/release","/replay","/board"):
            return Lab.do_POST(self)
        if self.command == "GET":
            if url.path in ("/network","/network.css","/network.js"):
                page = ASSETS / ("network.html" if url.path=="/network" else url.path[1:])
                return self.reply(page.read_bytes(),mime=mimetypes.guess_type(page.name)[0])
            if url.path=="/network/data":
                from contextlib import closing
                from . import netstore, netwatch
                root=netwatch.home()
                if not (root/"network.db").is_file():
                    return self.reply(dict(installed=False))
                with closing(netstore.database(root)) as db:
                    report=netstore.snapshot(db,int(parse_qs(url.query).get("hours",["24"])[0]))
                return self.reply(dict(installed=True,settings=netwatch.settings(root),**report))
            if url.path in ("/mode","/sdr.js","/sdr.css"):
                return Lab.do_GET(self)
            if url.path=="/play" or (url.path=="/" and self.server.is_lab):
                return self.reply((ASSETS/"sdr.html").read_bytes(),mime="text/html")
            if url.path=="/studio":
                return self.reply((ASSETS/"studio.html").read_bytes(),mime="text/html")
            if url.path == "/tools/catalog":
                return self.reply(OPERATIONS)
            if url.path in ("/tools", "/tools.js", "/tools.css"):
                page = ASSETS / ("tools.html" if url.path == "/tools" else url.path[1:])
                return self.reply(page.read_bytes(), mime=mimetypes.guess_type(page.name)[0])
            if url.path in ("/wifi", "/wifi.js"):
                page = ASSETS / ("wifi.html" if url.path == "/wifi" else "wifi.js")
                return self.reply(page.read_bytes(), mime=mimetypes.guess_type(page.name)[0])
            if url.path == "/reports":
                return self.reply(self.server.bulletins.snapshot())
            if url.path == "/presence":
                q = parse_qs(url.query)
                return self.reply(monitor.snapshot(key=q.get("id", [""])[0],
                                                   page=int(q.get("page", ["0"])[0]),
                                                   query=q.get("q", [""])[0]))
            if url.path in ("/radar", "/radar.css", "/radar.js"):
                file = ASSETS/("radar.html" if url.path == "/radar" else url.path[1:])
                return self.reply(file.read_bytes(), mime=mimetypes.guess_type(file.name)[0])
            if url.path == "/favicon.ico":
                return self.reply(b"",204)
            if url.path in ("/","/studio.js","/studio.css"):
                file = ASSETS/(url.path[1:] or "studio.html")
                return self.reply(file.read_bytes(), mime=mimetypes.guess_type(file.name)[0])
            if url.path == "/state":
                query = parse_qs(url.query)
                name = query.get("run",[""])[0]
                with studio.lock:
                    status, phase, current = studio.status, studio.phase, studio.current
                rows, offset, more = studio.read(name, int(query.get("offset",[0])[0]))
                return self.reply(dict(status=status, radio=studio.radio, monitoring=monitor.active, phase=phase, current=current, files=studio.files(),
                                       rows=rows, offset=offset, more=more))
        elif self.headers.get("Content-Type") == "application/json" and self.headers.get("Origin"):
            size = int(self.headers.get("Content-Length",0))
            if not 0 < size <= 196608:
                raise ValueError("Invalid length")
            self.connection.settimeout(5)
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object")
            if url.path=="/network/options":
                from . import netwatch
                root=netwatch.home()
                if not (root/"config.json").is_file():
                    raise ValueError("Network monitor not configured")
                netwatch.set_options(root,data)
                return self.reply(dict(ok=True))
            if url.path == "/tools":
                return self.reply(measure(studio, data))
            if url.path == "/wifi":
                return self.reply(experiment(studio, data.get("action"), data))
            if url.path == "/reports":
                self.server.bulletins.configure(data["kind"],data["enabled"])
                return self.reply(dict(ok=True))
            if url.path == "/presence":
                if data.get("action") == "edit":
                    monitor.history.edit(data["id"], data["label"], data.get("reference"))
                else:
                    monitor.control(data["action"], data.get("token", ""))
                return self.reply(dict(ok=True))
            if url.path == "/start":
                return self.reply(dict(run=studio.start(**data)))
            if url.path == "/stop":
                return self.reply(dict(stopping=studio.request_stop(data.get("run"))))
            if url.path == "/period":
                points = data["points"]
                if len(points)>4096 or any(len(p)!=2 for p in points):
                    raise ValueError("Invalid series")
                return self.reply(periodicity(points))
        self.reply({"error":"Not found"},404)

    def dispatch(self):
        try:
            self.handle_api()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (sqlite3.Error, ValueError, TypeError, OSError, KeyError, IndexError, OverflowError) as exc:
            self.reply({"error":str(exc)[:180]},400)

    do_GET = do_POST = dispatch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",required=True)
    parser.add_argument("--listen",type=int,default=8765)
    parser.add_argument("--lab-listen",type=int,help="Optional second port opening directly on the playground")
    args = parser.parse_args()
    with LabServer(("127.0.0.1",args.listen),Handler) as http:
        http.guard, http.receiver, http.is_lab = Lock(), None, False
        http.studio = Studio(args.port,"artifacts/studio")
        http.bulletins = Bulletins(http.studio.monitor.history)
        alias = None
        if args.lab_listen:
            alias = LabServer(("127.0.0.1",args.lab_listen),Handler)
            alias.studio,alias.bulletins = http.studio,http.bulletins
            alias.guard,alias.receiver,alias.is_lab = http.guard,None,True
            Thread(target=alias.serve_forever,daemon=True).start()
        http.bulletins.worker.start()
        print(f"http://127.0.0.1:{http.server_port}",flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            http.studio.cancel_radio.set()
            if alias:
                alias.shutdown()
                alias.server_close()
            http.bulletins.stop.set()
            http.studio.monitor.stop.set()
            http.bulletins.worker.join(timeout=10)
            if http.studio.monitor.worker:
                http.studio.monitor.worker.join()
            http.studio.stop.set()
            while http.studio.status == "running" or http.studio.radio:
                time.sleep(.1)


if __name__ == "__main__":
    main()
