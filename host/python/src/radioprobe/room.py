"""Local room statistics from completed minutes. No cross-tag joins."""
from collections import defaultdict
from datetime import datetime
from statistics import median
from math import ceil

SCHEMA = """
CREATE TABLE IF NOT EXISTS room_minutes(
 minute INTEGER PRIMARY KEY, day TEXT, hour INTEGER, scans INTEGER,
 heard INTEGER, strong INTEGER, eligible INTEGER, weak INTEGER);
CREATE INDEX IF NOT EXISTS room_day ON room_minutes(day,hour);
CREATE TABLE IF NOT EXISTS room_coverage(
 minute INTEGER PRIMARY KEY, dropped INTEGER NOT NULL);
"""

# Older archives may have outlived their raw scans. A missing row means
# unknown coverage until all of the original scan counters can be read.
WITH_COVERAGE = "SELECT m.*,q.dropped FROM room_minutes m LEFT JOIN room_coverage q USING(minute) "


def coverage(db, start, end):
    db.execute("""INSERT OR IGNORE INTO room_coverage
        SELECT m.minute,sum(s.dropped) FROM scans s
        JOIN room_minutes m ON m.minute=s.at/60
        WHERE s.at>=? AND s.at<? GROUP BY m.minute
        HAVING count(*)=m.scans AND count(s.dropped)=m.scans""", (start*60,end*60))


def usable(row):
    return row["scans"] >= 3 and row["dropped"] == 0


def archive(db, at):
    # Reuse exactly the same smoothed minute bins for backfill and live data.
    end = at//60
    latest = db.execute("SELECT max(minute) FROM room_minutes").fetchone()[0]
    start = max(end-1500,latest+1 if latest is not None else end-1500)
    if start>=end:
        return
    db.execute("""INSERT OR IGNORE INTO room_minutes
        WITH runs AS (SELECT at/60 AS m,count(*) AS scans,sum(seen) AS heard
          FROM scans WHERE at>=? AND at<? GROUP BY m),
        bands AS (SELECT minute,sum(n*(total/n>=-55)) AS strong,
          sum(n*(total/n>=-65)) AS eligible,sum(n*(total/n< -72)) AS weak
          FROM levels WHERE minute>=? AND minute<? GROUP BY minute)
        SELECT m,date(m*60,'unixepoch','localtime'),
          cast(strftime('%H',m*60,'unixepoch','localtime') AS INTEGER),
          scans,heard,coalesce(strong,0),coalesce(eligible,0),coalesce(weak,0)
        FROM runs LEFT JOIN bands ON minute=m""",(start*60,end*60,start,end))
    coverage(db, start, end)


def cycle(starts):
    if len(starts)<4:
        return
    gaps = [b-a for a,b in zip(starts,starts[1:])]
    step = round(median(gaps[-3:]))
    if step<300 or step>86400:
        return
    used = []
    for gap in reversed(gaps):
        if abs(gap-step)>min(120,step*.05):
            break
        used.append(gap)
    if len(used)>=3:
        step = round(median(used))
        return dict(count=len(used)+1,seconds=step,spread=max(used)-min(used),
                    last=starts[-1],expected=starts[-1]+step)


def cycles(db, period, finish):
    groups = defaultdict(list)
    for num,at in db.execute("""SELECT num,at FROM transitions JOIN profiles USING(id)
            WHERE day>=? AND day<? AND kind IN ('first','return') ORDER BY at""",period):
        groups[num].append(at)
    result = []
    for num,starts in groups.items():
        match = cycle(starts)
        if match:
            result.append(dict(number=num,**match))
    return sorted(result,key=lambda x:(x["expected"]<finish,-x["count"],x["spread"]))[:5]


