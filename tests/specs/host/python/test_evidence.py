"""Public class evidence only. All test packets are synthetic."""
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from radioprobe import categories, evidence, patterns
from radioprobe.bulletins import summary, report_text
from radioprobe.presence import History


TAG = "0123456789ab"


def facts(adv, rsp=""):
    row, = categories.compact([dict(tag=TAG,adv_hex=adv,rsp_hex=rsp)])
    return patterns.extract(row)


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = History(Path(folder.name)/"db")
        self.day = date(2026,6,12)
        self.t = int(datetime(2026,6,12,9).timestamp())

    def scan(self, offset, adv, bins):
        self.db.scan(self.t+offset, 7, [dict(tag=TAG,peaks_dbm=bins)],
                     details=categories.compact([dict(tag=TAG,adv_hex=adv)]))

    def report(self):
        with self.db.db() as db:
            return summary(db,self.day,self.day+timedelta(days=1))

    def test_matching_service_and_appearance(self):
        keyboard = facts("0319c103","03031218")
        self.assertEqual(evidence.resolve(keyboard)[1],"\u952e\u76d8")
        self.assertEqual(evidence.explain(keyboard)[0],"\u591a\u9879\u7ebf\u7d22\u543b\u5408")
        other = facts("0319c203","0416121800")
        self.assertNotEqual(evidence.resolve(other)[1],evidence.resolve(keyboard)[1])
        self.assertEqual(evidence.resolve(facts("03141218")),("","",""))
        self.assertFalse(facts("030312"))
        self.assertEqual(evidence.resolve(facts("04162cfe00"))[2],"service")
        self.assertEqual(evidence.resolve(facts("03194000","03031218"))[1],"\u624b\u673a")

    def test_complementary_scans_and_conflict(self):
        self.scan(0,"03ff4c00",[-42]*8)
        self.scan(10,"0319c000",[-42]*8)
        r = self.report()
        self.assertEqual(r["coverage"]["typed"],1)
        self.assertIn("Apple Watch",r["profiles"][0]["title"])
        self.scan(20,"03194000",[-42]*8)
        r = self.report()
        self.assertEqual(r["coverage"]["conflict"],1)
        self.assertNotIn("Apple Watch",report_text("daily",r)[1])
        self.assertNotIn("iPhone",report_text("daily",r)[1])

    def test_protocol_is_not_a_model(self):
        self.scan(0,"07ff4c001002abcd",[-77]*8)
        r = self.report()
        self.assertEqual(r["coverage"]["protocol"],1)
        self.assertEqual(r["coverage"]["typed"],0)
        self.assertNotIn("iPhone",report_text("daily",r)[1])
        self.assertEqual(evidence.resolve(facts("07ff4c001003abcd"))[2],"")
        self.assertEqual(evidence.resolve(facts("1aff4c000215"+"00"*21))[2],"protocol")

    def test_period_isolation_and_privacy(self):
        name = "Private keyboard".encode().hex()
        self.scan(0,"1109"+name,[-82]+[None]*7)
        self.scan(10,"03031218",[-82]*3+[None]*5)
        self.scan(86400,"0319c103",[-40]*8)
        r = self.report()
        self.assertEqual(r["coverage"]["capability"],1)
        self.assertEqual(r["coverage"]["typed"],0)
        self.assertEqual(r["profiles"][0]["reception"]["coverage"],25)
        with self.db.db() as db:
            serialized = str(list(db.iterdump()))
            for raw in (name,TAG,"Private keyboard"):
                self.assertNotIn(raw,serialized)
        self.db.clear()
        with self.db.db() as db:
            for table in ("radio_facts","reception"):
                self.assertFalse(db.execute("SELECT 1 FROM "+table).fetchone())
