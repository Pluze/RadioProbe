import json
import unittest
from unittest.mock import patch

from radioprobe import Device



class ContractTests(unittest.TestCase):
    def test_open_network_requires_explicit_name(self):
        from radioprobe.cli import main
        with patch("radioprobe.cli.Device") as device, patch("sys.stderr"):
            for args in ([], ["--open-ssid", "\u7f51"*11], ["--open-ssid", "Lab", "--samples", "241"]):
                with patch("sys.argv", ["radioprobe", "--port", "test", "wifi.check", *args]):
                    with self.assertRaises(SystemExit):
                        main()
            device.assert_not_called()
            with patch("sys.argv", ["radioprobe", "--port", "test", "--open-ssid", "\u7f51", "wifi.check"]):
                self.assertEqual(main(), 0)
            device.return_value.__enter__.return_value.run.assert_called_once_with(
                "wifi.check", ssid_hex="\u7f51".encode().hex(), samples=10)


    def test_path_options(self):
        from radioprobe.cli import main
        args = ["radioprobe", "--port", "test", "--open-ssid", "Lab", "--probe-channel", "6"]
        with patch("radioprobe.cli.Device") as device, patch("sys.stderr"):
            with patch("sys.argv", args + ["wifi.check"]), self.assertRaises(SystemExit):
                main()
            device.assert_not_called()
            with patch("sys.argv", args + ["wifi.path"]):
                self.assertEqual(main(), 0)
            board = device.return_value.__enter__.return_value
            board.run.assert_called_once_with("wifi.path", ssid_hex="4c6162", samples=10, channel=6)
            with patch("sys.argv", args + ["--gateway", "wifi.compare"]), patch("radioprobe.cli.compare") as pair:
                self.assertEqual(main(), 0)
                pair.assert_called_once_with(board, "4c6162", 10, gateway=True, channel=6)

    def test_partial_frame_boot_noise_and_wifi_units(self):
        frames = [b"boot\n", b'{"id":1,"type":"acc', b'epted"}\n',
                  b'{"id":1,"type":"sample","seq":0,"channel":6,"rssi_dbm":-42,"t_ms":250}\n',
                  b'{"id":1,"type":"done","status":"complete"}\n']
        with patch("radioprobe.device.serial.Serial") as port, Device("test") as board:
            port.return_value.read_until.side_effect = frames
            output = list(board.run("wifi.scan"))
            request = json.loads(port.return_value.write.call_args.args[0])
        self.assertEqual(request, {"id": 1, "op": "wifi.scan"})
        self.assertEqual([f["type"] for f in output], ["accepted", "sample", "done"])
        self.assertEqual(output[1]["rssi_dbm"], -42)
        self.assertEqual(output[1]["t_ms"], 250)

    def test_busy_is_visible_to_caller(self):
        with patch("radioprobe.device.serial.Serial") as port, Device("test") as board:
            port.return_value.read_until.return_value = b'{"id":1,"type":"error","code":"busy"}\n'
            with self.assertRaisesRegex(RuntimeError, "busy"):
                list(board.run("ble.observe"))

    def test_cancelled_job_cannot_report_success(self):
        with patch("radioprobe.device.serial.Serial") as port, Device("test") as board:
            port.return_value.read_until.side_effect = [
                b'{"id":1,"type":"accepted"}\n',
                b'{"id":1,"type":"done","status":"cancelled"}\n',
            ]
            with self.assertRaisesRegex(RuntimeError, "cancelled"):
                list(board.run("ble.observe"))

    def test_oversized_payload_never_reaches_board(self):
        with patch("radioprobe.device.serial.Serial") as port, Device("test") as board:
            with self.assertRaises(ValueError):
                board.send("test", text="x" * 256)
            port.return_value.write.assert_not_called()

    def test_incompatible_firmware_blocks_session(self):
        with patch("radioprobe.device.serial.Serial") as port, Device("test") as board:
            port.return_value.read_until.return_value = b'{"id":1,"type":"result","protocol":2}\n'
            with self.assertRaisesRegex(RuntimeError, "protocol"):
                list(board.run("system.info"))

    def test_agent_survey_stops_after_failed_handshake(self):
        from radioprobe.cli import main
        with patch("radioprobe.device.serial.Serial") as port, patch("sys.stderr"), patch(
            "sys.argv", ["radioprobe", "--port", "test", "system.info", "wifi.scan"]
        ):
            port.return_value.read_until.return_value = b'{"id":1,"type":"result","protocol":2}\n'
            self.assertEqual(main(), 1)
            port.return_value.write.assert_called_once()

    def test_agent_example_respects_capabilities_and_releases_port(self):
        import io
        from radioprobe.cli import main
        output = io.StringIO()
        with patch("radioprobe.device.serial.Serial") as port, patch("sys.stderr"), patch(
            "sys.argv", ["radioprobe", "--port", "test", "system.info", "wifi.scan", "ble.observe"]
        ), patch("sys.stdout", output):
            port.return_value.read_until.side_effect = [
                b'{"id":1,"type":"result","protocol":1,"capabilities":["wifi.scan"]}\n',
                b'{"id":2,"type":"accepted"}\n',
                b'{"id":2,"type":"done","status":"complete"}\n',
            ]
            self.assertEqual(main(), 1)
            sent = [json.loads(call.args[0])["op"] for call in port.return_value.write.call_args_list]
            self.assertEqual(sent, ["system.info", "wifi.scan"])
            self.assertEqual(json.loads(output.getvalue().splitlines()[-1])["status"], "complete")
            port.return_value.close.assert_called_once()

    def test_absent_probe_returns_no_measurement(self):
        import io
        from serial import SerialException
        from radioprobe.cli import main
        output = io.StringIO()
        with patch("radioprobe.device.serial.Serial", side_effect=SerialException("unavailable")), patch(
            "sys.argv", ["radioprobe", "--port", "test", "system.info", "wifi.scan"]
        ), patch("sys.stdout", output), patch("sys.stderr") as errors:
            self.assertEqual(main(), 1)
            self.assertEqual(output.getvalue(), "")
            self.assertTrue(errors.write.called)

    def test_ble_name_is_one_json_record(self):
        import io
        from radioprobe.cli import main
        output = io.StringIO()
        with patch("radioprobe.device.serial.Serial") as port, patch(
            "sys.argv", ["radioprobe", "--port", "test", "ble.scan"]
        ), patch("sys.stdout", output):
            port.return_value.read_until.side_effect = [
                b'{"id":1,"type":"accepted"}\n',
                b'{"id":1,"type":"sample","seq":0,"name_hex":"410a22ff"}\n',
                b'{"id":1,"type":"done","status":"complete"}\n',
            ]
            self.assertEqual(main(), 0)
        lines = output.getvalue().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertEqual(json.loads(lines[1])["name"], 'A\n"\ufffd')

    def test_all_ad_structures_and_truncation(self):
        from radioprobe.advertising import decode_ad
        fields = decode_ad("050308181f180308616203ffbb03020af80416e3fd01")
        self.assertEqual(fields[0]["uuids"], ["1808", "181f"])
        self.assertEqual(fields[1]["name"], "ab")
        self.assertEqual(fields[2]["company_id"], 955)
        self.assertEqual(fields[3]["tx_dbm"], -8)
        self.assertEqual(fields[4]["service_uuid"], "fde3")
        self.assertTrue(decode_ad("090944")[0]["malformed"])
        self.assertTrue(decode_ad("0203aa")[0]["malformed"])
        self.assertEqual(decode_ad("00"), [])
        self.assertEqual(decode_ad("1107" + bytes(range(16)).hex())[0]["uuids"],
                         ["0f0e0d0c-0b0a-0908-0706-050403020100"])
        with self.assertRaises(ValueError):
            decode_ad("ab" * 32)

    def test_extended_payload_boundaries(self):
        from radioprobe.advertising import decode_ad
        data = "1eff" + "00"*29 + "03031f18"
        with self.assertRaises(ValueError):
            decode_ad(data)
        self.assertEqual(decode_ad(data, extended=True)[1]["uuids"], ["181f"])
        with self.assertRaises(ValueError):
            decode_ad("00"*252, extended=True)

    def test_gatt_requires_explicit_target(self):
        from radioprobe.cli import main
        with patch("radioprobe.device.serial.Serial") as port, patch("sys.stderr"), patch(
            "sys.argv", ["radioprobe", "--port", "test", "gatt.read"]
        ):
            with self.assertRaises(SystemExit):
                main()
            port.assert_not_called()
        with patch("radioprobe.device.serial.Serial") as port, Device("test") as board:
            port.return_value.read_until.side_effect = [
                b'{"id":1,"type":"accepted"}\n',
                b'{"id":1,"type":"sample","seq":0,"value_hex":"4142","profile":"model","tag":"110022334455"}\n',
                b'{"id":1,"type":"done","status":"complete"}\n'
            ]
            list(board.run("gatt.read", tag="110022334455", profile="model"))
            self.assertEqual(json.loads(port.return_value.write.call_args.args[0]),
                             dict(op="gatt.read", id=1, tag="110022334455", profile="model"))


