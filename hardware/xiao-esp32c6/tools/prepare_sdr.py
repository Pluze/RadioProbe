"""Stage the independent ESP-SDR C6 release locally. Never access USB or flash."""
import argparse
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

REVISION = "3ab3b65bb62f2d9427ee33c2c3b627427e729294"
URL = "https://espargos.net/espsdr/app/firmware/esp32c6/"
FILES = {
    "0-bootloader.bin": (22240, "8c3f5ee6ef65f140dd6cff243a4a8ea773c3df1eb3065e1ea8630fe8a8213e9d"),
    "1-partition-table.bin": (3072, "7f00b6c042a89b15b0cac534f82ed988caf29278ff5700b0c511eb1b5bb7c820"),
    "2-esp_sdr.bin": (797440, "abbb94c0ddef0a6466e9d1e25c77cdb47f4746c39c6829a000d1f2b0fad6dbac"),
}


def prepare(fetch):
    folder = Path(__file__).resolve().parents[3]/"artifacts/sdr/esp32c6"
    if fetch:
        folder.mkdir(parents=True, exist_ok=True)
    for name,(length,digest) in FILES.items():
        target = folder/name
        if not target.exists() and fetch:
            with urlopen(URL+name,timeout=20) as response:
                data = response.read(length+1)
        else:
            data = target.read_bytes()
        if len(data)!=length or sha256(data).hexdigest()!=digest:
            raise ValueError("Unrecognized ESP-SDR image: "+name)
        if not target.exists():
            with target.open("xb") as output:
                output.write(data)
        print("Verified",name,digest)
    print("C6 firmware ready",REVISION,"(no flash writes)")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch",action="store_true",help="Download missing official firmware parts")
    prepare(parser.parse_args().fetch)
