"""C6 receiver contract with independently encoded samples and failure paths."""
from unittest import TestCase
from unittest.mock import patch
import zlib

import numpy as np

from radioprobe.sdr import Burst, Receiver, replay, settings, unpack, utc
from radioprobe.sdr_lab import demo


class FakeUSB:
    def __init__(self):
        self.is_open = False
        self.commands = []
        self.buf = bytearray()
        self.bad = False
        self.info = b"C6SDR 6 burst 16380"

    def open(self):
        self.is_open = True

    def close(self):
        self.is_open = False

    def reset_input_buffer(self):
        self.buf.clear()

    def write(self, raw):
        cmd = raw.strip()
        self.commands.append(cmd)
        if cmd.startswith(b"SYNC "):
            self.buf.extend(b"boot\n"+raw)
        elif cmd==b"INFO":
            self.buf.extend(self.info+b"\n")
        elif cmd==b"TRANSPORT?":
            self.buf.extend(b"TRANSPORT USB 0\n")
        elif cmd==b"LIMITS?":
            self.buf.extend(b'LIMITS {"bits":[8,10],"rates":[16000000,40000000,80000000]}\n')
        elif cmd.startswith(b"CAP"):
            # Positive quarter-rate complex tone, encoded with the wire Q sign.
            bits = int(cmd[3:5])//2
            axis = 1 << (bits-2)
            fields = [axis,0,0,-axis,-axis,0,0,axis]
            word = sum((v % (1<<bits)) << (j*bits) for j,v in enumerate(fields))
            packet = word.to_bytes(bits,"little")*256
            crc = zlib.crc32(packet) ^ int(self.bad)
            self.buf.extend(f"DATA 1024 {crc:08x} 90\n".encode()+packet)
        else:
            self.buf.extend(b"OK\n")
        return len(raw)

    def read(self, n):
        n = min(n, 37)
        part = self.buf[:n]
        del self.buf[:n]
        return bytes(part)

    def read_until(self, sep, size):
        return self.read(min(size,self.buf.index(10)+1))


class SDRTests(TestCase):
    def setUp(self):
        mock = patch("radioprobe.sdr.serial.Serial",return_value=FakeUSB())
        mock.start()
        self.addCleanup(mock.stop)
        self.rx = Receiver("test")
        self.addCleanup(self.rx.close)

    @patch("radioprobe.sdr.time.sleep")
    def test_capture_and_export(self,_):
        for bits in (8,10):
            for rate,code in [(16,6),(40,1),(80,0)]:
                b = self.rx.capture(2442,rate,1024,bits)
                self.assertEqual(self.rx.stream.commands[-1],f"CAP{bits*2} 1024 {code}".encode())
                self.assertEqual(b.spectrum()["peak"],2442+rate/4)
                self.assertAlmostEqual(b.spectrum()["level"],-6.02,places=2)
                restored = replay(b.archive())
                np.testing.assert_array_equal(b.iq,restored.iq)
                self.assertEqual(restored.source,"C6SDR")
        self.rx.close()
        self.assertEqual(self.rx.stream.commands[-1],b"RELEASE")

    @patch("radioprobe.sdr.time.sleep")
    def test_wrong_firmware_and_crc_reconnect(self,_):
        stream = self.rx.stream
        stream.info = b"other"
        with self.assertRaises(ValueError):
            self.rx.capture(2442,16,1024,8)
        self.assertFalse(stream.is_open)
        self.assertFalse(any(c.startswith(b"FREQ") for c in stream.commands))
        stream.info = b"C6SDR 6 burst 16380"
        stream.bad = True
        with self.assertRaisesRegex(ValueError,"corrupt"):
            self.rx.capture(2442,16,1024,8)
        self.assertFalse(stream.is_open)
        stream.bad = False
        self.assertEqual(self.rx.capture(2442,16,1024,8).spectrum()["peak"],2446)

    @patch("radioprobe.sdr.time.sleep")
    def test_standalone_wide_only(self, _):
        from radioprobe.sdr import unified_capture
        for f in (1960, 2150, 2670):
            b = self.rx.capture(f, 16, 1024, 10)
            self.assertEqual(replay(b.archive()).mhz, f)
            with self.assertRaises(ValueError):
                unified_capture(None, f, 16, 1024, 10)
        for f in (1959, 2671, 2150.5):
            with self.assertRaises(ValueError):
                self.rx.capture(f, 16, 1024, 10)

    def test_bounds(self):
        self.assertEqual(unpack(bytes([128,128]),8)[0],-1+1j)
        for cfg in [(2399,16,1024,8),(2442,20,1024,8),(2442,40,16384,8),(2442,40,1024,True)]:
            with self.assertRaises(ValueError):
                settings(*cfg)
        with self.assertRaises(ValueError):
            replay(bytes(160001))
        for size in (1024,16380):
            data = demo(2442,40,size,10)
            self.assertEqual(replay(data.archive()).source,"Synthetic")
            self.assertAlmostEqual(data.spectrum()["peak"],2437,delta=40/size)
            self.assertLessEqual(len(data.spectrum()["bins"]),1024)


