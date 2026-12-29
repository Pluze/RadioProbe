"""Local calendar reports and new-signal confirmation. Never store the Bark key in SQLite."""
from datetime import date, datetime, timedelta
from http.client import HTTPSConnection
import json
import re
from threading import Event, Thread
import time

from . import patterns, quiet, evidence, room

SCHEMA = """
CREATE TABLE IF NOT EXISTS daily_tags(day TEXT, id TEXT, known INTEGER,
 PRIMARY KEY(day,id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS daily_counts(day TEXT PRIMARY KEY, scans INTEGER, peak INTEGER,
 drops INTEGER, minutes INTEGER, firsts INTEGER, lost INTEGER, returns INTEGER);
CREATE TABLE IF NOT EXISTS distribution(day TEXT, seen INTEGER, n INTEGER, PRIMARY KEY(day,seen));
CREATE TABLE IF NOT EXISTS highlights(day TEXT PRIMARY KEY, first_at INTEGER, last_at INTEGER,
 confirmed INTEGER DEFAULT 0, latest INTEGER DEFAULT 0, monitored INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS daily_wifi(day TEXT PRIMARY KEY, peak INTEGER);
CREATE TABLE IF NOT EXISTS candidates(id TEXT PRIMARY KEY, streak INTEGER, confirmed INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS notices(kind TEXT PRIMARY KEY, enabled INTEGER DEFAULT 1,
 sent INTEGER DEFAULT 0, period TEXT DEFAULT '', retry INTEGER DEFAULT 0, failures INTEGER DEFAULT 0);
INSERT OR IGNORE INTO notices(kind) VALUES('alerts'),('daily'),('weekly');
CREATE TABLE IF NOT EXISTS baseline(start INTEGER);
"""
DAY = timedelta(days=1)


def initialize(db):
    # Seed the first partial report using only retained observations.
    if not db.execute("SELECT 1 FROM baseline").fetchone():
        db.execute("""INSERT INTO distribution SELECT date(at,'unixepoch','localtime'),seen,count(*)
                      FROM scans GROUP BY 1,2""")
        db.execute("""INSERT INTO highlights(day,first_at,last_at)
                      SELECT date(at,'unixepoch','localtime'),min(at),max(at) FROM scans GROUP BY 1""")
        db.execute("""INSERT OR IGNORE INTO daily_wifi
                   SELECT date(at,'unixepoch','localtime'),coalesce((SELECT sum(count) FROM wifi),0)
                   FROM survey""")
        db.execute("""INSERT INTO daily_counts
                   SELECT date(at,'unixepoch','localtime'),count(*),max(seen),sum(dropped),
                          count(distinct at/60),0,0,0 FROM scans GROUP BY 1""")
        for day, firsts, lost, returns in db.execute("""SELECT date(at,'unixepoch','localtime'),
                sum(kind='first'),sum(kind='lost'),sum(kind='return') FROM events GROUP BY 1""").fetchall():
            db.execute("UPDATE daily_counts SET firsts=?,lost=?,returns=? WHERE day=?",
                       (firsts,lost,returns,day))
        db.execute("""INSERT OR IGNORE INTO daily_tags
                   SELECT date(l.minute*60,'unixepoch','localtime'),l.id,s.label!=''
                   FROM levels l JOIN signals s ON l.id=s.id""")
    db.execute("DELETE FROM candidates")
    db.execute("DELETE FROM baseline")
    db.execute("INSERT INTO baseline VALUES(0)")


