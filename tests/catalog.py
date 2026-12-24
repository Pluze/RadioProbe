"""Select RadioProbe evidence by production owner and contract."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPECS = ROOT / "tests/specs"
CONTRACTS = {
    "hardware/test_image.py": ("usb-update", "headless"),
    "hardware/request_line.cpp": ("framing", "native"),
    "host/serialParity.m": ("interoperability", "matlab"),
    "host/test_parity.py": ("interoperability", "headless"),
    "governance/test_delivery.py": ("distribution", "headless"),
    "governance/test_hygiene.py": ("source", "headless"),
    "governance/test_manuals.py": ("documentation", "headless"),
    "governance/test_selection.py": ("selection", "headless"),
    "host/python/test_studio.py": ("recording", "headless"),
    "host/python/test_presence.py": ("presence", "headless"),
    "host/python/test_bulletins.py": ("bulletins", "headless"),
    "host/python/test_categories.py": ("classification", "headless"),
    "host/python/test_evidence.py": ("evidence", "headless"),
    "host/python/test_room.py": ("room", "headless"),
    "host/python/test_sensing.py": ("sensing", "headless"),
    "host/python/test_connectivity.py": ("connectivity", "headless"),
    "host/python/test_sdr.py": ("sdr", "headless"),
    "host/python/test_contract.py": ("transport", "headless"),
    "host/matlab/guiUnavailable.m": ("recovery", "hidden-gui"),
    "host/matlab/guiJourney.m": ("workflow", "connected-gui"),
    "hardware/device_contract.py": ("radio", "connected"),
    "hardware/repeated_jobs.py": ("session-continuity", "connected"),
}


def validate_catalog(folder=SPECS):
    supported = {"headless", "native", "matlab", "hidden-gui", "connected-gui", "connected"}
    for spec, (_, environment) in CONTRACTS.items():
        if environment not in supported:
            raise ValueError(f"Unknown execution environment for {spec}: {environment}")
    files = {p.relative_to(folder).as_posix() for p in folder.rglob("*")
             if p.suffix in {".m", ".py", ".cpp"}}
    mismatch = files.symmetric_difference(CONTRACTS)
    for fixture in ("host/Transcript.m", "host/frames.json"):
        if not (folder / fixture).is_file():
            raise ValueError(f"Missing shared transport fixture: {fixture}")
        mismatch.discard(fixture)
    if mismatch:
        raise ValueError(f"Missing or unclassified specifications: {sorted(mismatch)}")


def run_suite(name):
    path = SPECS / name
    suite = unittest.TestLoader().discover(str(path.parent), pattern=path.name)
    if not suite.countTestCases():
        raise ValueError(f"Empty contract: {name}")
    return unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful()


def select(paths):
    owners = {"governance"}
    for name in paths:
        if name.startswith(("hardware/", "docs/reference/", "tests/", ".github/")):
            owners.update(("hardware", "host/python", "host/matlab"))
        elif name.startswith(("host/python/", "agents/", ".agents/")):
            owners.update(("host/python", "hardware"))
        elif name in {"AGENTS.md", "host/AGENTS.md"}:
            owners.update(("hardware", "host/python", "host/matlab"))
        elif name.startswith("host/matlab/"):
            owners.add("host/matlab")
            # A connected GUI needs the same board identity check as the CLI.
            owners.add("hardware")
        elif name.startswith("docs/") or name in {"LICENSE", "CONTRIBUTING.md", "README.md", ".gitignore", ".gitattributes"}:
            continue
        else:
            raise ValueError(f"Unclassified change: {name}")
    if owners.intersection({"host/python", "host/matlab"}):
        owners.add("host")
    return [name for name in CONTRACTS if str(Path(name).parent) in owners]


def changes(base):
    def git(*args):
        data = subprocess.check_output(["git", *args], cwd=ROOT)
        return data.decode().rstrip("\0").split("\0") if data else []
    revision, = git("rev-parse", "--verify", "--end-of-options", base+"^{commit}")
    revision = revision.strip()
    diff = ("diff", "--no-renames", "--name-only", "-z")
    # Include changes that cancel each other between HEAD, index and disk.
    return sorted(set(git(*diff, revision, "HEAD", "--")
                      + git(*diff, "--cached", "HEAD", "--")
                      + git(*diff, "--")
                      + git("ls-files", "--others", "--exclude-standard", "-z")))


if __name__ == "__main__":
    import sys
    name = sys.argv[1]
    if CONTRACTS[name][1] != "headless":
        raise ValueError(f"Not a Python suite: {name}")
    sys.exit(0 if run_suite(name) else 1)