class PlaygroundTests(TestCase):
    def test_loopback(self):
        from radioprobe.playground import simulate
        for modulation in ("OOK","BPSK","QPSK","16QAM","2FSK","AM","FM","Tone","Chirp"):
            burst,link = simulate(2442,40,4096,10,modulation,60,1000,"Hello")
            self.assertEqual(burst.source,"Synthetic")
            if modulation in ("OOK","BPSK","QPSK","16QAM","2FSK"):
                self.assertEqual(link["errors"],0)
                self.assertEqual(link["message"],"Hello")
            self.assertEqual(len(burst.spectrum()["bins"]),1024)
        with self.assertRaises(ValueError):
            simulate(2442,40,1024,10,"BPSK",20,0,"x"*32)

    def test_protocol_one_chunks(self):
        from radioprobe.sdr import unified_capture
        from unittest.mock import Mock
        board = Mock()
        rows = []
        for i in range(0,1024,112):
            data = ((256 | (768<<10)).to_bytes(3,"little"))*min(112,1024-i)
            rows.append(dict(type="sample",offset=i,count=1024,mhz=2442,rate=16,
                             iq=data.hex(),crc=zlib.crc32(data)))
        board.run.return_value = rows+[dict(type="done",status="complete")]
        b = unified_capture(board,2442,16,1024,10)
        self.assertTrue(np.all(b.iq==.5+.5j))
        self.assertEqual(replay(b.archive()).source,"RadioProbe")
        for key in ("crc","offset","rate","count"):
            rows[-1][key]+=1
            with self.assertRaises(ValueError):
                unified_capture(board,2442,16,1024,10)
            rows[-1][key]-=1
        board.run.return_value=rows
        with self.assertRaises(ValueError):
            unified_capture(board,2442,16,1024,10)

    def test_health_fields_are_optional_and_scoped(self):
        from tempfile import TemporaryDirectory
        from radioprobe.recording import Studio
        from radioprobe.playground import transact
        with TemporaryDirectory() as folder, patch("radioprobe.Device") as device:
            studio = Studio("offline", folder)
            board = device.return_value.__enter__.return_value
            info = dict(firmware="0.1", boot=1, capabilities=[], die_c=None)
            for extra in ({}, dict(free_heap_bytes=49152, largest_block_bytes=32768, min_heap_bytes=0)):
                board.run.return_value = [dict(info, **extra, unrelated=42)]
                self.assertEqual(transact(studio, "system.info", ()), dict(info, **extra))
                self.assertFalse(studio.radio)

    def test_ownership_released_after_failure(self):
        from tempfile import TemporaryDirectory
        from radioprobe.recording import Studio
        from radioprobe.playground import transact
        with TemporaryDirectory() as folder, patch("radioprobe.Device") as device:
            studio = Studio("offline",folder)
            studio.monitor.active = True
            with self.assertRaises(ValueError):
                transact(studio,"sensor.burst",())
            device.assert_not_called()
            studio.monitor.active = False
            device.side_effect = OSError("test")
            with self.assertRaises(OSError):
                transact(studio,"sensor.burst",())
            self.assertFalse(studio.radio)