def reference(rows, minute, day, hour):
    # Exclude the two minutes under evaluation and partial sampling.
    prior = [r for r in rows if r["minute"]<minute-1 and usable(r)]
    same = [r for r in prior if r["day"]<day and r["hour"]==hour]
    days = defaultdict(int)
    for r in same:
        days[r["day"]]+=1
    qualified = {d for d,n in days.items() if n>=10}
    sample = ([r for r in same if r["day"] in qualified] if len(qualified)>=3 else
              [r for r in prior if r["minute"]>=minute-31])
    if len(sample)<10:
        return {}
    def band(k):
        return sorted(r[k]/r["scans"] for r in sample)
    counts = band("eligible")
    return dict(days=len(qualified) if len(qualified)>=3 else 0,minutes=len(sample),
                usual=round(median(counts),1),limit=ceil(counts[ceil(.9*len(counts))-1]),
                total=round(median(band("heard")),1))


def episodes(rows,first):
    # Walk forward. Never use a later minute to score an earlier rise.
    by_hour = defaultdict(list)
    history = {}
    recent = {}
    samples = {}
    result = []
    for row in rows:
        day,h,m = row["day"],row["hour"],row["minute"]
        if day>=first and usable(row) and m-1 in recent and samples[m-1]["day"]>=first:
            if (day,h) not in history:
                history[day,h] = reference(
                    [x for x in by_hour[h] if x["day"]<day],m,day,h)
            ref = history[day,h]
            if not ref.get("days"):
                ref = reference([samples[i] for i in range(m-31,m-1) if i in recent],m,day,h)
            low = min(row["eligible"]/row["scans"],recent[m-1])
            if ref and low>ref["limit"]:
                if result and result[-1]["end"]>=m-1:
                    result[-1]["end"]=m
                else:
                    result.append(dict(start=m-1,end=m,limit=ref["limit"]))
        if usable(row):
            samples[m]=row
            recent[m]=row["eligible"]/row["scans"]
        by_hour[h].append(row)
    return result


