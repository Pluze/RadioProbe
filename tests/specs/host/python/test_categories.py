"""Synthetic GAP samples and room-count changes through the production SQLite path."""
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from radioprobe.categories import compact, family
from radioprobe.presence import History
from radioprobe.bulletins import Bulletins
from radioprobe.patterns import claims


def signal(n, level=-50):
    return dict(tag=f"{n:012x}", peaks_dbm=[level]*8)


def detail(n, adv="", rsp=""):
    return dict(tag=f"{n:012x}", adv_hex=adv, rsp_hex=rsp)


class CategoryTests(unittest.TestCase):
    def test_apple_categories_require_evidence(self):
        rows = compact([detail(1,"03ff4c00"),detail(1,rsp="03194000"),
                        detail(2,"03ff4c000319c000"),detail(3,"03ff4c00"),
                        detail(4,"03ff4c00", "0b094d7920416972506f6473")])
        self.assertEqual([family(r)[0] for r in rows],["iPhone","Apple Watch","","AirPods"])
        self.assertNotIn("My AirPods",str(list(claims(rows,1))))
        self.assertEqual(family(dict(company_id=117,appearance=64)),("",""))
        self.assertEqual(family(dict(rows[3],appearance=64))[0],"?")

    def test_product_codes_and_truncation(self):
        for code,expected in (("0e20","AirPods Pro"),("1420","AirPods Pro 2"),
                              ("0a20","AirPods Max"),("ffff","")):
            data = "17ff4c00071201"+code+"00"*15
            self.assertEqual(family(compact([detail(1,data)])[0])[0],expected)
            self.assertEqual(family(compact([detail(1,data[:-2])])[0])[0],"")
            self.assertEqual(family(compact([detail(1,data.replace("0712","0719"))])[0])[0],"")
        for invalid in ("not hex","01ff","03ff4c00","05194000ff"):
            self.assertEqual(family(compact([detail(1,invalid)])[0])[0],"")

    def test_multiple_claims_conflict(self):
        rows = compact([detail(1,"03ff4c00"),detail(1,"03ff7500"),detail(1,"03194000")])
        self.assertEqual(family(rows[0])[0],"")


class QuietTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = History(Path(folder.name)/"local.sqlite3")
        self.worker = Bulletins(self.db)
        self.worker.path.touch(mode=0o600)
        self.t = int(datetime(2026,1,4,12).timestamp())
        for i in range(12):
            self.db.scan(self.t+i*10,1,[signal(1)])
        self.old = self.db.snapshot()["live"][0]["id"]
        self.db.edit(self.old, "Synthetic receiver", -59)

    @patch("radioprobe.bulletins.send")
    def test_replacement_then_real_increase(self, send):
        for i in range(12,15):
            self.db.scan(self.t+i*10,1,[signal(2)])
            self.worker.tick(self.t+i*10)
        send.assert_not_called()
        current, = self.db.snapshot()["live"]
        self.assertNotEqual(current["id"],self.old)
        self.assertEqual((current["label"],current["reference"]),("",None))
        with self.db.db() as db:
            self.assertEqual(db.execute("SELECT sum(suppressed) FROM quiet_counts").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT sum(confirmed) FROM highlights").fetchone()[0],0)
        for i in range(15,18):
            self.db.scan(self.t+i*10,1,[signal(2),signal(3)])
            self.worker.tick(self.t+i*10)
        send.assert_called_once()
        self.assertNotIn("Synthetic receiver",str(send.call_args))
        self.db.clear()
        with self.db.db() as db:
            self.assertFalse(db.execute("SELECT * FROM quiet_counts").fetchall())
            self.assertFalse(db.execute("SELECT * FROM strong_windows").fetchall())

    @patch("radioprobe.bulletins.send")
    def test_single_window_overlap(self, send):
        for i in range(12,16):
            self.db.scan(self.t+i*10,1,[signal(2)]+([signal(1)] if i==12 else []))
            self.worker.tick(self.t+i*10)
        send.assert_not_called()

    def test_two_tags_only_one_net_addition(self):
        for i in range(12,15):
            self.db.scan(self.t+i*10,1,[signal(2),signal(3)])
        with self.db.db() as db:
            self.assertEqual(db.execute("SELECT sum(confirmed) FROM highlights").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT sum(suppressed) FROM quiet_counts").fetchone()[0],1)

    def test_scan_to_report_product_names_and_privacy(self):
        rows = [signal(i) for i in (2,3,4)]
        ads = [detail(2,"03ff4c0003194000"),detail(3,"03ff4c000319c000"),
               detail(4,"17ff4c000712010e20"+"00"*15)]
        stamp = int(datetime.now().timestamp())
        self.db.scan(stamp,1,rows,details=compact(ads))
        live = self.db.snapshot()["live"]
        self.assertEqual({r["category"] for r in live},{"iPhone","Apple Watch","AirPods Pro"})
        text = [self.db.snapshot(r["id"])["analysis"][0]["title"] for r in live]
        for device in ("iPhone","Apple Watch","AirPods Pro"):
            self.assertIn(device,str(text))
        with self.db.db() as db:
            self.assertNotIn(ads[-1]["adv_hex"],str(list(db.iterdump())))

    def test_serial_to_sql_without_raw_storage(self):
        from radioprobe.recording import Studio
        monitor = Studio("synthetic",self.db.path.parent).monitor
        monitor.history = self.db
        self.worker.configure("details",True)
        info = dict(boot=22,elf_sha256="mock",capabilities=["ble.trend","ble.raw"])
        audio = detail(123,"17ff4c000712010e20"+"00"*15)
        def frames(row):
            return [{"type":"accepted"},row,{"type":"done","status":"complete","dropped":0}]
        def finish(delay):
            monitor.stop.set()
        with patch("radioprobe.presence.Device") as mock, patch.object(monitor.stop,"wait",finish):
            port = mock.return_value.__enter__.return_value
            port.run.side_effect = [[info],frames(audio),frames(signal(123)),[info]]
            monitor.run()
            self.assertEqual([c.args[0] for c in port.run.call_args_list],
                             ["system.info","ble.raw","ble.trend","system.info"])
        self.assertEqual(monitor.checked,1)
        self.assertFalse(monitor.error)
        with self.db.db() as db:
            self.assertEqual(db.execute("SELECT category FROM profiles WHERE evidence='pairing'").fetchone()[0],
                             "AirPods Pro")
            self.assertNotIn(audio["adv_hex"],str(list(db.iterdump())))