class QualityTests(TestCase):
    def burst(self, samples, bits=10, rate=16):
        return Burst(2437, rate, bits, np.asarray(samples, dtype="<c8"), "Synthetic", utc())

    def test_known_complex_tone_and_replay(self):
        for rate in (16, 40, 80):
            for n in (1024, 4096, 16380):
                tone = np.resize(np.array([.5, .5j, -.5, -.5j]), n)
                burst = self.burst(tone+.125, rate=rate)
                q = burst.spectrum()["quality"]
                self.assertFalse(q["flat"])
                self.assertEqual(q["near_full_scale"], 0)
                self.assertAlmostEqual(q["ac_rms_dbfs"], -6.02, places=2)
                self.assertAlmostEqual(q["dc_dbfs"], -18.06, places=2)
                self.assertAlmostEqual(q["crest_db"], 0, places=2)
                # A bin-centered Hann tone concentrates in three full FFT bins.
                self.assertAlmostEqual(q["span99_khz"], 3*rate*1000/n, delta=.001)
                self.assertEqual(replay(burst.archive()).spectrum()["quality"], q)

    def test_constant_and_rail_counts(self):
        for bits in (8, 10):
            for level in (0, .125, 1j):
                report = self.burst(np.full(1024, level), bits).spectrum()
                q = report["quality"]
                self.assertEqual(q["flat"], ["I", "Q"])
                self.assertIsNone(report["peak"])
                for k in ("ac_rms_dbfs", "crest_db", "span99_khz"):
                    self.assertIsNone(q[k])
            scale = 1 << (bits-1)
            iq = np.zeros(1024, dtype=np.complex64)
            iq[:4] = [-1, 1-1/scale, 1-2/scale, -1+1/scale]
            q = self.burst(iq, bits).spectrum()["quality"]
            self.assertEqual((q["near_full_scale"], q["flat"]), (3, ["Q"]))
            iq[0] += 1j
            self.assertEqual(self.burst(iq, bits).spectrum()["quality"]["near_full_scale"], 3)

    def test_individual_component_bounds_and_ring_source(self):
        for value in (1.01, -1.01j, float("nan")):
            with self.assertRaises(ValueError):
                replay(self.burst(np.full(1024, value)).archive())
        burst = self.burst(np.full(1024, -1+1j))
        np.testing.assert_equal(replay(burst.archive()).iq, burst.iq)
        burst.ring = dict(ring_us=120000, probes=2, stalls=0, cursor=1, frozen=True)
        with self.assertRaises(ValueError):
            replay(burst.archive())


