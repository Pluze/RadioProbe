"""Room estimates stay causal, scoped and independent of the USB session."""
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from radioprobe import room, evidence
from radioprobe.bulletins import Bulletins, summary, report_text
from radioprobe.presence import History, Monitor


class RoomTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.h = History(Path(folder.name)/"test.db")
        self.t = int(datetime(2026,1,4,12).timestamp())
        self.day = datetime.fromtimestamp(self.t).date()
        self.row = dict(tag="abcdef123456",peaks_dbm=[-50]*8)

    def test_cycle_restart_and_privacy(self):
        for j in range(4):
            t = self.t+j*600
            for i in range(4):
                self.h.scan(t+i*10,1,[] if i else [self.row])
        with self.h.db() as db:
            result = summary(db,self.day,self.day+timedelta(days=1))
            c, = result["room"]["cycles"]
            self.assertEqual((c["count"],c["expected"]),(4,self.t+2400))
            self.assertIn("#1 ",report_text("weekly",result)[1])
            self.assertNotIn(self.row["tag"],str(result))
            self.assertFalse(room.cycle([0,600,1200,2000]))
            self.assertFalse(room.cycle([0,60,120,180]))
            self.assertFalse(room.cycle([0,600,1200]))
        self.h.clear()
        with self.h.db() as db:
            self.assertFalse(db.execute("SELECT * FROM room_minutes").fetchall())

    def test_baseline_backfill_and_gaps(self):
        for j in range(14):
            for i in range(3):
                self.h.scan(self.t+j*60+i*10,1,[self.row] if j>=11 else [])
        with self.h.db() as db:
            data = summary(db,self.day,self.day+timedelta(days=1))["room"]
            self.assertEqual(data["rises"],1)
            self.assertTrue(data["elevated"])
            self.assertEqual(data["baseline"]["limit"],0)
            db.execute("DELETE FROM room_minutes")
        h = History(self.h.path)
        with h.db() as db:
            self.assertEqual(summary(db,self.day,self.day+timedelta(days=1))["room"],data)
        h.scan(self.t+3000,1,[])
        with h.db() as db:
            self.assertIsNone(summary(db,self.day,self.day+timedelta(days=1))["room"]["recent"])

    def test_no_rise_imported_from_previous_period(self):
        rows = [dict(day="a" if i<12 else "b",minute=i,hour=12,scans=3,heard=5,
                     eligible=3 if i>=11 else 0) for i in range(13)]
        self.assertEqual(room.episodes(rows,"b"),[])
        self.assertEqual(len(room.episodes(rows,"a")),1)

    def test_hour_comparison_and_confidence(self):
        rows = [dict(day=str(d),hour=12,minute=d*1440+i,scans=4,heard=12,eligible=8)
                for d in range(3) for i in range(10)]
        self.assertEqual(room.reference(rows,5000,"3",12)["days"],3)
        self.assertFalse(room.reference(rows,5000,"3",13))
        facts = {("appearance","iPhone"),("company","Apple")}
        self.assertNotEqual(evidence.confidence(facts,2),evidence.confidence(facts,3))
        self.assertEqual(evidence.confidence(facts|{("conflict","?")},10),evidence.confidence(set(),0))

    @patch("radioprobe.bulletins.send")
    def test_usual_counts_wait_for_six(self,push):
        worker = Bulletins(self.h)
        worker.path.touch()
        for i in range(72):
            self.h.scan(self.t+10*i,1,[self.row] if i<66 else [])
        for i in range(72,78):
            self.h.scan(self.t+10*i,1,[dict(self.row,tag="123456abcdef")])
            worker.tick(self.t+10*i)
            self.assertEqual(push.call_count,int(i==77))
        self.assertNotIn("123456abcdef",str(push.call_args))

    def test_reader_and_busy_retry(self):
        self.h.scan(self.t,1,[])
        reader = sqlite3.connect(self.h.path)
        self.addCleanup(reader.close)
        reader.execute("BEGIN")
        reader.execute("SELECT * FROM scans").fetchall()
        self.h.scan(self.t+10,1,[])
        self.assertEqual(reader.execute("SELECT count(*) FROM scans").fetchone()[0],1)
        reader.rollback()
        m = Monitor(type("Studio",(),dict(folder=self.h.path.parent)))
        busy = sqlite3.OperationalError()
        busy.sqlite_errorcode = 5
        with patch.object(m.history,"scan",side_effect=[busy,sqlite3.OperationalError("database is locked"),None]) as scan, patch.object(m.stop,"wait"):
            self.assertTrue(m.persist(self.t,1,[]))
            self.assertEqual(scan.call_count,3)
            self.assertEqual(scan.call_args_list[0],scan.call_args_list[1])
