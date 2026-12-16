"""Check one built wheel against the exact distribution sources."""
from email.parser import BytesParser
from hashlib import sha256
from pathlib import Path
import re
import sys
from zipfile import ZipFile


def check(folder):
    root = Path(__file__).resolve().parents[1]
    package = root / "host/python"
    version, = re.findall(r'^version = "([^"]+)"$', (package / "pyproject.toml").read_text(), re.M)
    wheel, = folder.glob("*.whl")
    info = f"radioprobe-{version}.dist-info/"
    sources = {f"radioprobe/{p.name}": p for p in (package / "src/radioprobe").iterdir()
               if p.suffix in {".py", ".js", ".css", ".html"}}
    sources[info + "licenses/LICENSE"] = root / "LICENSE"
    expected = set(sources) | {info + name for name in
                               ("METADATA", "RECORD", "WHEEL", "entry_points.txt", "top_level.txt")}
    with ZipFile(wheel) as archive:
        if sorted(archive.namelist()) != sorted(expected):
            raise ValueError(f"Unexpected distribution contents: {expected ^ set(archive.namelist())}")
        for name, path in sources.items():
            if archive.read(name) != path.read_bytes():
                raise ValueError(f"Source mismatch: {name}")
        meta = BytesParser().parsebytes(archive.read(info + "METADATA"))
        if (meta["Name"], meta["Version"], meta["License-Expression"]) != ("radioprobe", version, "MIT"):
            raise ValueError("Distribution metadata mismatch")
    print(sha256(wheel.read_bytes()).hexdigest(), wheel.name)


if __name__ == "__main__":
    check(Path(sys.argv[1]))
