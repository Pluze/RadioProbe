"""Local, boot-scoped observations. A missing receiver never implies departure."""
from contextlib import contextmanager, closing
from datetime import date, timedelta
import re
import sqlite3
from statistics import median
from threading import Event, Lock, Thread
import time

from . import Device, bulletins, patterns, categories, quiet, evidence, room

DAY = 86400
SCHEMA = """
CREATE TABLE IF NOT EXISTS signals(
 id TEXT PRIMARY KEY, first INTEGER, last INTEGER, level REAL, hits INTEGER,
 seconds INTEGER, visits INTEGER, state TEXT, misses INTEGER, label TEXT DEFAULT '',
 reference INTEGER);
CREATE INDEX IF NOT EXISTS recent ON signals(last);
CREATE TABLE IF NOT EXISTS events(at INTEGER, id TEXT, kind TEXT);
CREATE INDEX IF NOT EXISTS timeline ON events(at);
CREATE INDEX IF NOT EXISTS by_signal ON events(id,at);
CREATE TABLE IF NOT EXISTS scans(at INTEGER PRIMARY KEY, seen INTEGER, dropped INTEGER);
CREATE TABLE IF NOT EXISTS levels(id TEXT, minute INTEGER, total REAL, n INTEGER,
 PRIMARY KEY(id,minute)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS age ON levels(minute);
CREATE TABLE IF NOT EXISTS wifi(channel INTEGER PRIMARY KEY, count INTEGER, peak INTEGER);
CREATE TABLE IF NOT EXISTS survey(at INTEGER);
"""


def observations(boot, rows):
    result = {}
    for row in rows:
        tag = row["tag"]
        bins = row["peaks_dbm"]
        if not re.fullmatch("[0-9a-f]{12}", tag) or len(bins) != 8:
            raise ValueError("Invalid trend sample")
        values = [v for v in bins if v is not None]
        if not values or any(type(v) is not int or not -127 <= v <= 20 for v in values):
            raise ValueError("Invalid signal level")
        key = patterns.signal_key(boot,tag)
        if key in result:
            raise ValueError("Duplicate signal")
        result[key] = median(values), len(values)
    return result


