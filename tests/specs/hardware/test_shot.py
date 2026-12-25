"""IQ10 wire fixtures, including partial groups and damaged transitions."""
import importlib.util
from pathlib import Path
import struct
import unittest
import zlib

path = Path(__file__).resolve().parents[3] / "hardware/xiao-esp32c6/capture/decode_shot.py"
spec = importlib.util.spec_from_file_location("decode_shot", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def packet(body):
    return body + struct.pack("<I", zlib.crc32(body))


class ShotTest(unittest.TestCase):
    def test_busy_trial_never_retries(self):
        from unittest.mock import Mock
        from radioprobe.iq10 import capture
        board = Mock()
        board.send.return_value = 1
        board.receive.return_value = dict(type="error", id=1)
        with self.assertRaises(ValueError):
            capture(board, dict(boot=123))
        board.send.assert_called_once_with("sdr.trial", boot=123, confirm="one-shot")
        board.stream.write.assert_not_called()

    def test_phase_slip(self):
        import numpy as np
        tone = 5000000
        for slip in (0, 1, -1):
            t = np.arange(160000)
            t[16000:] += slip
            x = 250 * np.exp(2j * np.pi * tone * t / 16000000)
            words = (np.rint(x.real).astype(int) & 1023) | ((np.rint(-x.imag).astype(int) & 1023) << 10)
            body = bytearray(struct.pack("<4sIIII", b"IQ10", 0, 10, 120000, 160080))
            pos = 0
            for n in [16000] + [16008]*8 + [15936]:
                body.extend(struct.pack("<I", n))
                for row in words[pos:pos+n].reshape(-1,8):
                    group = sum(int(v) << (20*j) for j,v in enumerate(row))
                    body.extend(group.to_bytes(20, "little"))
                pos += n
            report = module.phase_check(packet(body), tone)
            self.assertAlmostEqual(report["edge_rad"][0], slip*report["single_sample_rad"], places=3)
            self.assertLess(max(map(abs,report["edge_rad"][1:])), 0.001)

    def test_packet(self):
        expected = [(i * i * 65537) & 0xfffff for i in range(160000)]
        body = bytearray(struct.pack("<4sIIII", b"IQ10", 0, 10, 120000, 160080))
        pos = 0
        for n in [16009, 16007] * 4 + [16008, 15928]:
            body.extend(struct.pack("<I", n))
            for i in range(pos, pos+n, 8):
                group = sum(x << (20*j) for j, x in enumerate(expected[i:min(i+8,pos+n)]))
                body.extend(group.to_bytes(20, "little"))
            pos += n
        self.assertEqual(module.decode(packet(body)), expected)
        from unittest.mock import Mock, patch
        from radioprobe.iq10 import capture
        board = Mock()
        board.send.side_effect = [1, 2]
        board.receive.side_effect = [dict(type="result", id=1, restarting=True, mhz=2120),
            dict(type="result", id=2, boot=4, elf_sha256="same")]
        data = b"boot logs\n"+packet(body)+b"reset"
        board.stream.read.side_effect = [data[i:i+8192] for i in range(0,len(data),8192)]
        with patch("time.sleep"):
            raw, center = capture(board, dict(boot=3, elf_sha256="same"))
        self.assertEqual((raw, center), (packet(body), 2120))
        self.assertEqual(board.stream.open.call_count, 2)
        frozen = body.copy()
        frozen[24:40024] = bytes(40000)
        with self.assertRaises(ValueError):
            module.decode(packet(frozen))
        bad = packet(body)
        bad[401] ^= 1
        for damaged in (bad, packet(body[:-1]), packet(body+b"abcd")):
            with self.assertRaises(ValueError):
                module.decode(damaged)
        for offset, value in [(4, 1), (8, 9), (12, 163840), (16, 160000), (20, 15960)]:
            altered = body.copy()
            struct.pack_into("<I", altered, offset, value)
            with self.assertRaises(ValueError):
                module.decode(packet(altered))


if __name__ == "__main__":
    unittest.main()
