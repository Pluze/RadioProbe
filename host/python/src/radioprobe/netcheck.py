"""macOS host checks and read-only, identity-pinned router telemetry."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
import http.client
import ipaddress
import os
import re
import subprocess
import time


def command(*args, timeout=4):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                           env=dict(os.environ, LC_ALL="C"))
        return r.stdout.strip(), r.returncode
    except (OSError, subprocess.TimeoutExpired):
        return "", 124


def ping(address):
    text,_ = command("/sbin/ping","-n","-q","-c","4","-i","1","-t","5","-W","1000",address,timeout=7)
    loss = re.search(r"([\d.]+)% packet loss",text)
    latency = re.search(r"= [\d.]+/([\d.]+)/([\d.]+)/",text)
    return [loss[1] if loss else "", *(latency.groups() if latency else ("",""))]


def route(config):
    name = config.get("service")
    status = command("/usr/sbin/scutil","--nc","status",name)[0].splitlines() if name else []
    status = status[0] if status else "Unknown"
    table = command("/sbin/route","-n","get","1.1.1.1")[0]
    return status, status=="Connected" and "interface: utun" in table


def router(cfg, gateway, public):
    if not gateway or gateway!=cfg.get("gateway"):
        return {}
    addr = ipaddress.IPv4Address(gateway)
    if not addr.is_private or addr.is_loopback or addr.is_link_local:
        return {}
    prefix = cfg["prefix"]
    if not re.fullmatch("[a-zA-Z0-9]{1,24}",prefix):
        return {}
    desc,_ = command("/usr/bin/curl","-qs","--noproxy","*","--max-time","2","--max-filesize","65536",
                     "http://"+gateway+":1900/"+prefix+"/rootDesc.xml")
    uid = re.search("<UDN>([^<]+)</UDN>",desc)
    if not uid or hashlib.sha256(uid[1].encode()).hexdigest()!=cfg.get("pin"):
        return {}
    if not all("/"+prefix+"/ctl/"+service in desc for service in ("IPConn","CmnIfCfg")):
        return {}

    def read(action,field,wan=False):
        service,endpoint = ("WANIPConnection","IPConn") if wan else ("WANCommonInterfaceConfig","CmnIfCfg")
        urn = "urn:schemas-upnp-org:service:"+service+":1"
        xml = ('<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
               's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
               f'<u:{action} xmlns:u="{urn}"/></s:Body></s:Envelope>')
        conn = http.client.HTTPConnection(gateway,1900,timeout=2)
        try:
            conn.request("POST",f"/{prefix}/ctl/{endpoint}",xml,
                         {"Content-Type":'text/xml; charset="utf-8"', "SOAPAction":f'"{urn}#{action}"'})
            body = conn.getresponse().read(65536).decode("ascii","ignore")
            return [m[1] if (m:=re.search(f"<New{k}>([A-Za-z0-9]+)</New{k}>",body)) else "" for k in field]
        except (OSError,http.client.HTTPException):
            return [""]*len(field)
        finally:
            conn.close()

    dns = ""
    if public:
        text,_ = command("/usr/bin/dig","@"+gateway,"probe-"+str(int(time.time()))+".example.com",
                         "+tries=1","+time=2","+noall","+comments","+stats")
        m = re.search(r"Query time: (\d+) msec",text)
        dns = m[1] if m and re.search("status: (NXDOMAIN|NOERROR)",text) else "fail"
    status,up = read("GetStatusInfo",["ConnectionStatus","Uptime"],True)
    result = dict(router_dns_ms=dns,status=status or "unknown",uptime_s=up)
    for kind in ("Bytes","Packets"):
        for direction in ("Sent","Received"):
            field = "Total"+kind+direction
            result[kind.lower()+"_"+direction.lower()] = read("Get"+field,[field])[0]
    result["physical_link"] = read("GetCommonLinkProperties",["PhysicalLinkStatus"])[0] or "unknown"
    return result


def sample(cfg):
    stamp = datetime.now().astimezone().replace(microsecond=0)
    local = stamp.strftime("%Y-%m-%dT%H:%M:%S%z")
    status,public = route(cfg)
    gw = command("/usr/sbin/ipconfig","getoption",cfg["interface"],"router")[0]
    try:
        gw = str(ipaddress.IPv4Address(gw))
    except ValueError:
        gw = ""
    row = dict(local_time=local,vpn=status)
    with ThreadPoolExecutor(3) as pool:
        lan = pool.submit(ping,gw) if gw else None
        telemetry = pool.submit(router,cfg,gw,public)
        metrics = ("http","dns_s","tcp_cumulative_s","tls_cumulative_s","first_byte_s","total_s")
        row.update(dict.fromkeys((*metrics,"host","curl_exit"),""))
        remote = [""]*3
        if public:
            wan = pool.submit(ping,"1.1.1.1")
            row["host"] = ("www.apple.com","www.google.com")[int(stamp.timestamp()/30)%2]
            raw,code = command("/usr/bin/curl","-q","-4","-sI","-o","/dev/null","--max-time","8",
                "-w","%{http_code},%{time_namelookup},%{time_connect},%{time_appconnect},%{time_starttransfer},%{time_total}",
                "https://"+row["host"]+"/",timeout=10)
            row.update(zip(metrics,raw.split(",")))
            row["curl_exit"] = str(code)
            remote = wan.result()
        for prefix,data in (("gw",lan.result() if lan else [""]*3),("wan",remote)):
            row.update(zip([prefix+"_"+f for f in ("loss_pct","avg_ms","max_ms")],data))
        result = telemetry.result()
        if result:
            result["local_time"] = local
        return stamp.timestamp(),row,result