class History:
    def __init__(self, path):
        self.path = path
        self.lock = Lock()
        self.ready = False

    @contextmanager
    def db(self):
        with self.lock:
            self.path.touch(mode=0o600, exist_ok=True)
            with closing(sqlite3.connect(self.path)) as db:
                db.row_factory = sqlite3.Row
                if not self.ready:
                    db.execute("PRAGMA journal_mode=WAL")
                    db.executescript(SCHEMA + bulletins.SCHEMA + patterns.SCHEMA + quiet.SCHEMA + evidence.SCHEMA + room.SCHEMA)
                    bulletins.initialize(db)
                    patterns.initialize(db)
                    latest = db.execute("SELECT max(at) FROM scans").fetchone()[0]
                    if latest:
                        room.archive(db,latest)
                        room.coverage(db,latest//60-1500,latest//60)
                    db.execute("UPDATE signals SET state='paused', misses=0 WHERE state IN ('live','fading')")
                    db.commit()
                    self.ready = True
                with db:
                    yield db

    def pause(self):
        with self.db() as db:
            db.execute("UPDATE signals SET state='paused', misses=0 WHERE state IN ('live','fading')")

            db.execute("UPDATE baseline SET start=0")
            db.execute("DELETE FROM candidates")

    def details_enabled(self):
        with self.db() as db:
            return bool(db.execute("SELECT details FROM preferences").fetchone()[0])

    def scan(self, at, boot, rows, dropped=0, wifi=None, details=()):
        if type(dropped) is not int or dropped < 0:
            raise ValueError("Invalid omitted report count")
        found = observations(boot, rows)
        with self.db() as db:
            previous = db.execute("SELECT max(at) FROM scans").fetchone()[0]
            if previous is None or at//3600 != previous//3600:
                self.prune(db, at)
            if previous is not None and (at <= previous or at-previous > 35):
                db.execute("UPDATE signals SET state='paused', misses=0 WHERE state IN ('live','fading')")
            db.execute("INSERT OR REPLACE INTO scans VALUES(?,?,?)", (at, len(found), dropped))
            if wifi is not None:
                db.execute("DELETE FROM wifi")
                db.execute("DELETE FROM survey")
                db.execute("INSERT INTO survey VALUES(?)", (at,))
                for row in wifi:
                    db.execute("""INSERT INTO wifi VALUES(?,1,?) ON CONFLICT(channel)
                               DO UPDATE SET count=count+1, peak=max(peak,excluded.peak)""",
                               (row["channel"], row["rssi_dbm"]))
            active = db.execute("SELECT * FROM signals WHERE state IN ('live','fading')").fetchall()
            for old in active:
                key = old["id"]
                if key in found:
                    continue
                misses = old["misses"] + int(not dropped)
                state = "away" if misses >= 3 else "fading"
                db.execute("UPDATE signals SET misses=?,state=? WHERE id=?", (misses, state, key))
                if state == "away":
                    db.execute("INSERT INTO events VALUES(?,?,'lost')", (at, key))
            for key, (level, seconds) in found.items():
                old = db.execute("SELECT * FROM signals WHERE id=?", (key,)).fetchone()
                if old is None:
                    db.execute("""INSERT INTO signals(id,first,last,level,hits,seconds,visits,state,misses)
                               VALUES(?,?,?,?,1,?,1,'live',0)""", (key, at, at, level, seconds))
                    event = "first"
                else:
                    event = {"away": "return", "paused": "resume"}.get(old["state"])
                    if not event:
                        level = round(.55*old["level"] + .45*level, 1)
                    db.execute("""UPDATE signals SET last=?, level=?, hits=hits+1, seconds=seconds+?,
                               visits=visits+?, state='live', misses=0 WHERE id=?""",
                               (at, level, seconds, int(event == "return"), key))
                if event:
                    db.execute("INSERT INTO events VALUES(?,?,?)", (at, key, event))
                db.execute("""INSERT INTO levels VALUES(?,?,?,1) ON CONFLICT(id,minute)
                           DO UPDATE SET total=total+excluded.total,n=n+1""", (key, at//60, level))
            bulletins.observe(db, at, previous, found, wifi, dropped, details, boot)
            if dropped:
                db.execute("UPDATE signals SET state='paused' WHERE state='fading' AND last<?", (at-90,))

    @staticmethod
    def prune(db, now):
        db.execute("DELETE FROM levels WHERE minute<?", (now//60-1440,))
        db.execute("DELETE FROM scans WHERE at<?", (now-DAY,))
        db.execute("DELETE FROM events WHERE at<?", (now-7*DAY,))
        db.execute("DELETE FROM signals WHERE last<?", (now-7*DAY,))

    def edit(self, key, label, reference=None):
        if not isinstance(label, str) or len(label) > 40 or not isinstance(key, str):
            raise ValueError("Invalid label")
        if reference is not None and (type(reference) is not int or not -100 <= reference <= -15):
            raise ValueError("Use an RSSI at one meter between -100 and -15")
        with self.db() as db:
            if not db.execute("UPDATE signals SET label=?,reference=? WHERE id=?",
                              (label.strip(), reference, key)).rowcount:
                raise ValueError("Unknown signal")
            if label.strip():
                db.execute("DELETE FROM candidates WHERE id=?", (key,))
                db.execute("UPDATE daily_tags SET known=1 WHERE id=? AND day=date('now','localtime')", (key,))

    def clear(self):
        with self.db() as db:
            db.execute("UPDATE baseline SET start=0")
            db.execute("UPDATE notices SET retry=0,failures=0,period='',sent=0")
            for name in ("room_coverage","room_minutes","radio_facts","reception","strong_windows","quiet_counts","profiles","periods","transitions","distribution","highlights","daily_counts","daily_tags","daily_wifi","candidates","signals", "events", "levels", "scans", "wifi", "survey"):
                db.execute("DELETE FROM "+name)

    def snapshot(self, key="", page=0, query=""):
        now = int(time.time())
        if page < 0 or page > 100000 or len(query) > 40:
            raise ValueError("Invalid filter")
        with self.db() as db:
            def rows(sql, *params):
                return [dict(row) for row in db.execute(sql, params)]
            live = rows("SELECT s.*,p.num,p.brand,p.category,p.evidence FROM signals s LEFT JOIN profiles p USING(id) WHERE state IN ('live','fading') ORDER BY level DESC")
            recent = rows("SELECT * FROM scans ORDER BY at DESC LIMIT 1")
            history = rows("""SELECT s.*,p.num,p.brand,p.category,p.evidence FROM signals s LEFT JOIN profiles p USING(id) WHERE instr(lower(label||' '||id||' '||coalesce(p.brand,'')||' '||coalesce(p.category,'')||' '||printf('%02d',num)),lower(?))
                           ORDER BY last DESC,level DESC,id LIMIT 51 OFFSET ?""", query, page*50)
            selected = rows("SELECT s.*,p.num,p.brand,p.category,p.evidence FROM signals s LEFT JOIN profiles p USING(id) WHERE id=?", key)
            events = rows("""SELECT e.*,s.label,p.num FROM events e JOIN signals s ON s.id=e.id LEFT JOIN profiles p ON p.id=e.id
                          ORDER BY at DESC,e.rowid DESC LIMIT 40""")
            changes = rows("SELECT * FROM events WHERE id=? ORDER BY at DESC LIMIT 20", key)
            levels = rows("SELECT minute,total/n AS rssi FROM levels WHERE id=? ORDER BY minute", key)
            # Only compare adjacent minute buckets. A long absence cannot
            # establish a sudden signal change.
            steps = [abs(b["rssi"]-a["rssi"]) for a,b in zip(levels,levels[1:])
                     if b["minute"]==a["minute"]+1]
            stability = dict(adjacent_minutes=len(steps),
                             median_step_db=round(median(steps),1) if steps else None)
            counts = rows("""SELECT at/60 AS minute,max(seen) AS peak FROM scans WHERE at>=?
                          GROUP BY at/60 ORDER BY minute""", now-3600)
            scans = rows("SELECT at,dropped FROM scans WHERE at>=? AND at<=? ORDER BY at", now-3600, now)
            gaps = [b["at"]-a["at"] for a,b in zip(scans,scans[1:]) if b["at"]-a["at"] > 35]
            sampling = dict(scans=len(scans), partial=sum(bool(s["dropped"]) for s in scans),
                            gaps=len(gaps), longest_gap_s=max(gaps,default=None))
            wifi = rows("SELECT * FROM wifi ORDER BY channel")
            survey = db.execute("SELECT max(at) FROM survey").fetchone()[0]
            total = db.execute("SELECT count(*) FROM signals WHERE last>=?", (now-DAY,)).fetchone()[0]
            today = date.today()
            analysis = patterns.profiles(db,today-timedelta(days=6),today+timedelta(days=1),key) if selected else []
            return dict(analysis=analysis,live=live, recent=recent, history=history[:50], more=len(history)>50,
                        selected=selected, changes=changes, events=events, levels=levels, stability=stability,
                        counts=counts, sampling=sampling, wifi=wifi, survey=survey, total=total, now=now)


class Monitor:
    def __init__(self, studio):
        self.studio = studio
        self.history = History(studio.folder / "presence.sqlite3")
        self.stop = Event()
        self.worker = None
        self.active = False
        self.phase = "Stopped"
        self.error = ""
        self.token = ""
        self.details_method = "off"
        self.checked = 0

    def control(self, action, token=""):
        with self.studio.lock:
            if action == "stop":
                if token != self.token:
                    raise ValueError("Monitor changed")
                self.stop.set()
                return
            if self.active or self.studio.status == "running" or self.studio.radio:
                raise ValueError("Stop the active experiment or monitor first")
            if action == "clear":
                self.history.clear()
                return
            if action != "start":
                raise ValueError("Invalid monitor action")
            self.stop.clear()
            self.checked = 0
            self.details_method = "off"
            self.token = str(time.monotonic_ns())
            self.phase, self.active, self.error = "Opening USB", True, ""
            self.worker = Thread(target=self.run, daemon=True)
            try:
                self.worker.start()
            except RuntimeError as exc:
                self.phase, self.active = "Stopped", False
                self.worker = None
                raise ValueError("Cannot start monitor") from exc

    def snapshot(self, **kwargs):
        with self.studio.lock:
            status = dict(active=self.active, checked=self.checked, details_method=self.details_method, phase="Stopping" if self.active and self.stop.is_set()
                          else self.phase, error=self.error, token=self.token,
                          busy=self.studio.status == "running")
        return dict(**status, **self.history.snapshot(**kwargs))

    @staticmethod
    def job(board, name):
        frames = list(board.run(name))
        if not frames or frames[-1].get("status") != "complete":
            raise RuntimeError("Incomplete survey")
        return frames[1:-1], frames[-1]

    def persist(self, *args):
        # Retry the same transaction without closing USB or counting a new scan.
        while not self.stop.is_set():
            try:
                self.history.scan(*args)
                return True
            except sqlite3.OperationalError as exc:
                code = getattr(exc,"sqlite_errorcode",None)
                # Python 3.10 omits SQLite result codes.
                busy = (code & 255 in (5,6) if code is not None else
                        str(exc).lower() in ("database is locked","database table is locked","database is busy"))
                if not busy:
                    raise
                self.phase = "Waiting for history database"
                self.error = "Database busy. Retrying this scan."
                self.stop.wait(1)
        return False

    def run(self):
        delay = 5
        identity = None
        try:
            while not self.stop.is_set():
                try:
                    with Device(self.studio.port) as board:
                        info, = board.run("system.info")
                        current = info["boot"], info["elf_sha256"]
                        if identity and identity != current:
                            raise ValueError("Board restarted or changed. Check it before restarting.")
                        identity = current
                        if "ble.trend" not in info["capabilities"]:
                            raise ValueError("Firmware lacks ble.trend")
                        next_wifi = next_details = 0
                        mode = "ble.raw" if "ble.raw" in info["capabilities"] else "ble.scan"
                        while not self.stop.is_set():
                            wifi = None
                            if "wifi.scan" in info["capabilities"] and time.monotonic() >= next_wifi:
                                self.phase = "Wi-Fi survey"
                                wifi, _ = self.job(board, "wifi.scan")
                                next_wifi = time.monotonic()+60
                            if self.stop.is_set():
                                break
                            details = ()
                            if (mode in info["capabilities"] and time.monotonic() >= next_details
                                    and self.history.details_enabled()):
                                self.phase = "BLE details"
                                try:
                                    details, _ = self.job(board,mode)
                                except RuntimeError:
                                    if mode!="ble.raw" or "ble.scan" not in info["capabilities"]:
                                        raise
                                    mode = "ble.scan"
                                    self.details_method = "fallback pending"
                                else:
                                    if mode=="ble.raw":
                                        details = categories.compact(details)
                                    self.details_method = mode
                                next_details = time.monotonic()+60
                            if self.stop.is_set():
                                break
                            self.phase = "Listening for BLE"
                            rows, done = self.job(board, "ble.trend")
                            check, = board.run("system.info")
                            if (check["boot"], check["elf_sha256"]) != identity:
                                raise ValueError("Board identity changed. Check USB.")
                            if not self.persist(int(time.time()), info["boot"], rows, done["dropped"], wifi, details):
                                break
                            self.checked += 1
                            self.error, delay = "", 5
                            self.stop.wait(1)
                except (OSError, TimeoutError, RuntimeError) as exc:
                    self.history.pause()
                    self.error = str(exc)[:160]
                    self.phase = f"Retrying USB in {delay}s"
                    self.stop.wait(delay)
                    delay = min(60, delay*2)
        except Exception as exc:
            self.error = str(exc)[:160]
        finally:
            try:
                self.history.pause()
            finally:
                with self.studio.lock:
                    self.active, self.phase = False, "Stopped"
