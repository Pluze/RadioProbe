"""Private, replayable network evidence. Never expose raw rows over HTTP."""
import csv
import datetime as dt
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
import time
import zlib


def database(root):
    root = Path(root)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(root/"network.db", timeout=15)
    db.execute("pragma journal_mode=wal")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS archive(
        name TEXT PRIMARY KEY, digest TEXT, size INTEGER, content BLOB);
    CREATE TABLE IF NOT EXISTS records(
        stream TEXT, stamp REAL, source TEXT, line INTEGER, body TEXT,
        PRIMARY KEY(source,line));
    CREATE INDEX IF NOT EXISTS by_time ON records(stream,stamp);
    CREATE TABLE IF NOT EXISTS status(name TEXT PRIMARY KEY,stamp REAL,body TEXT);
    """)
    return db


def mark(db, name, **fields):
    db.execute("REPLACE INTO status VALUES(?,?,?)", (name,time.time(),json.dumps(fields)))


def put(db, stream, stamp, row):
    db.execute("INSERT INTO records VALUES(?,?,?,?,?)",
               (stream,stamp,"live/"+stream,time.time_ns(),json.dumps(row,allow_nan=False)))


def parse(name, raw):
    leaf = Path(name).name
    match = re.fullmatch(r"(router-|physical-)?\d{4}-\d{2}-\d{2}\.(csv|tsv)", leaf)
    if match:
        kind = (match[1] or "host-")[:-1]
        for i,row in enumerate(csv.DictReader(io.StringIO(raw.decode()),delimiter="," if match[2]=="csv" else "\t")):
            if None in row or None in row.values():
                continue
            stamp = row["local_time"]
            if stamp.endswith("Z"):
                stamp = stamp[:-1]+"+00:00"
            elif re.search(r"[+-][0-9]{4}$", stamp):
                stamp = stamp[:-2]+":"+stamp[-2:]
            yield kind,dt.datetime.fromisoformat(stamp).timestamp(),name,i,json.dumps(row)
    elif leaf.endswith(".jsonl"):
        for i,line in enumerate(raw.splitlines()):
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row,dict) and row.get("type")=="sample" and isinstance(row.get("epoch"),(float,int)):
                yield "probe" if leaf=="arp-live.jsonl" else "legacy",row["epoch"],name,i,json.dumps(row)


def ingest(db, name, path):
    raw = Path(path).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    old = db.execute("SELECT digest FROM archive WHERE name=?", (name,)).fetchone()
    if old == (digest,):
        return
    if old:
        prior = zlib.decompress(db.execute("SELECT content FROM archive WHERE name=?", (name,)).fetchone()[0])
        if not raw.startswith(prior):
            raise ValueError("History was replaced or truncated")
    blob = zlib.compress(raw,1)
    with db:
        db.execute("REPLACE INTO archive VALUES(?,?,?,?)",(name,digest,len(raw),blob))
        db.execute("DELETE FROM records WHERE source=?",(name,))
        db.executemany("INSERT INTO records VALUES(?,?,?,?,?)",parse(name,raw))
        if zlib.decompress(db.execute("SELECT content FROM archive WHERE name=?", (name,)).fetchone()[0]) != raw:
            raise ValueError("Archive mismatch")


def rows(db, stream, start, end):
    for stamp,body in db.execute("SELECT stamp,body FROM records WHERE stream=? AND stamp BETWEEN ? AND ? ORDER BY stamp",
                                 (stream,start,end)):
        yield stamp,json.loads(body)


def snapshot(db, hours, now=None):
    if hours not in (1,6,24,48,168,336):
        raise ValueError("Invalid interval")
    end = time.time() if now is None else now
    start = end-hours*3600
    router = dict(rows(db,"router",start,end))
    counts = dict(host=0,attempted=0,failed=0,skipped=0,dns_failed=0,probe=0,arp_failed=0)
    buckets = [[0,0,0,0] for _ in range(48)]
    def bucket(t):
        return buckets[min(47,int((t-start)*48/(end-start)))]
    recent = []
    for t,row in rows(db,"host",start,end):
        counts["host"]+=1
        if not row.get("curl_exit"):
            counts["skipped"]+=1
            bucket(t)[2]+=1
            continue
        counts["attempted"]+=1
        bucket(t)[0]+=1
        dns = router.get(t,{}).get("router_dns_ms")
        if dns=="fail":
            counts["dns_failed"]+=1
        if row["curl_exit"]!="0" or not str(row.get("http","")).startswith(("2","3")):
            counts["failed"]+=1
            bucket(t)[1]+=1
            recent.append([int(t),row.get("gw_loss_pct"),row.get("wan_loss_pct"),dns])
    for t,row in rows(db,"probe",start,end):
        counts["probe"]+=1
        if row.get("arp_ms")==-1:
            counts["arp_failed"]+=1
            bucket(t)[3]+=1
    status = {n:dict(json.loads(b),updated=t) for n,t,b in db.execute("SELECT name,stamp,body FROM status")}
    return dict(counts=counts,events=recent[-30:][::-1],status=status,buckets=buckets,start=start,end=end,
                files=db.execute("SELECT COUNT(*) FROM archive").fetchone()[0])
