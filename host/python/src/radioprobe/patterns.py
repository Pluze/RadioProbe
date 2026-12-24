"""Aggregate reception windows by local date. Public claims never identify owners."""
from collections import defaultdict
from datetime import date, datetime
from hashlib import blake2s
import re

from .categories import family
from . import evidence, room

# Bluetooth SIG Assigned Numbers, Company Identifiers and GAP Appearance.
COMPANIES = {6:"Microsoft", 76:"Apple", 117:"Samsung", 224:"Google", 911:"Xiaomi"}
KINDS = {1:"\u624b\u673a", 2:"\u7535\u8111", 3:"\u624b\u8868", 15:"\u8f93\u5165\u8bbe\u5907", 33:"\u97f3\u9891\u63a5\u6536\u5668", 37:"\u8033\u673a"}
NAMES = {"airpods":"\u8033\u673a","iphone":"\u624b\u673a","ipad":"\u5e73\u677f","macbook":"\u7535\u8111",
         "apple watch":"\u624b\u8868","galaxy buds":"\u8033\u673a","galaxy watch":"\u624b\u8868"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles(num INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE,
 brand TEXT DEFAULT '', category TEXT DEFAULT '', evidence TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS periods(day TEXT, id TEXT, begin INTEGER, finish INTEGER,
 hits INTEGER, minutes INTEGER, flagged INTEGER DEFAULT 0, PRIMARY KEY(day,id)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS per_signal ON periods(id,day);
CREATE TABLE IF NOT EXISTS transitions(at INTEGER, day TEXT, id TEXT, kind TEXT,
 PRIMARY KEY(id,at,kind)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS transition_day ON transitions(day);
CREATE TABLE IF NOT EXISTS preferences(details INTEGER);
INSERT INTO preferences SELECT 0 WHERE NOT EXISTS (SELECT 1 FROM preferences);
"""


def signal_key(boot, tag):
    if not re.fullmatch("[0-9a-f]{12}",tag):
        raise ValueError("Invalid trend tag")
    return blake2s(f"{boot}/{tag}".encode(),digest_size=8).hexdigest()


def extract(row):
    facts = set()
    company = row.get("company_id",-1)
    brand = COMPANIES.get(company)
    if brand:
        facts.add(("company",brand))
    appearance = row.get("appearance",-1)
    if company==-2 or appearance==-2:
        facts.add(("conflict","?"))
    if isinstance(appearance,int):
        kind = evidence.APPEARANCES.get(appearance,KINDS.get(appearance >> 6))
        if kind:
            facts.add(("appearance",kind))
    product, basis = family(dict(row,name_hex=""))
    if basis in ("pairing","conflict"):
        facts.add((basis,product))
    for name_hex in row.get("names") or [row.get("name_hex","")]:
        try:
            name = bytes.fromhex(name_hex).decode("utf-8","replace").casefold()
        except (ValueError,TypeError):
            continue
        kind, source = family(dict(name_hex=name_hex))
        if kind:
            facts.add(("conflict" if source=="conflict" else "name",kind))
        else:
            for prefix, value in NAMES.items():
                if name.startswith(prefix):
                    facts.add(("name",value))
    facts.update(("protocol",evidence.PROTOCOLS[k]) for k in row.get("protocols",()) if k in evidence.PROTOCOLS)
    facts.update(("service",kind) for kind in evidence.service_types(row))
    return facts


def claims(rows, boot):
    for row in rows:
        facts = extract(row)
        if facts:
            yield (*evidence.resolve(facts),signal_key(boot,row["tag"]))


def initialize(db):
    if db.execute("SELECT 1 FROM periods LIMIT 1").fetchone():
        return
    # Only backfill what can be established from retained minute bins and events.
    db.execute("""INSERT OR IGNORE INTO profiles(id) SELECT id FROM signals ORDER BY first,id""")
    db.execute("""INSERT OR IGNORE INTO periods(day,id,begin,finish,hits,minutes)
        SELECT date(minute*60,'unixepoch','localtime'),l.id,max(min(minute)*60,s.first),
        min(max(minute)*60+59,s.last),sum(n),count(*) FROM levels l JOIN signals s USING(id)
        GROUP BY 1,l.id""")
    db.execute("""INSERT OR IGNORE INTO transitions SELECT at,date(at,'unixepoch','localtime'),id,kind
        FROM events WHERE kind IN ('first','return','lost')""")


def update(db, at, rows, boot):
    day = date.fromtimestamp(at).isoformat()
    db.execute("INSERT OR IGNORE INTO profiles(id) SELECT id FROM signals WHERE first=?", (at,))
    db.execute("""INSERT INTO periods(day,id,begin,finish,hits,minutes)
        SELECT ?,id,?,?,1,1 FROM signals WHERE state='live'
        ON CONFLICT(day,id) DO UPDATE SET finish=excluded.finish,hits=hits+1,
        minutes=minutes+(excluded.finish/60!=finish/60)""",(day,at,at))
    db.execute("""INSERT OR IGNORE INTO transitions
        SELECT at,?,id,kind FROM events WHERE at=? AND kind IN ('first','return','lost')""",(day,at))
    db.execute("""UPDATE periods SET flagged=1 WHERE day=? AND id IN
        (SELECT id FROM candidates WHERE streak=3 AND confirmed=0)""",(day,))
    for row in rows:
        evidence.save(db,day,signal_key(boot,row["tag"]),extract(row))


def prune(db, cutoff):
    db.execute("DELETE FROM radio_facts WHERE day<?",(cutoff,))
    db.execute("DELETE FROM reception WHERE day<?",(cutoff,))
    db.execute("DELETE FROM periods WHERE day<?",(cutoff,))
    db.execute("DELETE FROM transitions WHERE day<?",(cutoff,))
    db.execute("DELETE FROM profiles WHERE id NOT IN (SELECT id FROM periods)")


def describe(row):
    brand = row["brand"] if row["brand"] not in ("","?") else ""
    category = row["category"] if row["category"] not in ("","?") else ""
    match = " ".join(x for x in (brand,category) if x)
    if category=="Apple Watch":
        match = "Apple Watch \u624b\u8868"
    elif category.startswith("AirPods"):
        match = category+" \u8033\u673a"
    elif category in ("iPhone","iPad","MacBook"):
        match = category
    return f"\u4fe1\u53f7 {row['num']:02d} \xb7 "+("\u53ef\u80fd\u662f "+match+(" \u8bbe\u5907" if not category else "") if match else "\u54c1\u724c\u4e0e\u7c7b\u578b\u672a\u77e5")


def clock(at, days=False):
    return datetime.fromtimestamp(at).strftime("%m/%d %H:%M" if days else "%H:%M")


def analyze(db, row, period):
    key = row["id"]
    facts = evidence.period_facts(db,key,period)
    row = dict(row)
    row["brand"],row["category"],row["evidence"] = evidence.resolve(facts)
    grade, reasons = evidence.explain(facts)
    received = evidence.reception(db,key,period)
    events = db.execute("""SELECT at,day,kind FROM transitions
        WHERE id=? AND day>=? AND day<? ORDER BY at""",(key,*period)).fetchall()
    starts = [e["at"] for e in events if e["kind"]!="lost"]
    ends = [e["at"] for e in events if e["kind"]=="lost"]
    hours = defaultdict(set)
    for event in events:
        kind = "\u6d88\u5931" if event["kind"]=="lost" else "\u51fa\u73b0"
        hours[kind,datetime.fromtimestamp(event["at"]).hour].add(event["day"])
    patterns = []
    for kind in ("\u51fa\u73b0","\u6d88\u5931"):
        n,h = max(((len(days),h) for (k,h),days in hours.items() if k==kind),default=(0,0))
        if n>=3:
            patterns.append(f"\u6709 {n} \u5929\u5728 {h:02d} \u70b9\u81f3 {h+1:02d} \u70b9\u95f4{kind}")
    if row["known"]:
        reason = "\u719f\u6089\uff0c\u66fe\u88ab\u4f60\u6807\u8bb0"
    elif row["flagged"]:
        reason = "\u672a\u6807\u8bb0\uff0c\u8fde\u7eed\u4e09\u8f6e\u6536\u5230\u8f83\u5f3a\u4fe1\u53f7"
    elif row["days"]>=3:
        reason = f"\u5e38\u89c1\uff0c{row['days']} \u5929\u6536\u5230\u8fc7\uff0c\u672a\u6807\u8bb0"
    elif row["minutes"]>=15:
        reason = f"\u5e38\u89c1\uff0c\u7d2f\u8ba1\u7ea6 {row['minutes']} \u5206\u949f\u6709\u4fe1\u53f7\uff0c\u672a\u6807\u8bb0"
    elif len(starts)>1:
        reason = "\u53cd\u590d\u51fa\u73b0\uff0c\u672a\u6807\u8bb0\u4e3a\u719f\u6089"
    else:
        reason = "\u672a\u6807\u8bb0\uff0c\u6682\u4e0d\u80fd\u5224\u65ad\u662f\u5426\u719f\u6089"
    many = row["days"]>1
    when = lambda t: clock(t,many)
    if starts:
        times = "\u3001".join(when(t) for t in starts[-3:])
        line = f"\u51fa\u73b0 {len(starts)} \u6b21"+("\uff0c\u6700\u8fd1\u4e09\u6b21\u5728 " if len(starts)>3 else "\uff0c\u5728 ")+times
    else:
        line = f"\u4ece {when(row['begin'])} \u8d77\u6709\u8bb0\u5f55\uff0c\u672a\u8bb0\u5f55\u5230\u65b0\u7684\u51fa\u73b0"
    if ends:
        line += f"\uff1b\u6d88\u5931 {len(ends)} \u6b21\uff0c\u6700\u8fd1 {when(ends[-1])}"
    else:
        line += f"\uff1b\u6700\u540e\u6536\u5230 {when(row['finish'])}\uff0c\u672a\u786e\u8ba4\u6d88\u5931"
    return dict(title=describe(row),reason=reason,times=line,cycle=room.cycle(starts),
                confidence=evidence.confidence(facts,received.get("windows",0)),
                pattern="\uff0c".join(patterns) or "\u8fd8\u6ca1\u6709\u81f3\u5c11 3 \u5929\u91cd\u590d\u7684\u51fa\u73b0\u6216\u6d88\u5931\u65f6\u6bb5",
                evidence=reasons,grade=grade,reception=received,number=row["num"])


def profiles(db, first, end, key=None):
    period = (first.isoformat(),end.isoformat())
    condition = " AND p.id=?" if key else ""
    rows = list(db.execute("""WITH totals AS (
        SELECT p.id,num,max(EXISTS(SELECT 1 FROM reception r WHERE r.day=p.day AND r.id=p.id)) AS sampled,
        max(EXISTS(SELECT 1 FROM radio_facts f WHERE f.day=p.day AND f.id=p.id)) AS hasfacts,
        max(EXISTS(SELECT 1 FROM radio_facts f
                WHERE f.day=p.day AND f.id=p.id AND f.source IN ('appearance','pairing','name'))) AS typed,
        max(EXISTS(SELECT 1 FROM radio_facts f
                WHERE f.day=p.day AND f.id=p.id AND f.source!='company')) AS specific,min(begin) AS begin,
        max(finish) AS finish,sum(hits) AS hits,sum(minutes) AS minutes,count(*) AS days,max(flagged) AS flagged,
        max(known) AS known FROM periods p JOIN daily_tags USING(day,id) JOIN profiles USING(id)
        WHERE p.day>=? AND p.day<?"""+condition+"""
        GROUP BY p.id), ranked AS (
        SELECT *,row_number() OVER (ORDER BY sampled DESC,flagged DESC,known DESC,days DESC,
            specific DESC,hasfacts DESC,hits DESC,num) AS priority FROM totals)
        SELECT * FROM ranked ORDER BY (priority=1) DESC,typed DESC,
            (SELECT count(*) FROM transitions WHERE id=ranked.id AND day>=? AND day<? AND kind='return') DESC,
            priority LIMIT 2""", (*period,key,*period) if key else (*period,*period)))
    return [analyze(db,row,period) for row in rows]


def lines(items):
    result = []
    for item in items:
        lines = [item["title"]+"\uff08"+item["reason"]+"\uff09",item["times"]]
        if item["grade"]!="\u7c7b\u578b\u4e0d\u660e":
            lines.append(item["confidence"]+" \xb7 "+item["grade"]+" \xb7 "+item["evidence"])
        if item["reception"].get("windows",0)>=3:
            lines.append(item["reception"]["description"])
        if not item["pattern"].startswith("\u8fd8\u6ca1\u6709"):
            lines.append(item["pattern"])
        result.append("\n".join(lines))
    return result
