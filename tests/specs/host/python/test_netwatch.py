import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from datetime import datetime

from radioprobe import netstore as store, netwatch as watch, radiolease


class NetworkTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = store.database(self.root)
        self.addCleanup(self.db.close)

    def test_history(self):
        p = self.root/"2020-01-01.csv"
        p.write_text("local_time,curl_exit,http\n2020-01-01T00:00:00Z,,\n")
        store.ingest(self.db,p.name,p)
        with p.open("a") as f:
            f.write("2020-01-01T01:00:30+0100,28,000\n")
        for _ in range(2):
            store.ingest(self.db,p.name,p)
        d = store.snapshot(self.db,1,1577836860)
        self.assertEqual(d["counts"]["skipped"],1)
        self.assertEqual(d["counts"]["attempted"],1)
        self.assertEqual(d["counts"]["failed"],1)
        self.assertNotIn(p.name,json.dumps(d))
        p.write_bytes(b"")
        with self.assertRaises(ValueError):
            store.ingest(self.db,p.name,p)

    def test_delivery(self):
        watch.save(self.root/"alerts.json",dict(last_seen=1))
        store.put(self.db,"host",10,dict(curl_exit="28",wan_loss_pct="100"))
        deliver = Mock(side_effect=[OSError(),None])
        for t in (20,30,81,100):
            watch.alerts(self.db,self.root,dict(key="fake"),watch.policy,deliver,datetime.fromtimestamp(t))
        self.assertEqual(deliver.call_count,2)
        self.assertEqual(json.loads((self.root/"alerts.json").read_text())["pending"],[])

    def test_options(self):
        options = dict(interval=60,alerts=True,probe=False)
        watch.set_options(self.root,options)
        for extra in (dict(interval=0),dict(probe=1),dict(port="other")):
            with self.assertRaises(ValueError):
                watch.set_options(self.root,options|extra)
        self.assertEqual(watch.settings(self.root),options)

    @unittest.skipUnless(os.name=="posix","POSIX leases")
    def test_radio(self):
        watch.save(self.root/"config.json",dict(port="fake"))
        with patch.dict(os.environ,RP_NETWORK_HOME=str(self.root)):
            with radiolease.ownership("fake"):
                self.assertTrue(radiolease.requested())
                with self.assertRaises(RuntimeError):
                    with radiolease.ownership("fake",True):
                        self.fail()
            with radiolease.ownership("fake",True):
                self.assertFalse(radiolease.requested())
