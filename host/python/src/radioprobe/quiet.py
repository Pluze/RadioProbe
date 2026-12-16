"""Conservative alert budget using room totals, without cross-address identification."""
from statistics import median_high

SCHEMA = """
CREATE TABLE IF NOT EXISTS strong_windows(at INTEGER PRIMARY KEY, total INTEGER);
CREATE TABLE IF NOT EXISTS quiet_counts(day TEXT PRIMARY KEY, suppressed INTEGER);
"""


def gate(db, at, start, day, found):
    # Use only room-wide counts. New tags do not inherit labels or prior histories.
    count = sum(level >= -65 for level, _ in found.values())
    db.execute("DELETE FROM strong_windows WHERE at<? OR at>=?",(max(at-1320,start),at))
    db.execute("INSERT INTO strong_windows VALUES(?,?)",(at,count))
    pending = db.execute("""SELECT c.id,s.first FROM candidates c JOIN signals s USING(id)
        WHERE streak=3 AND confirmed=0 ORDER BY s.first,c.id""").fetchall()
    if not pending:
        return
    recent = [r[0] for r in db.execute("SELECT total FROM strong_windows ORDER BY at DESC LIMIT 3")]
    reserved = 0
    muted = []
    for key, first in pending:
        before = [r[0] for r in db.execute("""SELECT total FROM strong_windows WHERE at<? AND at>=?
            ORDER BY at DESC LIMIT 5""",(first,first-90))]
        # Require sustained additional capacity, not a one-window overlap during rotation.
        if len(before)>=3 and len(recent)==3 and min(recent)>median_high(before)+reserved:
            reserved += 1
        else:
            muted.append((key,))
    if muted:
        db.executemany("DELETE FROM candidates WHERE id=?", muted)
        db.execute("""INSERT INTO quiet_counts VALUES(?,?) ON CONFLICT(day)
                   DO UPDATE SET suppressed=suppressed+excluded.suppressed""",(day,len(muted)))