class StudioTests(unittest.TestCase):
    def test_signal_windows(self):
        import math
        from radioprobe.signals import periodicity, proximity, ChannelState
        t = [i*87+(i%5)*7 for i in range(320)]
        result = periodicity([(x, -70+15*math.sin(2*math.pi*x/1300)) for x in t])
        self.assertAlmostEqual(result["seconds"], 1.3, delta=.03)
        self.assertGreater(result["score"], .9)
        self.assertIn("reason", periodicity([(x, -60) for x in t]))
        self.assertEqual(proximity([-75]*4+[-60]*4)["direction"], "stronger")
        self.assertIsNone(proximity([-60]*5+[None]*3)["level"])
        csi = ChannelState()
        for i in range(8):
            r = csi.measure(dict(channel=1, frames=10, rms=[i+1]*8, t_ms=i*800))
        self.assertEqual(r["state"], "steady")
        self.assertEqual(csi.measure(dict(channel=6,frames=8,rms=[2]*8,t_ms=6100))["state"], "waiting")
        self.assertEqual(csi.measure(dict(channel=1,frames=8,rms=[30]+[1]*7,t_ms=6400))["state"], "change")
        self.assertEqual(csi.measure(dict(channel=1,frames=0,rms=[None]*8,t_ms=7200))["state"], "sparse")

    def test_clip_context(self):
        from radioprobe.signals import Trigger
        trigger = Trigger(-50)
        for i in range(21):
            row = trigger.push(dict(ms=i*90,power_dbm=[-95]*15+[{10:-50,13:-33}.get(i,-90)]))
        self.assertEqual((row["peak"],row["channel"],row["pre"],row["post"]),(-33,26,10,10))
        self.assertEqual(len(row["rows"]),21)
        trigger.push(dict(ms=2400,power_dbm=[-44]*16))
        end = trigger.finish()
        self.assertEqual((end["pre"],end["post"]), (0,0))
        self.assertIsNone(trigger.finish())

    def test_studio_rejects_other_modes_and_paths(self):
        from tempfile import TemporaryDirectory
        from radioprobe.studio import Studio
        with TemporaryDirectory() as tmp:
            studio = Studio("unused",tmp)
            for modes in ([],["sensor.start"],["gatt.read"],["rf.energy"]*2):
                with self.assertRaises(ValueError):
                    studio.start(modes)
            with self.assertRaises(ValueError):
                studio.read("../any",0)
            studio.status = "running"
            with self.assertRaises(ValueError):
                studio.start(["rf.energy"])