class RollingTests(TestCase):
    def test_freeze_telemetry_and_replay(self):
        from radioprobe.sdr import unified_capture
        from unittest.mock import Mock
        board = Mock()
        rows = []
        for off in range(0,1024,96):
            data = bytes(3*min(96,1024-off))
            rows.append(dict(type="sample",offset=off,count=1024,mhz=2437,rate=40,
                             iq=data.hex(),crc=zlib.crc32(data)))
        rows[0].update(ring_us=200001,probes=100,stalls=0,cursor=802,frozen=True)
        board.run.return_value = rows+[dict(type="done",status="complete")]
        b = unified_capture(board,2437,40,1024,10,2000)
        self.assertTrue(b.ring["frozen"])
        self.assertEqual(b.ring,replay(b.archive()).ring)
        rows[0]["offset"] = False
        with self.assertRaises(ValueError):
            unified_capture(board,2437,40,1024,10,2000)
        rows[0]["offset"] = 0
        rows[0]["stalls"]=100
        with self.assertRaises(ValueError):
            unified_capture(board,2437,40,1024,10,2000)
        with self.assertRaises(ValueError):
            unified_capture(board,2437,40,16380,10,2000)

    def test_estimator_timestamps_and_loss(self):
        from radioprobe.sdr import integrated_stream
        from unittest.mock import Mock
        board = Mock()
        samples = np.array([[t*250,t,-t] for t in range(1,401)],dtype="<i4")
        samples[13,0]+=180
        rows = []
        for off in range(0,400,24):
            data = samples[off:off+24].tobytes()
            rows.append(dict(type="sample",offset=off,mhz=2442,period_us=250,
                             crc=zlib.crc32(data),samples=data.hex()))
        board.run.return_value = rows+[dict(type="done",status="complete")]
        report = integrated_stream(board,2442,100)
        self.assertEqual(report["rate"],4000)
        self.assertEqual(report["irregular"],2)
        self.assertEqual(report["regular_count"],398)
        self.assertEqual(report["longest_regular"],385)
        self.assertEqual(report["saturated"],1)
        self.assertEqual(report["rows"][-1],[100000,400,-400])
        rows[2]["crc"]+=1
        with self.assertRaises(ValueError):
            integrated_stream(board,2442,100)
        board.run.return_value = rows[1:]+[dict(type="done",status="complete")]
        with self.assertRaises(ValueError):
            integrated_stream(board,2442,100)

    def test_bad_clock_or_constant_estimator(self):
        from radioprobe.sdr import integrated_stream
        from unittest.mock import Mock
        for first, last, constant in [(-1, 100000, False), (250, 2100001, False), (250, 100000, True)]:
            samples = np.zeros((400, 3), dtype="<i4")
            samples[:, 0] = np.arange(1, 401)*250
            samples[0, 0], samples[-1, 0] = first, last
            if not constant:
                samples[:, 1] = np.arange(400)
            rows = []
            for offset in range(0, 400, 24):
                packet = samples[offset:offset+24].tobytes()
                rows.append(dict(type="sample", offset=offset, mhz=2442, period_us=250,
                                 crc=zlib.crc32(packet), samples=packet.hex()))
            board = Mock()
            board.run.return_value = rows + [dict(type="done",status="complete")]
            with self.assertRaisesRegex(ValueError, "timestamps|constant"):
                integrated_stream(board, 2442, 100)

    def test_missing_archive_member(self):
        from io import BytesIO
        import tarfile
        data = BytesIO()
        with tarfile.open(fileobj=data, mode="w"):
            pass
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            replay(data.getvalue())

    def test_browser_dsp_reference(self):
        """Compare the browser filter and spectrum against independent NumPy results."""
        import json
        from pathlib import Path
        import shutil
        import subprocess
        if not shutil.which("node"):
            self.skipTest("Node unavailable for browser DSP regression")
        source = (Path(__file__).resolve().parents[4] / "host/python/src/radioprobe/sdr.js").read_text()
        core = source[source.index("function readBurst("):source.index("let dspResult")]
        core += source[source.index("function removeMean("):source.index("let stopSurvey")]
        script = """
        dspChecks();
        const pattern=prefixReference(80);
        if(prefixScan(pattern,16)!==null||prefixScan(pattern.slice(0,1024),80)!==null||
           !prefixScan(pattern,80)[0].hit)throw Error("prefix rate or length");
        const rows=Array.from({length:100},(_,k)=>[(k+1)*250,k%2?250:-250,k>=30&&k<38?4000:0]);
        rows[33][0]+=50;
        const result=streamEvents(rows,9);
        if(result.excluded!==2||result.active!==1500||result.events.length!==2)
            throw Error("event bridged rejected samples");
        const y=channelize(tone(1024,-31250,250000),250000,-25000,4);
        const s=channelSpectrum(y,62500);
        let rejected=0;
        for(const row of ["NaN,0","1,","1,2","1,2,3"]){
            try{parseIQ("0,0\\n".repeat(255)+row);}catch(e){rejected++;}
        }
        console.log(JSON.stringify([y,s.power,rejected]));
        """
        result = subprocess.run(["node"], input=core+script, capture_output=True,
                                check=True, timeout=10, text=True)
        pairs, spectrum, errors = json.loads(result.stdout)
        self.assertEqual(errors, 4)
        x = .75*np.exp(-2j*np.pi*np.arange(1024)*6250/250000)
        h = np.hanning(65)*np.sinc(np.arange(-32,33)*.2)
        y = np.convolve(x, h/h.sum(), mode="valid")[::4]
        np.testing.assert_allclose(np.array(pairs) @ [1,1j], y, atol=1e-10)
        window = np.hanning(len(y))
        power = abs(np.fft.fftshift(np.fft.fft(y*window, 256))/window.sum())**2
        np.testing.assert_allclose(spectrum, power, atol=1e-11)