def assess(db, first, end, finish):
    if not finish:
        return {}
    day,hour = datetime.fromtimestamp(finish).strftime("%Y-%m-%d %H").split()
    rows = db.execute(WITH_COVERAGE + "WHERE day<? AND minute<? ORDER BY minute",(end,finish//60)).fetchall()
    current = [r for r in rows if first<=r["day"]<=day]
    buckets = defaultdict(list)
    for r in current:
        buckets[r["hour"]].append(r)
    hours = []
    for h,items in sorted(buckets.items()):
        n = sum(r["scans"] for r in items)
        hours.append(dict(hour=h,scans=n,**{k:round(sum(r[k] for r in items)/n,2)
                     for k in ("heard","strong","weak","eligible")}))
    # Compare the last completed minute with its own hour, including at midnight.
    stamp = datetime.fromtimestamp((finish//60-1)*60)
    ref = reference(rows,finish//60-1,stamp.date().isoformat(),stamp.hour)
    tail = [r for r in current if finish//60-2<=r["minute"]<finish//60 and usable(r)]
    recent = min((r["eligible"]/r["scans"] for r in tail),default=0) if len(tail)==2 else None
    rises = episodes(rows,first)
    quality = dict(observed=len(current), usable=sum(usable(r) for r in current),
                   unknown=sum(r["dropped"] is None for r in current),
                   incomplete=sum(bool(r["dropped"]) for r in current),
                   sparse=sum(r["dropped"] == 0 and r["scans"] < 3 for r in current))
    return dict(quality=quality,rises=len(rises),latest=rises[-1]["start"]*60 if rises else None,hours=hours,baseline=ref,recent=round(recent,2) if recent is not None else None,
                elevated=bool(ref and recent is not None and recent>ref["limit"]),
                cycles=cycles(db,(first,end),finish),at=finish)


def notes(room, preview):
    if not room:
        return []
    result = []
    full = [h for h in room["hours"] if h["scans"]>=60]
    if len(full)>=2:
        ordered = sorted(full,key=lambda x:x["heard"])
        lo,hi = ordered[0],ordered[-1]
        if hi["heard"]-lo["heard"]>=1:
            result.append(f"\u6bcf\u8f6e\u5e73\u5747\u6536\u5230\u7684\u6807\u7b7e\uff0c{lo['hour']} \u70b9\u6700\u5c11\uff08{lo['heard']:.1f}\uff09\uff0c"
                          f"{hi['hour']} \u70b9\u6700\u591a\uff08{hi['heard']:.1f}\uff09\u3002\u5bf9\u5e94\u5f31\u4fe1\u53f7 {lo['weak']:.1f} \u548c {hi['weak']:.1f} \u4e2a\u3002")
    if room["rises"]:
        result.append(f"\u8f83\u5f3a\u4fe1\u53f7\u8fde\u7eed\u4e24\u5206\u949f\u8d85\u51fa\u57fa\u7ebf\u5171 {room['rises']} \u6bb5\uff0c\u6700\u8fd1\u4e00\u6bb5\u59cb\u4e8e {datetime.fromtimestamp(room['latest']):%m/%d %H:%M}\u3002")
    ref = room["baseline"]
    if ref and room["recent"] is not None:
        basis = f"\u6b64\u524d {ref['days']} \u5929\u540c\u65f6\u6bb5" if ref["days"] else "\u6b64\u524d\u534a\u5c0f\u65f6"
        state = "\u6301\u7eed\u504f\u9ad8" if room["elevated"] else "\u672a\u6301\u7eed\u8d85\u51fa\u5e38\u89c1\u8303\u56f4"
        result.append(f"\u622a\u81f3 {datetime.fromtimestamp(room['at']):%H:%M}\uff0c\u8fde\u7eed\u4e24\u5206\u949f\u8f83\u5f3a\u4fe1\u53f7{state}\uff0c"
                      f"{basis}\u901a\u5e38\u6bcf\u8f6e {ref['usual']:g} \u4e2a\uff0c\u53c2\u8003\u4e0a\u9650 {ref['limit']} \u4e2a\u3002")
    for c in room["cycles"][:2]:
        text = f"#{c['number']} \u8fde\u7eed {c['count']} \u6b21\u51fa\u73b0\uff0c\u95f4\u9694\u7ea6 {c['seconds']/60:.1f} \u5206\u949f"
        if preview and c["expected"]>room["at"]:
            text += f"\uff0c\u9884\u8ba1\u4e0b\u6b21\u5728 {datetime.fromtimestamp(c['expected']):%m/%d %H:%M} \u5de6\u53f3"
        result.append(text+"\u3002")
    return result


def alerts(db,at):
    pending = db.execute("""SELECT id,streak FROM candidates JOIN signals USING(id)
        WHERE confirmed=1 AND streak>=3 AND state='live' AND label='' AND last>=?
        ORDER BY streak DESC,level DESC""",(at-30,)).fetchall()
    if not pending:
        return [],""
    now = datetime.fromtimestamp(at)
    rows = db.execute(WITH_COVERAGE + "WHERE hour=? OR minute>=?",
                      (now.hour,at//60-32)).fetchall()
    ref = reference(rows,at//60-1,now.date().isoformat(),now.hour)
    if not ref:
        return [k for k,n in pending],"\u57fa\u7ebf\u79ef\u7d2f\u4e2d\uff0c\u8f83\u5f3a\u4fe1\u53f7\u5df2\u8fde\u7eed\u4e09\u8f6e\u51c0\u589e\u3002\n"
    counts = [r[0] for r in db.execute("""SELECT total FROM strong_windows
              WHERE at>=? ORDER BY at DESC LIMIT 3""",(at-75,))]
    high = len(counts)==3 and min(counts)>ref["limit"]
    ids = [k for k,n in pending if high or n>=6]
    message = ("\u8fde\u7eed\u4e09\u8f6e\u8d85\u51fa\u57fa\u7ebf" if high else
               "\u8f83\u5f3a\u65b0\u4fe1\u53f7\u5df2\u6301\u7eed\u516d\u8f6e" if ids else "\u7b49\u5f85\u65b0\u4fe1\u53f7\u6301\u7eed\u516d\u8f6e")
    return ids,f"{message}\uff0c\u901a\u5e38\u6bcf\u8f6e {ref['usual']:g} \u4e2a\u8f83\u5f3a\u4fe1\u53f7\uff0c\u53c2\u8003\u4e0a\u9650 {ref['limit']} \u4e2a\u3002\n"
