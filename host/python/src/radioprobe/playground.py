"""An offline baseband link. No simulated waveform is passed to a radio."""
import numpy as np
from .sdr import Burst, settings, utc

ALPHABETS = {
    "OOK": [0,1],
    "BPSK": [-1,1],
    "QPSK": [complex(i,q)/np.sqrt(2) for i in (-1,1) for q in (-1,1)],
    "16QAM": [complex(i,q)/np.sqrt(18) for i in (-3,-1,3,1) for q in (-3,-1,3,1)],
}


def simulate(mhz,rate,count,bits,wave,snr,offset,text):
    settings(mhz,rate,count,bits)
    if (type(snr) is not int or not -10<=snr<=60 or type(offset) is not int or
            abs(offset)>6000 or not isinstance(text,str) or not 1<=len(text.encode())<=32):
        raise ValueError("Check noise, frequency offset and message (1-32 UTF-8 bytes)")
    rng = np.random.default_rng()
    t = np.arange(count)/rate
    carrier = np.exp(2j*np.pi*offset*t/1000)
    stats = dict(wave=wave)
    symbols = np.array([],dtype=complex)
    if wave in ALPHABETS or wave=="2FSK":
        alphabet = np.array(ALPHABETS.get(wave,[-1,1]),dtype=complex)
        width = int(np.log2(len(alphabet)))
        source = np.unpackbits(np.frombuffer(text.encode(),dtype=np.uint8))
        if source.size>count//8*width:
            raise ValueError("Use more samples or a shorter message")
        sent = np.resize(source,(count//8,width))
        weights = 2**np.arange(width-1,-1,-1)
        indexes = sent@weights
        symbols = alphabet[indexes]
        tx = np.resize(np.repeat(symbols,8),count)
        if wave=="2FSK":
            tx = np.exp(2j*np.pi*np.cumsum(tx.real)/8)
    elif wave=="Tone":
        tx = np.ones(count)
    elif wave=="Chirp":
        tx = np.exp(2j*np.pi*(t/t[-1]-1)*t*1.5)
    elif wave=="AM":
        tx = .55+.45*np.cos(2*np.pi*.25*t)
    elif wave=="FM":
        tx = np.exp(3j*np.sin(2*np.pi*.25*t))
    else:
        raise ValueError("Unknown modulation")
    clean = .6*tx*carrier
    noise = np.sqrt(np.mean(abs(clean)**2)/2)*10**(-snr/20)
    raw = clean+noise*(rng.normal(size=count)+1j*rng.normal(size=count))
    scale = 1<<(bits-1)
    def adc(axis):
        return np.clip(np.rint(axis*scale),-scale,scale-1)/scale
    received = (adc(raw.real)+1j*adc(raw.imag)).astype("<c8")
    stats["clipped"] = int(np.count_nonzero(np.maximum(abs(raw.real),abs(raw.imag))>=1))
    if symbols.size:
        blocks = (received*carrier.conjugate()/.6)[:8*len(symbols)].reshape(-1,8)
        if wave=="2FSK":
            scores = np.abs(blocks @ np.exp(-2j*np.pi*np.arange(8)[:,None]*alphabet/8))
            decisions = scores.argmax(axis=1)
        else:
            points = blocks.mean(axis=1)
            decisions = abs(points[:,None]-alphabet).argmin(axis=1)
            stats["points"] = np.column_stack((points.real,points.imag))[:512].round(4).tolist()
        decoded = ((decisions[:,None]&weights)!=0).astype(np.uint8)
        stats.update(errors=int(np.count_nonzero(sent!=decoded)),total=sent.size,
                     message=np.packbits(decoded.ravel()[:source.size]).tobytes().decode(errors="replace"))
    return Burst(mhz,rate,bits,received,"Synthetic",utc()),stats


def transact(studio, operation, options):
    from . import Device
    from .sdr import DUAL, frame_capture, integrated_stream, unified_capture
    with studio.lock:
        if studio.monitor.active or studio.status=="running" or studio.radio:
            raise ValueError("USB in use. Stop the active monitor or experiment first.")
        studio.radio = operation
        studio.cancel_radio.clear()
    try:
        from .radiolease import managed
        if operation=="sdr.trial" and not managed(studio.port):
            import subprocess, sys
            if sys.platform=="darwin" and studio.port.startswith("/dev/cu."):
                busy = subprocess.run(["/usr/sbin/lsof","-t",studio.port,
                    studio.port.replace("/cu.","/tty.")],capture_output=True,timeout=3)
                if busy.stdout or busy.stderr or busy.returncode!=1:
                    raise ValueError("USB port busy. Leave monitoring active or release the port first.")
        with Device(studio.port) as board:
            info, = board.run("system.info")
            if operation=="sdr.trial":
                from .iq10 import capture
                return capture(board,info)
            if operation!="system.info" and operation not in info["capabilities"]:
                raise ValueError("Firmware lacks "+operation)
            if operation=="sdr.stream":
                result = integrated_stream(board,*options)
            elif operation=="sdr.ring":
                result = unified_capture(board,*options,freeze_event=studio.cancel_radio,
                                         pair20=info.get("iq_pair20") is True)
            elif operation=="sdr.iq" and len(options)==5:
                if info.get("iq_frame") is not True or options[1]!=16 or options[4]!=10:
                    raise ValueError("Frame capture unavailable")
                result = frame_capture(board,options[0],options[2])
            elif operation=="sdr.iq":
                if options[2]==DUAL and info.get("iq_dual") is not True:
                    raise ValueError("Firmware lacks a reserved dual capture window")
                result = unified_capture(board,*options,pair20=info.get("iq_pair20") is True,
                                         wide=info.get("iq_wide") is True)
            elif operation=="sensor.burst":
                result = dict(status=board.timed_sensor(studio.cancel_radio))
            elif operation=="system.info":
                fields = ("firmware", "boot", "capabilities", "die_c", "free_heap_bytes",
                          "min_heap_bytes", "largest_block_bytes")
                return {key: info[key] for key in fields if key in info}
            else:
                raise ValueError("Invalid experiment")
            after, = board.run("system.info")
            if any(info[k]!=after[k] for k in ("boot","elf_sha256")):
                raise RuntimeError("Board changed during job")
            return result
    finally:
        with studio.lock:
            studio.radio = ""
