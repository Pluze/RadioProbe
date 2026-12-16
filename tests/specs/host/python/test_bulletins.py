"""Offline Bark reporter tests. No live credentials or delivery."""
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from radioprobe.bulletins import Bulletins, report_text, send, summary
from radioprobe.presence import History


class BulletinTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.history = History(Path(folder.name)/"db")
        self.worker = Bulletins(self.history)
        self.worker.path.touch(mode=0o600)
        self.worker.path.write_text("dummyKeyOnly")
        self.start = int(datetime(2026,1,4,12).timestamp())
        self.sample = dict(tag="012345abcdef",peaks_dbm=[-60]*8)

    def baseline(self):
        for offset in range(0,120,10):
            self.history.scan(self.start+offset,1,[])

    @patch("radioprobe.bulletins.send")
    def test_confirm_cooldown_and_label(self, push):
        self.baseline()
        for seconds, level in [(120,-59),(130,-72),(140,-62),(150,-65),(160,-62)]:
            self.history.scan(self.start+seconds,1,[dict(self.sample,peaks_dbm=[level]*8)])
            self.worker.tick(self.start+seconds)
            self.assertEqual(push.call_count,int(seconds==160))
        self.assertNotIn(self.sample["tag"],str(push.call_args))
        for offset in range(170,211,10):
            self.history.scan(self.start+offset,1,[self.sample,dict(self.sample,tag="fedcba123456")])
            self.worker.tick(self.start+offset)
        self.assertEqual(push.call_count,1)
        second = next(r for r in self.history.snapshot()["live"] if r["hits"]==5)
        self.history.edit(second["id"], "Synthetic")
        self.worker.tick(self.start+220)
        self.assertEqual(push.call_count,1)
        with self.history.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM candidates").fetchone()[0],0)
            self.assertEqual(db.execute("SELECT sum(confirmed) FROM highlights").fetchone()[0],2)

    @patch("radioprobe.bulletins.send")
    def test_schedule_and_restart(self, push):
        self.history.scan(self.start,1,[self.sample])
        monday = datetime(2026,1,5,8)
        t = int(monday.timestamp())
        self.worker.tick(t-1)
        push.assert_not_called()
        self.worker.tick(t)
        self.worker.tick(t+299)
        self.assertEqual(push.call_count,1)
        self.worker.tick(t+300)
        self.assertEqual(push.call_count,2)
        Bulletins(History(self.history.path)).tick(t+600)
        self.assertEqual(push.call_count,2)
        self.assertNotIn(self.sample["tag"],str(push.call_args_list))
        self.assertNotIn("dBm",str(push.call_args_list))
        self.history.clear()
        self.assertEqual(self.worker.snapshot()["today"]["tags"],0)

    @patch("radioprobe.bulletins.send")
    def test_failure_backoff_and_disable(self, push):
        self.history.scan(self.start,1,[self.sample])
        t = int(datetime(2026,1,5,8).timestamp())
        push.side_effect = TimeoutError("private details")
        self.worker.tick(t)
        self.worker.tick(t+59)
        self.assertEqual(push.call_count,1)
        self.assertNotIn("private",str(self.worker.snapshot()))
        push.side_effect = None
        self.worker.tick(t+60)
        self.worker.configure("weekly",False)
        self.worker.tick(t+300)
        self.assertEqual(push.call_count,2)

    def test_weekly_dedup_and_distribution(self):
        day = datetime.fromtimestamp(self.start).date()
        for offset in range(0,10):
            self.history.scan(self.start+offset*10,1,[self.sample])
        self.history.scan(self.start+86400,1,[self.sample,dict(self.sample,tag="aaaaaaaaaaaa")])
        with self.history.db() as db:
            r = summary(db,day,day+timedelta(days=2))
        self.assertEqual((r["tags"],r["days"],r["high"],r["peak"]),(2,2,1,2))
        self.assertNotIn(self.sample["tag"],str(report_text("weekly",r)))
        self.assertIn("1",report_text("weekly",r)[1])

    @patch("radioprobe.bulletins.HTTPSConnection")
    def test_endpoint_and_rejection(self, client):
        http = client.return_value
        http.getresponse.return_value.status = 200
        http.getresponse.return_value.read.return_value = b'{"code":400}'
        with self.assertRaises(RuntimeError):
            send(self.worker.path,"test","summary")
        self.assertEqual(http.request.call_args.args[:2],("POST","/push"))
        self.assertEqual(json.loads(http.request.call_args.args[2])["device_key"],"dummyKeyOnly")
        http.close.assert_called_once()

    def test_claims_are_opt_in_and_names_never_become_report_text(self):
        self.assertFalse(self.history.details_enabled())
        self.worker.configure("details", True)
        self.assertTrue(self.history.details_enabled())
        claim = dict(self.sample, company_id=76, appearance=192,
                     name_hex="Private words".encode().hex())
        self.history.scan(self.start,1,[self.sample],details=[claim])
        key = self.history.snapshot()["live"][0]["id"]
        self.history.edit(key,"Personal label")
        day = datetime.fromtimestamp(self.start).date()
        with self.history.db() as db:
            report = summary(db,day,day+timedelta(days=1))
            self.assertNotIn(claim["name_hex"],str(list(db.iterdump())))
        item, = report["profiles"]
        self.assertIn("Apple",item["title"])
        self.assertIn("\u624b\u8868",item["title"])
        text = str(report_text("daily",report))
        for private in ("Personal label","Private words",claim["tag"],key):
            self.assertNotIn(private,text)
        self.history.clear()
        with self.history.db() as db:
            for table in ("profiles","periods","transitions"):
                self.assertEqual(db.execute("SELECT count(*) FROM "+table).fetchone()[0],0)

    def test_recurring_times_need_three_distinct_days(self):
        first = datetime.fromtimestamp(self.start).date()
        for i in range(3):
            t = self.start+i*86400
            self.history.scan(t,1,[self.sample])
            for miss in (10,20,30):
                self.history.scan(t+miss,1,[])
            with self.history.db() as db:
                profile, = summary(db,first,first+timedelta(days=7))["profiles"]
                self.assertEqual("12 " in profile["pattern"],i==2)
                self.assertIn(str(i+1)+" ",profile["times"])
        self.assertIn("3 ",profile["pattern"])
        self.assertNotIn("Apple",profile["title"])
