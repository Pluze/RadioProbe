"""Foreground USB requests have priority. Kernel locks expire on process exit."""
from contextlib import contextmanager, ExitStack
from pathlib import Path
import json
import os
import time


def home():
    local = Path("artifacts/network").resolve()
    if not (local/"config.json").exists() and len(Path(__file__).resolve().parents)>4:
        local = Path(__file__).resolve().parents[4]/"artifacts/network"
    return Path(os.environ.get("RP_NETWORK_HOME", local))


def managed(port):
    root = home()
    if os.name!="posix" or not (root/"config.json").is_file():
        return False
    configured = json.loads((root/"config.json").read_text()).get("port")
    return configured and str(port).replace("/tty.","/cu.")==configured.replace("/tty.","/cu.")


def acquire(handle):
    import fcntl
    try:
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def requested():
    with (home()/"foreground.lock").open("a") as signal:
        return not acquire(signal)


@contextmanager
def ownership(port, background=False):
    if not managed(port):
        if background:
            raise ValueError("Unmanaged probe")
        yield
        return
    with ExitStack() as stack:
        def lock(name):
            return stack.enter_context((home()/name).open("a"))
        if not background and not acquire(lock("foreground.lock")):
            raise RuntimeError("Another radio experiment owns the port")
        handle = lock("usb.lock")
        deadline = time.monotonic()+12
        while not acquire(handle):
            if background or time.monotonic()>=deadline:
                raise RuntimeError("Radio busy")
            time.sleep(.1)
        if background and requested():
            raise RuntimeError("Yielding radio")
        if str(port).startswith(("/dev/cu.","/dev/tty.")):
            import subprocess
            used = subprocess.run(["/usr/sbin/lsof","-t",str(port).replace("/tty.","/cu."),
                                   str(port).replace("/cu.","/tty.")],capture_output=True,timeout=3)
            if used.stdout or used.stderr or used.returncode!=1:
                raise RuntimeError("USB port in use by another client")
        yield
