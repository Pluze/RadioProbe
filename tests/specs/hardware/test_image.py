"""Regressions for USB teardown and incorrect application selection."""
import hashlib
import unittest

from check_image import check_image


def application(elf):
    data = bytearray(256)
    data[0] = 0xe9
    data[12] = 13
    data[23] = 1
    data[176:208] = hashlib.sha256(elf).digest()
    return data + hashlib.sha256(data).digest()


class ImageTests(unittest.TestCase):
    driver = b"usb_serial_jtag_driver_install\0"

    def test_driver(self):
        self.assertEqual(check_image(self.driver, application(self.driver)),
                         hashlib.sha256(self.driver).hexdigest())

    def test_teardown_and_missing_driver(self):
        for elf in (b"other", self.driver + b"_ZN5HWCDC3endEv",
                    self.driver + b"_ZN5HWCDC6deinitEPv"):
            with self.subTest(elf=elf), self.assertRaises(ValueError):
                check_image(elf, application(elf))

    def test_stale_and_corrupt(self):
        image = application(self.driver)
        with self.assertRaises(ValueError):
            check_image(self.driver + b"new", image)
        image[222] ^= 1
        with self.assertRaises(ValueError):
            check_image(self.driver, image)

    def test_update_checks_before_write(self):
        from pathlib import Path
        import subprocess
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import upload

        with TemporaryDirectory() as folder, patch.object(upload, "ROOT", Path(folder)):
            build = Path(folder, "artifacts/build")
            build.mkdir(parents=True)
            (build / "RadioProbe.ino.elf").write_bytes(self.driver)
            (build / "RadioProbe.ino.bin").write_bytes(application(self.driver))
            table = bytearray(3072)
            table[64:76] = bytes.fromhex("aa50 0010 00000100 00003000")
            (build / "RadioProbe.ino.partitions.bin").write_bytes(table)
            invalid = Path(folder,"wrong.bin")
            invalid.write_bytes(bytes(3072))
            with self.assertRaisesRegex(ValueError,"Unrecognized capture"):
                upload.upload("port","esptool",invalid)
            backups = Path(folder, "local/backups")
            backups.mkdir(parents=True)
            name = "original-001122334455.bin"
            backup = bytes(4194304)
            (backups / name).write_bytes(backup)
            manifest = backups / "original.sha256"
            manifest.write_text(f"bad  {name}")
            with patch.object(subprocess, "check_output") as probe, patch.object(subprocess, "run") as write:
                with self.assertRaisesRegex(ValueError, "backup"):
                    upload.upload("port", "esptool")
                probe.assert_not_called()
                manifest.write_text(f"{hashlib.sha256(backup).hexdigest()}  {name}")
                probe.return_value = "BASE MAC: 00:11:22:33:44:56"
                with self.assertRaisesRegex(ValueError, "identity"):
                    upload.upload("port", "esptool")
                probe.side_effect = subprocess.CalledProcessError(1, "verify-flash")
                with self.assertRaises(subprocess.CalledProcessError):
                    upload.upload("port", "esptool")
                write.assert_not_called()
                probe.side_effect = None
                probe.return_value = "BASE MAC: 00:11:22:33:44:55"
                upload.upload("port", "esptool")
                write.assert_called_once()
                self.assertEqual(write.call_args.args[0][-3:-1], ["write-flash", "0x10000"])

    def test_restart_requires_stable_sessions(self):
        from unittest.mock import patch
        import upload

        def reply(boot):
            return dict(id=1, type="result", protocol=1, elf_sha256="expected", boot=boot)

        with patch("radioprobe.Device") as device, patch("upload.time.sleep"):
            board = device.return_value.__enter__.return_value
            board.send.return_value = 1
            board.receive.side_effect = [TimeoutError(), reply(1), reply(1), reply(1)]
            upload.verify_restart("port", "expected")
            self.assertEqual(device.call_count, 4)
            board.receive.side_effect = [reply(1), reply(2)]
            with self.assertRaisesRegex(RuntimeError, "rebooted"):
                upload.verify_restart("port", "expected")
            board.receive.side_effect = [reply(1)]
            with self.assertRaisesRegex(RuntimeError, "Unexpected"):
                upload.verify_restart("port", "wrong")