def observe(db, at, previous, found, wifi, dropped, details, boot):
    day = date.fromtimestamp(at)
    if previous is None or previous >= at or at-previous > 35:
        db.execute("DELETE FROM candidates")
        db.execute("UPDATE baseline SET start=0")
    db.execute("UPDATE baseline SET start=? WHERE start=0", (at,))
    start = db.execute("SELECT start FROM baseline").fetchone()[0]
    db.execute("""INSERT INTO daily_tags SELECT ?,id,label!='' FROM signals WHERE state='live'
               ON CONFLICT(day,id) DO UPDATE SET known=max(known,excluded.known)""", (day.isoformat(),))
    events = dict(db.execute("SELECT kind,count(*) FROM events WHERE at=? GROUP BY kind",(at,)))
    db.execute("""INSERT INTO daily_counts VALUES(?,1,?,?,?,?,?,?) ON CONFLICT(day) DO UPDATE SET
               scans=scans+1, peak=max(peak,excluded.peak), drops=drops+excluded.drops,
               minutes=minutes+excluded.minutes, firsts=firsts+excluded.firsts,
               lost=lost+excluded.lost, returns=returns+excluded.returns""",
               (day.isoformat(),len(found),dropped,int(previous is None or previous//60!=at//60),
                events.get("first",0),events.get("lost",0),events.get("return",0)))
    if wifi is not None:
        db.execute("""INSERT INTO daily_wifi VALUES(?,?) ON CONFLICT(day)
                   DO UPDATE SET peak=max(peak,excluded.peak)""", (day.isoformat(), len(wifi)))
    db.execute("""DELETE FROM candidates WHERE id NOT IN
               (SELECT id FROM signals WHERE label='' AND first>=?)""", (at-1200,))
    db.execute("UPDATE candidates SET streak=0 WHERE id NOT IN (SELECT id FROM signals WHERE state='live')")
    db.execute("""INSERT OR IGNORE INTO candidates(id,streak)
               SELECT id,0 FROM signals WHERE first=? AND first>=? AND label=''""", (at,start+120))
    db.executemany("UPDATE candidates SET streak=CASE WHEN ?>=-65 THEN streak+1 ELSE 0 END WHERE id=?",
                   [(level, key) for key, (level, _) in found.items()])
    db.execute("""INSERT INTO distribution VALUES(?,?,1) ON CONFLICT(day,seen)
               DO UPDATE SET n=n+1""", (day.isoformat(),len(found)))
    if previous is None or previous//60!=at//60:
        room.archive(db,at)
    if dropped:
        # A partial inventory cannot establish a sustained net increase.
        db.execute("UPDATE candidates SET streak=0")
        db.execute("DELETE FROM strong_windows")
    else:
        quiet.gate(db,at,start,day.isoformat(),found)
    evidence.record(db,day.isoformat(),at,found)
    patterns.update(db,at,details,boot)
    count = db.execute("SELECT count(*) FROM candidates WHERE streak=3 AND confirmed=0").fetchone()[0]
    db.execute("UPDATE candidates SET confirmed=1 WHERE streak=3 AND confirmed=0")
    db.execute("""INSERT INTO highlights VALUES(?,?,?,?,?,?) ON CONFLICT(day) DO UPDATE SET
               last_at=excluded.last_at, confirmed=confirmed+excluded.confirmed,
               latest=max(latest,excluded.latest), monitored=monitored+excluded.monitored""",
               (day.isoformat(),at,at,count,at if count else 0,int(at>=start+120)))
    if previous is None or previous//3600 != at//3600:
        cutoff = (day-15*DAY).isoformat()
        db.execute("DELETE FROM daily_tags WHERE day<?", (cutoff,))
        patterns.prune(db,cutoff)
        db.execute("DELETE FROM room_minutes WHERE day<?",(cutoff,))
        db.execute("DELETE FROM room_coverage WHERE minute NOT IN (SELECT minute FROM room_minutes)")
        db.execute("DELETE FROM quiet_counts WHERE day<?",(cutoff,))
        db.execute("DELETE FROM distribution WHERE day<?", (cutoff,))
        db.execute("DELETE FROM highlights WHERE day<?", (cutoff,))
        db.execute("DELETE FROM daily_counts WHERE day<?", (cutoff,))
        db.execute("DELETE FROM daily_wifi WHERE day<?", (cutoff,))


def summary(db, first, end):
    """Local half-open calendar interval. Midnight offsets may differ across DST."""
    days = first.isoformat(), end.isoformat()
    values = db.execute("""SELECT sum(scans),max(peak),sum(drops),sum(minutes),sum(firsts),
                        sum(lost),sum(returns) FROM daily_counts WHERE day>=? AND day<?""",days).fetchone()
    scans, peak, drops, minutes, firsts, lost, returns = (v or 0 for v in values)
    tags, known = db.execute("""SELECT count(*),coalesce(sum(familiar),0)
        FROM (SELECT id,max(known) familiar FROM daily_tags WHERE day>=? AND day<? GROUP BY id)""",days).fetchone()
    wifi = db.execute("SELECT max(peak) FROM daily_wifi WHERE day>=? AND day<?",days).fetchone()[0]
    low, high = 0, 0
    histogram = list(db.execute("""SELECT seen,sum(n) FROM distribution WHERE day>=? AND day<?
                              GROUP BY seen ORDER BY seen""",days))
    if histogram:
        def percentile(fraction):
            cumulative = 0
            for seen, count in histogram:
                cumulative += count
                if cumulative >= scans*fraction:
                    return seen
            return histogram[-1][0]
        low, high = percentile(.1), percentile(.9)
    begin, finish, confirmed, latest, monitored, observed_days = db.execute("""
        SELECT min(first_at),max(last_at),sum(confirmed),max(latest),sum(monitored),count(*)
        FROM highlights WHERE day>=? AND day<?""",days).fetchone()
    muted = db.execute("SELECT coalesce(sum(suppressed),0) FROM quiet_counts WHERE day>=? AND day<?",days).fetchone()[0]
    return dict(room=room.assess(db,*days,finish),coverage=evidence.coverage(db,days),suppressed=muted,profiles=patterns.profiles(db,first,end),low=low,high=high,begin=begin,finish=finish,confirmed=confirmed or 0,
                latest=latest,monitored=monitored or 0,days=observed_days,first=days[0], last=(end-DAY).isoformat(), scans=scans, peak=peak, dropped=drops,
                minutes=minutes, tags=tags, known=known, new=firsts,
                returns=returns, lost=lost, wifi=wifi)


def due(now):
    today = now.date()
    monday = today - today.weekday()*DAY
    if now.hour >= 8:
        yield "daily", today-DAY, today
    if today > monday or (now.hour, now.minute) >= (8,5):
        yield "weekly", monday-7*DAY, monday


def local_time(at, fmt="%H:%M"):
    return datetime.fromtimestamp(at).strftime(fmt)


def report_text(kind, r):
    weekly = kind in ("weekly","week_preview")
    heading = {"daily":"\u6628\u65e5\u7b80\u62a5","weekly":"\u4e0a\u5468\u56de\u987e","preview":"\u4eca\u65e5\u7b80\u62a5","week_preview":"\u672c\u5468\u56de\u987e"}[kind]
    if not r["scans"]:
        return heading+" \xb7 \u6682\u65e0\u8bb0\u5f55", "\u6ca1\u6709\u6536\u5230\u626b\u63cf\u7ed3\u679c\u3002\u8bf7\u68c0\u67e5\u7535\u8111\u4e0a\u7684\u76d1\u63a7\u662f\u5426\u5f00\u542f\u3002"
    count = r["confirmed"]
    lines = []
    if count:
        headline = f"\u51fa\u73b0 {count} \u4e2a\u6301\u7eed\u8f83\u5f3a\u7684\u65b0\u4fe1\u53f7"
    elif r.get("suppressed"):
        headline = "\u672a\u786e\u8ba4\u6301\u7eed\u65b0\u589e\u7684\u5f3a\u4fe1\u53f7"
    elif r["monitored"] < 3:
        headline = "\u6b63\u5728\u4e86\u89e3\u5468\u56f4\u73af\u5883"
    else:
        headline = "\u672a\u53d1\u73b0\u6301\u7eed\u8f83\u5f3a\u7684\u65b0\u4fe1\u53f7"
    spread = str(r["low"]) if r["low"]==r["high"] else f"{r['low']}\u2013{r['high']}"
    if r["peak"]==0:
        lines.append("\u76d1\u6d4b\u671f\u95f4\u6ca1\u6709\u6536\u5230\u84dd\u7259\u5e7f\u64ad\u3002")
    elif r["high"]==0:
        lines.append("\u5927\u90e8\u5206\u65f6\u95f4\u6ca1\u6709\u6536\u5230\u84dd\u7259\u5e7f\u64ad\u3002")
    else:
        lines.append(f"\u901a\u5e38\u80fd\u540c\u65f6\u6536\u5230 {spread} \u4e2a\u84dd\u7259\u4fe1\u53f7\u3002")
    if r["monitored"] < 3:
        lines.append("\u89c2\u6d4b\u65f6\u95f4\u8fd8\u77ed\uff0c\u6682\u65f6\u65e0\u6cd5\u5224\u65ad\u54ea\u4e9b\u662f\u65b0\u4fe1\u53f7\u3002")
    elif r["known"]:
        lines.append(f"\u8fd9\u6bb5\u65f6\u95f4\u5171\u89c1\u5230 {r['known']} \u4e2a\u5df2\u6807\u8bb0\u7684\u719f\u6089\u4fe1\u53f7\u3002")
    minutes = r["minutes"]
    duration = (f"{minutes//60} \u5c0f\u65f6 " if minutes>=60 else "")+(f"{minutes%60} \u5206\u949f" if minutes%60 else "")
    if weekly:
        scope = f"{r['first'][5:]} \u81f3 {r['last'][5:]} \xb7 \u8986\u76d6 {r['days']} \u5929"
    else:
        start_label = local_time(r["begin"], "%m\u6708%d\u65e5 %H:%M")
        scope = f"{start_label}\u2013{local_time(r['finish'])}"
    lines.append(scope+" \xb7 \u76d1\u6d4b\u7ea6 "+duration.strip())
    if r.get("suppressed"):
        lines.append(f"\u6709 {r['suppressed']} \u6b21\u6807\u7b7e\u53d8\u5316\u672a\u4f34\u968f\u5f3a\u4fe1\u53f7\u51c0\u589e\uff0c\u5df2\u9759\u9ed8\u3002")
    lines.extend(room.notes(r.get("room"),kind in ("preview","week_preview")))
    coverage = r.get("coverage",{})
    if any(coverage.get(k) for k in ("typed","brand_only","capability","protocol")):
        parts = []
        for field, description in (("protocol","\u53ef\u5224\u65ad\u5e7f\u64ad\u7528\u9014"),("typed","\u6709\u7c7b\u578b\u7ebf\u7d22"),("capability","\u4ec5\u80fd\u5224\u65ad\u529f\u80fd"),("brand_only","\u4ec5\u6709\u5382\u5546\u7ebf\u7d22")):
            if coverage.get(field):
                parts.append(str(coverage[field])+" \u4e2a"+description)
        lines.append("\u671f\u95f4\u7684\u84dd\u7259\u6807\u7b7e\u4e2d\uff0c"+"\uff0c".join(parts)+"\u3002")
    if coverage.get("supported"):
        lines.append(f"\u5176\u4e2d {coverage['supported']} \u4e2a\u6807\u7b7e\u6709\u591a\u9879\u7c7b\u578b\u8bc1\u636e\u4e14\u81f3\u5c11\u547d\u4e2d\u4e09\u8f6e\u3002")
    if coverage.get("conflict"):
        lines.append(f"\u53e6\u6709 {coverage['conflict']} \u4e2a\u6807\u7b7e\u4fe1\u606f\u77db\u76fe\uff0c\u6682\u4e0d\u5224\u65ad\u3002")
    if r.get("profiles"):
        lines.extend(["",*patterns.lines(r["profiles"])])
    return heading+" \xb7 "+headline, "\n".join(lines)


def alert_text(count, at, items):
    if items:
        title = f"\u9644\u8fd1\u6709 {count} \u4e2a\u6301\u7eed\u8f83\u5f3a\u7684\u65b0\u84dd\u7259\u4fe1\u53f7"
        return title, "\n".join(patterns.lines(items))
    return (f"\u9644\u8fd1\u51fa\u73b0 {count} \u4e2a\u8f83\u5f3a\u7684\u65b0\u84dd\u7259\u4fe1\u53f7",
            f"{local_time(at)} \u5df2\u8fde\u7eed\u4e09\u6b21\u6536\u5230\u3002\n\u5982\u679c\u521a\u6253\u5f00\u4e86\u84dd\u7259\u8bbe\u5907\uff0c\u53ef\u4ee5\u5728\u96f7\u8fbe\u4e2d\u6838\u5bf9\u5e76\u6807\u8bb0\u3002")


def send(keyfile, title, body, *, group="RadioProbe", level=None):
    if keyfile.is_symlink() or keyfile.stat().st_mode & 0o077:
        raise ValueError("Private key file required")
    key = keyfile.read_text().strip()
    if not re.fullmatch("[A-Za-z0-9_-]{8,128}", key):
        raise ValueError("Invalid Bark configuration")
    fields = dict(device_key=key, title=title, body=body, group=group)
    if level:
        fields["level"] = level
    payload = json.dumps(fields)
    client = HTTPSConnection("api.day.app", timeout=8)
    try:
        client.request("POST", "/push", payload, {"Content-Type":"application/json"})
        response = client.getresponse()
        if response.status != 200 or json.loads(response.read(8192)).get("code") != 200:
            raise RuntimeError("Bark rejected delivery")
    finally:
        client.close()


class Bulletins:
    def __init__(self, history):
        self.history = history
        self.path = history.path.with_name("bark.key")
        self.stop = Event()
        self.worker = Thread(target=self.run, daemon=True)
        self.error = False

    def configure(self, kind, enabled):
        if kind=="details" and type(enabled) is bool:
            with self.history.db() as db:
                db.execute("UPDATE preferences SET details=?", (enabled,))
            return
        if type(enabled) is not bool or kind not in ("daily","weekly","alerts"):
            raise ValueError("Invalid notification preference")
        with self.history.db() as db:
            db.execute("UPDATE notices SET enabled=?,retry=0,failures=0 WHERE kind=?", (enabled,kind))
            if kind == "alerts":
                db.execute("DELETE FROM candidates")

    def snapshot(self):
        today = date.today()
        with self.history.db() as db:
            daily = summary(db,today,today+DAY)
            week = summary(db,today-today.weekday()*DAY,today+DAY)
            pending,context = room.alerts(db,int(time.time()))
            return dict(cycles=room.cycles(db,((today-6*DAY).isoformat(),(today+DAY).isoformat()),int(time.time())),pending=len(pending),context=context,configured=self.path.is_file(), error=self.error,
                        details=bool(db.execute("SELECT details FROM preferences").fetchone()[0]),
                        previews=[report_text("preview",daily),report_text("week_preview",week)],
                        notices=[dict(r) for r in db.execute("SELECT * FROM notices")],
                        today=daily, week=week)

    def tick(self, at):
        if not self.path.is_file():
            return
        with self.history.db() as db:
            policies = {r["kind"]:dict(r) for r in db.execute("SELECT * FROM notices")}
            items = []
            for kind, start, end in due(datetime.fromtimestamp(at)):
                rule = policies[kind]
                if rule["enabled"] and rule["period"] < start.isoformat() and at>=rule["retry"]:
                    report = summary(db,start,end)
                    # Never backfill periods prior to the first retained observation.
                    if db.execute("SELECT 1 FROM daily_counts WHERE day<? LIMIT 1",(end.isoformat(),)).fetchone():
                        items.append((kind,start.isoformat(),report_text(kind,report),[]))
            rule = policies["alerts"]
            if rule["enabled"] and at>=max(rule["retry"],rule["sent"]+900):
                ids,context = room.alerts(db,at)
                if ids:
                    today = date.fromtimestamp(at)
                    samples = [p for key in ids[:2] for p in patterns.profiles(db,today-DAY,today+DAY,key)]
                    title,body = alert_text(len(ids),at,samples)
                    items.append(("alerts","",(title,context+body),ids))
        # No SQLite lock or serial session is held while contacting Bark.
        for kind, period, message, ids in items:
            if self.stop.is_set():
                return
            with self.history.db() as db:
                if not db.execute("SELECT enabled FROM notices WHERE kind=?", (kind,)).fetchone()[0]:
                    continue
            try:
                send(self.path,*message)
            except Exception:
                wait = min(3600,60*2**min(6,policies[kind]["failures"]))
                with self.history.db() as db:
                    db.execute("UPDATE notices SET failures=failures+1,retry=? WHERE kind=?", (at+wait,kind))
            else:
                with self.history.db() as db:
                    db.execute("UPDATE notices SET sent=?,period=?,retry=0,failures=0 WHERE kind=?",
                               (at,period,kind))
                    db.executemany("DELETE FROM candidates WHERE id=?", [(key,) for key in ids])

    def run(self):
        while not self.stop.is_set():
            try:
                self.tick(int(time.time()))
                self.error = False
            except Exception:
                self.error = True
            self.stop.wait(12)
