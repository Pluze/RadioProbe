"""Normal CP LTE broadcast validation, TS 36.211 sections 6.6, 6.10 and 7.2."""
from functools import lru_cache

import numpy as np


def gold(seed, length, skip=0):
    """Signed Gold chips with the 1600 chip initialization transient removed."""
    a, b = 1, seed
    out = []
    for i in range(1600+skip+length):
        if i >= 1600+skip:
            out.append(1-2*((a ^ b) & 1))
        a = (a >> 1) | (((a ^ (a >> 3)) & 1) << 30)
        b = (b >> 1) | (((b ^ (b >> 1) ^ (b >> 2) ^ (b >> 3)) & 1) << 30)
    return np.asarray(out)


@lru_cache(maxsize=128)
def pilots(pci, slot, symbol, port=0):
    seed = 1024*(7*(slot+1)+symbol+1)*(2*pci+1)+2*pci+1
    chips = gold(seed, 24, 208)
    shift = (symbol == 4) if port < 2 else slot % 2
    offset = (pci + 3*(shift ^ (port % 2))) % 6
    return np.arange(offset, 72, 6), (chips[::2]+1j*chips[1::2])/np.sqrt(2)


def validate(x, pos, hz, pci, half):
    """PSS-relative FDD grid, 1.92 MS/s. Never bridge missing samples."""
    start = pos+138
    y = x*np.exp(-2j*np.pi*hz*np.arange(len(x))/1920000)
    grid = {}
    scores = []
    for i in (-1, 0, 1):
        for symbol in ((0, 4) if i else (0, 1, 2, 3, 4)):
            t = start+960*i+137*symbol
            if t < 0 or t+128 > len(y):
                continue
            row = np.fft.fft(y[t:t+128])[np.r_[-36:0, 1:37]]
            if i == 0:
                grid[symbol] = row
            if symbol in (0, 4):
                k, ref = pilots(pci, 2*half+1+i, symbol)
                power = 12*np.sum(abs(row[k])**2)
                if power > 1e-10:
                    scores.append(abs(np.vdot(ref, row[k]))**2/power)
    score = float(np.mean(scores)) if scores else 0.
    status = "insufficient" if len(scores)<2 else ("consistent" if score>=.35 else "weak")
    result = dict(crs=dict(status=status, symbols=len(scores), score=round(score, 4)))
    if half == 0 and len(grid)>=4 and status == "consistent":
        result["pbch"] = decode(grid, pci)
    return result


# TS 36.212 convolutional sub-block permutation, 24 dummy entries per stream.
_ORDER = [i for col in range(32) for row in range(2)
          if (i := 32*row + (int(f"{col:05b}"[::-1], 2) ^ 1)) >= 24]
_INDEX = np.argsort(_ORDER)
_STATES = np.arange(64)
_PREV = (_STATES[:, None] >> 1) + np.array([0, 32])
# Current bit in bit 0. Octal generators 133, 171, 165 in delay order.
_SIGNS = np.array([[1-2*((word & mask).bit_count() % 2)
                    for mask in (0o155, 0o117, 0o127)] for word in range(128)])


def _bits(soft):
    """Exact tail-biting Viterbi with one metric row per initial state."""
    metric = np.full((64, 64), -np.inf)
    np.fill_diagonal(metric, 0)
    history = []
    for branch in soft @ _SIGNS.T:
        paths = metric[:, _PREV]+branch.reshape(2, 64).T
        history.append(paths[:, :, 1] > paths[:, :, 0])
        metric = np.maximum(paths[:, :, 0], paths[:, :, 1])
    initial = state = int(metric.diagonal().argmax())
    bits = []
    for choice in reversed(history):
        bits.append(state & 1)
        state = (state >> 1)+32*int(choice[initial, state])
    return bits[::-1]


def _mib(soft, ports, frame):
    bits = _bits(soft)
    crc = 0
    for j, bit in enumerate(bits):
        if j >= 24 and (ports == 2 or (ports == 4 and j % 2)):
            bit ^= 1
        top = bit ^ (crc >> 15)
        crc = ((crc << 1) & 65535) ^ (0x1021 if top else 0)
    bw = int("".join(map(str, bits[:3])), 2)
    if crc or bw >= 6 or not any(bits):
        return None
    sfn = 4*int("".join(map(str, bits[6:14])), 2)+frame
    return dict(status="crc_ok", rb=(6, 15, 25, 50, 75, 100)[bw], sfn=sfn, ports=ports)


def decode(grid, pci):
    """One 10 ms frame's PBCH portion, normal CP and one, two or four ports."""
    carriers = np.arange(72)
    channels = []
    for port in range(4):
        symbol = port//2
        k, ref = pilots(pci, 1, symbol, port)
        channels.append(np.interp(carriers, k, grid[symbol][k]*ref.conj()))
    scramble = gold(pci, 1920).reshape(4, 480)
    gains = np.asarray(channels)
    for ports in (1, 2, 4):
        symbols = []
        for l in range(4):
            use = carriers[carriers % 3 != pci % 3] if l < 2 else carriers
            raw = grid[l][use]
            z = raw*channels[0][use].conj()
            if ports > 1:
                if ports == 4:
                    pair = np.arange(len(use))//2 % 2
                    z = raw*gains[pair, use].conj()
                    cross = raw.conj()*gains[pair+2, use]
                else:
                    cross = raw.conj()*channels[1][use]
                z[::2] += cross[1::2]
                z[1::2] -= cross[::2]
            symbols.extend(z)
        values = np.array(symbols)
        llr = np.column_stack((values.real, values.imag)).ravel()
        for frame, block in enumerate(scramble*llr):
            soft = block.reshape(4, 3, 40).sum(axis=0).T[_INDEX]
            candidate = _mib(soft, ports, frame)
            if candidate:
                return candidate
    return dict(status="unverified")
