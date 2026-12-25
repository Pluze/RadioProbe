"""Validate an IQ10 USB packet before exposing any unsigned 10+10-bit pairs."""
import struct
import zlib


def decode(packet):
    if len(packet)<24 or len(packet)>401000:
        raise ValueError("invalid size")
    tag, failure, visits, worst, total = struct.unpack_from("<4sIIII",packet)
    if tag!=b"IQ10" or zlib.crc32(packet[:-4])!=int.from_bytes(packet[-4:],"little"):
        raise ValueError("invalid header or CRC")
    if failure or visits!=10 or worst>=163840 or not 160033<=total<=160127:
        raise ValueError(f"capture rejected {failure=} {visits=} {worst=} {total=}")
    data=memoryview(packet)[20:-4]
    result=[]
    for k in range(10):
        if len(data)<4:
            raise ValueError("missing length")
        n=int.from_bytes(data[:4],"little")
        size=((n+7)//8)*20
        if not 15000<=n<=16104 or len(data)<4+size:
            raise ValueError("invalid visit")
        if k<9 and abs(len(result)+n-(k+1)*16008)>47:
            raise ValueError("edge outside tolerance")
        for i in range(0,n,8):
            pos=4+20*(i//8)
            group=int.from_bytes(data[pos:pos+20],"little")
            result.extend((group>>(20*j))&0xfffff for j in range(min(8,n-i)))
        data=data[4+size:]
    if data or len(result)!=160000:
        raise ValueError("truncated or excess data")
    # A valid USB CRC can still describe a frozen ADC or a test ramp.
    for start in range(0,160000,16000):
        block=result[start:start+16000]
        for shift in (0,10):
            lane=[(v>>shift)&1023 for v in block]
            if len(set(lane))<3 or len({(a-b)&1023 for a,b in zip(lane,lane[1:])})<3:
                raise ValueError("constant or counter-like IQ lane")
    return result


def phase_check(packet, tone_hz, width=4096):
    """Estimate join phase steps for a known stable tone, not a loss certificate."""
    import numpy as np

    if not 0 < abs(tone_hz) < 8000000 or not 256 <= width <= 7000:
        raise ValueError("invalid tone or window")
    words = np.asarray(decode(packet), dtype=np.int32)
    lanes = (np.column_stack((words & 1023, words >> 10)) + 512) % 1024 - 512
    iq = lanes[:, 0] - 1j * lanes[:, 1]
    edges = []
    offset = 20
    for _ in range(9):
        count, = struct.unpack_from("<I", packet, offset)
        edges.append(count)
        offset += 4 + 20 * ((count + 7) // 8)
    edges = np.cumsum(edges)
    omega = 2 * np.pi * tone_hz / 16000000
    signal = (iq - iq.mean()) * np.exp(-1j * omega * np.arange(len(iq)))
    sums = np.r_[0, np.cumsum(signal)]

    def steps(at):
        left = sums[at] - sums[at-width]
        right = sums[at+width] - sums[at]
        return np.angle(right * left.conj())

    control = np.arange(width, len(iq)-width, 256)
    control = control[np.all(abs(control[:, None]-edges) > width, axis=1)]
    reference = steps(control)
    center = np.angle(np.mean(np.exp(1j * reference)))

    def residual(values):
        return np.angle(np.exp(1j * (values-center)))

    return dict(edge_rad=residual(steps(edges)).tolist(),
                control_p95_rad=float(np.percentile(abs(residual(reference)), 95)),
                single_sample_rad=float(abs(omega)))
