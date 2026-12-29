"""Run the sampler, low-duty probe or alert worker independently of Studio."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import signal
import tempfile
from threading import Event
import time

from .netstore import database, mark, put, rows
from .radiolease import acquire, home, requested


def save(path, obj):
    fd,name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,"w") as f:
            json.dump(obj,f,allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)


def settings(root):
    file = root/"settings.json"
    return json.loads(file.read_text()) if file.exists() else {}


def set_options(root, obj):
    if set(obj)!={"probe","alerts","interval"} or any(type(obj[k]) is not bool for k in ("probe","alerts")):
        raise ValueError("Expected probe, alerts and interval")
    if type(obj["interval"]) is not int or obj["interval"] not in (30,60,120):
        raise ValueError("Invalid interval")
    save(root/"settings.json",obj)


def sample_once(db,cfg):
    from .netcheck import sample
    stamp,row,router = sample(cfg)
    with db:
        put(db,"host",stamp,row)
        if router:
            put(db,"router",stamp,router)
            put(db,"physical",stamp,dict(physical_link=router["physical_link"]))
        mark(db,"host",state="running",public=bool(row["curl_exit"]),
             router=bool(router.get("uptime_s")),link=router.get("physical_link","unknown"),
             dns=router.get("router_dns_ms"),latency=row.get("gw_avg_ms"))


def policy(rows,router,state,now,load_report):
    # On initial installation establish a watermark without replaying history.
    last = state.get("last_seen",now.timestamp())
    for t,r in rows:
        if t<=last or not r.get("curl_exit"):
            continue
        failed = r["curl_exit"]!="0" and float(r.get("wan_loss_pct") or 0)==100
        if failed and not state.get("incident"):
            state["incident"]={"start":t}
            state.setdefault("pending",[]).append(dict(kind="urgent",title="Network interruption",
                body="Public echo and HTTP both failed.",level="timeSensitive",retry=0))
        elif state.get("incident") and r["curl_exit"]=="0" and r.get("wan_loss_pct") in ("0","0.0"):
            state.pop("incident")
            state.setdefault("pending",[]).append(dict(kind="recovery",title="Network recovered",
                body="Public HTTP and echo succeeded.",level="active",retry=0))
    state["last_seen"]=max(last,rows[-1][0] if rows else last)


def alerts(db,root,cfg,tick,deliver,now):
    path=root/"alerts.json"
    state=json.loads(path.read_text()) if path.exists() else {}
    end=now.timestamp()
    def window(hours):
        start=end-hours*3600-300
        return list(rows(db,"host",start,end)),dict(rows(db,"router",start,end))
    tick(*window(1),state,now,window)
    save(path,state)
    enabled=settings(root).get("alerts",True)
    for item in list(state.get("pending",[])):
        if not enabled or item["retry"]>end:
            continue
        try:
            deliver(Path(cfg["key"]),item["title"],item["body"],
                    group=cfg.get("group","RadioProbe"),level=item["level"])
        except Exception:
            item["retry"]=end+60
            state["last_failure"]=end
            save(path,state)
            with db:
                put(db,"delivery",end,dict(kind=item["kind"],accepted=False))
            break
        state["pending"].remove(item)
        state.update(last_success=end,last_sent_kind=item["kind"])
        state.pop("last_failure",None)
        save(path,state)
        with db:
            put(db,"delivery",end,dict(kind=item["kind"],accepted=True))
    with db:
        mark(db,"alerts",state="running" if enabled else "muted",
             pending=len(state.get("pending",[])),incident=bool(state.get("incident")),
             last_success=state.get("last_success"),failure=state.get("last_failure"))


def probe(db,cfg,stop):
    from serial.tools.list_ports import comports
    from .device import Device
    from .pathwatch import watch
    class Yield:
        def is_set(self):
            return stop.is_set() or requested() or not settings(home()).get("probe",True)
    check=Yield()
    if check.is_set():
        with db:
            mark(db,"probe",state="paused" if not settings(home()).get("probe",True) else "yielded")
        return
    if not any(p.device==cfg["port"] and p.serial_number==cfg["serial"]
               and p.vid==0x303a and p.pid==0x1001 for p in comports()):
        raise RuntimeError("Configured probe not present")
    with Device(cfg["port"],background=True) as board:
        with db:
            mark(db,"probe",state="connecting")
        try:
            for r in watch(board,cfg["ssid_hex"],samples=86400,tcp_every=5,stop_event=check):
                if r["type"]=="sample":
                    with db:
                        put(db,"probe",r["epoch"],r)
                        mark(db,"probe",state="running",seq=r["seq"],arp=r.get("arp_ms"),
                             signal=r.get("rssi_dbm"),channel=r.get("channel"))
        except RuntimeError as e:
            if not (e.args and isinstance(e.args[0],dict) and e.args[0].get("status")=="cancelled"):
                raise
        with db:
            mark(db,"probe",state="yielded")


def main():
    from .bulletins import send
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worker",choices=("host","alerts","probe"))
    parser.add_argument("--policy",type=Path,help="Trusted local Python alert policy")
    args=parser.parse_args()
    os.umask(0o077)
    root=home()
    cfg=json.loads((root/"config.json").read_text())
    job=args.worker
    tick=policy
    if job=="alerts" and args.policy:
        import runpy
        if args.policy.is_symlink() or args.policy.stat().st_uid!=os.getuid() or args.policy.stat().st_mode&0o077:
            raise ValueError("Expected private local policy")
        tick=runpy.run_path(str(args.policy))["tick"]
    stop=Event()
    for sig in (signal.SIGTERM,signal.SIGINT):
        signal.signal(sig,lambda *_:stop.set())
    db=database(root)
    with (root/(job+".lock")).open("a") as lock:
        if not acquire(lock):
            return
        while not stop.is_set():
            start=time.monotonic()
            delay=30
            try:
                if job=="probe":
                    delay=1
                    probe(db,cfg,stop)
                elif job=="host":
                    delay=settings(root).get("interval",30)
                    sample_once(db,cfg)
                elif (root/"armed").exists():
                    alerts(db,root,cfg,tick,send,datetime.now().astimezone())
                else:
                    delay=1
                    with db:
                        mark(db,job,state="standby")
            except Exception as exc:
                delay=10
                with db:
                    mark(db,job,state="error",reason=type(exc).__name__)
            stop.wait(max(.5,delay-(time.monotonic()-start)))
    db.close()


if __name__=="__main__":
    main()