class CompactReceiverTests(TestCase):
    def test_dense_pair_roundtrip_and_failure(self):
        from radioprobe.sdr import unified_capture
        from unittest.mock import Mock
        board = Mock()
        words = [(i | ((1023-i)<<10)) for i in range(1024)]
        payload = b''.join((x | y<<20).to_bytes(5,'little')
                           for x,y in zip(words[::2],words[1::2]))
        frames = []
        for off in range(0,1024,128):
            part = payload[off*5//2:off*5//2+320]
            frames.append(dict(type="sample",offset=off,count=1024,mhz=2437,rate=40,
                               iq=part.hex(),crc=zlib.crc32(part),pair20=True))
        board.run.return_value = frames+[dict(type="done",status="complete")]
        for bits in (10,8):
            burst = unified_capture(board,2437,40,1024,bits,pair20=True)
            def lane(v):
                return ((v if v<512 else v-1024)>>(10-bits))/(1<<(bits-1))
            np.testing.assert_array_equal(burst.iq,[lane(i)-1j*lane(1023-i) for i in range(1024)])
        frames[-1]["crc"] ^= 1
        with self.assertRaises(ValueError):
            unified_capture(board,2437,40,1024,10,pair20=True)
        frames[-1]["crc"] ^= 1
        frames[1]["pair20"] = False
        with self.assertRaises(ValueError):
            unified_capture(board,2437,40,1024,10,pair20=True)

    def test_sub_bin_tone_and_rejection(self):
        def estimate(iq):
            return Burst(2437,40,10,iq,"test",utc()).spectrum()["quality"]["tone"]
        t = np.arange(4096)/40e6
        for freq in (-2345678, 1456789):
            tone = .4*np.exp(2j*np.pi*t*freq)
            self.assertAlmostEqual(estimate(tone)["offset_hz"],freq,delta=1)
        self.assertIsNone(estimate(tone+np.conj(tone)*.8))
        self.assertIsNone(estimate(np.zeros_like(tone)))
        self.assertIsNone(estimate(np.random.default_rng(41).normal(0,.1,len(t))+.1j))


class LTEDownlinkTests(TestCase):
    def test_normal_cp_reference(self):
        # Independent direct DFT reference. PCI 0 gives m0=0, m1=1.
        from radioprobe.lte import inspect, FS
        from scipy.signal import resample_poly
        def seq(taps):
            reg = 16
            chips = []
            for _ in range(31):
                chips.append(1-2*(reg & 1))
                reg = (reg>>1) | (((reg&taps).bit_count() & 1)<<4)
            return np.array(chips)
        s, c, z = seq(5), seq(9), seq(23)
        secondary = np.column_stack((s*c, np.roll(s,-1)*np.roll(c,-3)*z)).ravel()
        k = np.arange(62)
        product = np.where(k<31,k*(k+1),(k+1)*(k+2))
        primary = np.exp(-1j*np.pi*25*product/63)
        basis = np.exp(2j*np.pi*np.outer(np.arange(128),
                         np.r_[np.arange(-31,0),np.arange(1,32)])/128)
        x = np.zeros(900,complex)
        x[100:228] = np.sum(basis*secondary,axis=1)/64
        x[237:365] = np.sum(basis*primary,axis=1)/64
        for rate in (FS, 16000000):
            y = x.copy() if rate==FS else resample_poly(x,25,3)
            offset = 0 if rate==FS else 1500000
            y *= np.exp(2j*np.pi*(offset-12800)*np.arange(len(y))/rate)
            r = inspect(y,rate,offset)
            self.assertEqual((r["pci"],r["duplex"],r["sample"]),(0,"FDD",237))
            self.assertAlmostEqual(r["residual_hz"],-12800,delta=100)
            self.assertFalse(r["repeated"])

    def test_full_rate_frame(self):
        from scipy.signal import resample_poly
        from radioprobe.lte import inspect, example
        x = resample_poly(np.pad(example(), (0, 7680)), 25, 3)
        self.assertEqual(len(x), 160000)
        hit = inspect(x, 16000000)
        self.assertEqual((hit["pci"], hit["repeated"]), (137, True))
        with self.assertRaises(ValueError):
            inspect(np.pad(x, (0, 1)), 16000000)

    def test_both_halves_and_rejections(self):
        from radioprobe.lte import inspect, example
        x = example()
        found = inspect(x)
        self.assertEqual((found["pci"],found["duplex"],found["repeated"]),(137,"TDD",True))
        self.assertEqual(inspect(x[900:1028])["status"],"pss_only")
        self.assertEqual(inspect(x[9700:])["sss_subframe"],5)
        self.assertEqual(inspect(np.zeros(1024),40000000)["status"],"too_short")
        self.assertEqual(inspect(np.zeros(1024))["status"],"no_sync")
        self.assertEqual(inspect(np.random.default_rng(3).normal(size=19200))["status"],"no_sync")
        for invalid in (np.full(128,np.nan), np.zeros(20001), np.zeros(5)):
            with self.assertRaises(ValueError):
                inspect(invalid)
        with self.assertRaises(ValueError):
            inspect(x,offset_hz=950000)

    def test_short_fdd_needs_pilots(self):
        from radioprobe.lte import _codes, _symbol, inspect
        from radioprobe.broadcast import pilots
        x = np.zeros(1900, complex)
        p, s = _codes(1)
        x[:100] = _symbol(s[13])[-100:]
        x[109:237] = _symbol(p)
        self.assertEqual(inspect(x)["status"], "pss_only")
        for l in (0, 4):
            k, ref = pilots(40, 1, l)
            grid = np.zeros(128, complex)
            grid[np.r_[-36:0, 1:37][k]] = ref
            t = 247+137*l
            x[t:t+128] = np.fft.ifft(grid, norm="ortho")
        result = inspect(x)
        self.assertEqual((result["pci"], result["sss_samples"]), (40, 96))
        self.assertEqual(result["crs"]["status"], "consistent")
        self.assertEqual(result["pbch"]["status"], "unverified")

    def test_pbch_known_payload(self):
        from binascii import crc_hqx
        from radioprobe.broadcast import decode, gold, pilots
        # Independent forward encoder for a 50 RB MIB and SFN high byte 37.
        payload = ((3 << 21) | (37 << 10)).to_bytes(3, "big")
        for ports in (1, 2, 4):
            check = crc_hqx(payload, 0) ^ {1: 0, 2: 65535, 4: 0x5555}[ports]
            bits = np.unpackbits(np.frombuffer(payload+check.to_bytes(2, "big"), dtype="u1"))
            order = [1,17,9,25,5,21,13,29,3,19,11,27,7,23,15,31,
                     0,16,8,24,4,20,12,28,2,18,10,26,6,22,14,30]
            encoded = []
            for poly in (0o133, 0o171, 0o165):
                stream = [sum(int(bits[i-j])*int(tap) for j,tap in
                              enumerate(format(poly, "07b"))) % 2 for i in range(40)]
                encoded.extend(stream[c+r-24] for c in order for r in (0,32) if c+r >= 24)
            chips = (1-2*np.tile(encoded, 4))*gold(7, 480, 960)
            z = (chips[::2]+1j*chips[1::2])/np.sqrt(2)
            grid = np.zeros((4, 72), complex)
            gains = [1, 2j, -1j, .75]
            for port in range(ports):
                k, ref = pilots(7, 1, port//2, port)
                grid[port//2, k] = ref*gains[port]
            if ports > 1:
                for i in range(0, len(z), 2):
                    a, b = (0, 1) if ports == 2 else ((0, 2) if i%4 == 0 else (1, 3))
                    v, w = z[i:i+2]
                    z[i] = gains[a]*v-gains[b]*w.conjugate()
                    z[i+1] = gains[a]*w+gains[b]*v.conjugate()
            grid[0:2, np.arange(72)%3 != 1] = z[:96].reshape(2,48)
            grid[2:] = z[96:].reshape(2,72)
            self.assertEqual(decode(grid, 7), dict(status="crc_ok", ports=ports, rb=50, sfn=150))
            if ports == 1:
                from radioprobe.lte import inspect, _codes, _symbol
                x = np.zeros(19200, complex)
                bins = np.r_[-36:0, 1:37]
                for i, row in enumerate(grid):
                    spectrum = np.zeros(128, complex)
                    spectrum[bins] = row
                    t = 1000+138+137*i
                    x[t:t+128] = np.fft.ifft(spectrum, norm="ortho")
                primary, secondary = _codes(1)
                x[10600:10728] = _symbol(primary)
                x[10463:10591] = _symbol(secondary[168+2])
                for slot, i in ((0,0),(0,4),(1,4),(2,0),(2,4),(10,0),(10,4),(11,0),(11,4),(12,0),(12,4)):
                    k, ref = pilots(7, slot, i)
                    spectrum = np.zeros(128, complex)
                    spectrum[bins[k]] = ref
                    t = 178+960*slot+137*i
                    x[t:t+128] = np.fft.ifft(spectrum, norm="ortho")
                hit = inspect(x)
                self.assertFalse(hit["repeated"])
                self.assertEqual(hit["verified_mib"]["start_1920k"], 168)
                self.assertEqual(hit["verified_mib"]["pbch"]["sfn"], 150)
                x[:3000] = 0
                self.assertNotIn("verified_mib", inspect(x))
            grid[2:] = 0
            grid[:2, np.arange(72)%3 != 1] = 0
            self.assertEqual(decode(grid, 7)["status"], "unverified")


class DualCaptureTests(TestCase):
    def test_boundary_and_replay(self):
        from radioprobe.sdr import unified_capture, DUAL
        from unittest.mock import Mock
        board = Mock()
        payload = (1 | (511<<10) | (512<<20) | (1023<<30)).to_bytes(5, "little")*64
        frames = [dict(type="sample", offset=i, count=DUAL, mhz=2150, rate=16,
                       iq=payload.hex(), crc=zlib.crc32(payload), pair20=True)
                  for i in range(0, DUAL, 128)]
        frames[0].update(start_index=3000, next_index=1116, handoff=14500)
        board.run.return_value = frames+[dict(type="done",status="complete")]
        def receive():
            return unified_capture(board,2150,16,DUAL,10,pair20=True,wide=True)
        b = receive()
        self.assertEqual(b.banks["handoff"], 14500)
        self.assertTrue(board.run.call_args.kwargs["wide"])
        restored = replay(b.archive())
        self.assertEqual(restored.banks, b.banks)
        np.testing.assert_array_equal(restored.iq, np.tile([1-511j,-512+1j],DUAL//2)/512)
        for k in ("next_index","start_index","handoff"):
            frames[0][k] += 1
            with self.assertRaises(ValueError):
                receive()
            frames[0][k] -= 1
        for rate, bits in ((40,10),(16,8)):
            with self.assertRaises(ValueError):
                unified_capture(board,2150,rate,DUAL,bits,pair20=True,wide=True)


class FrameTest(TestCase):
    def test_frame(self):
        from radioprobe.sdr import frame_capture
        class Board:
            change = {}
            def run(self, command, *, wide, **params):
                count = params["count"]
                visits = 15 if count==16000 else 29
                width = 64000//count
                payload = np.arange(64000//(width//2),dtype="u4")
                raw = (payload%200).astype("<u2" if width==4 else "u1").tobytes()
                for at in range(0,len(raw),288):
                    data = raw[at:at+288]
                    row = dict(params,type="sample",seq=at//288,offset=at//width,
                               visits=visits,source=visits*11200+3,worst=98000,
                               iq=data.hex(),crc=zlib.crc32(data))
                    if at==288:
                        row.update(self.change)
                    yield row
                yield dict(type="done",status="complete")
        board = Board()
        for count in (16000,32000):
            b = frame_capture(board,2115,count)
            copy = replay(b.archive())
            self.assertEqual(copy.frame,b.frame)
            self.assertEqual(copy.rate,1.6)
            np.testing.assert_array_equal(copy.iq,b.iq)
        for key,value in dict(offset=0,seq=10,visits=3,source=324899,worst=111800,crc=-1).items():
            board.change = {key:value}
            with self.assertRaises(ValueError):
                frame_capture(board,2115)

    def test_full_frame(self):
        from radioprobe.lte import _codes, _symbol, inspect
        from scipy.signal import resample_poly
        x = np.zeros(38400,complex)
        p,s = _codes(1)
        for pos in (2752,21952):
            x[pos-137:pos-9] = _symbol(s[13])
            x[pos:pos+128] = _symbol(p)
        data = resample_poly(x,5,6)
        self.assertNotIn("frame_start_1920k",inspect(data[:16000],1600000))
        result = inspect(data,1600000)
        self.assertEqual(result["sync_intervals_ms"],[10])
        self.assertEqual(result["frame_start_1920k"],1920)
        self.assertEqual(result["frame_start_1600k"],1600)
        self.assertEqual(len(result["normal_cp_scores"]),10)
