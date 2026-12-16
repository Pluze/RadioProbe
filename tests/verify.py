"""Local acceptance gate. Use --port for a connected RadioProbe."""
import argparse
import hashlib
import uuid
import json
import os
from catalog import CONTRACTS, SPECS, changes, select, validate_catalog
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

root = Path(__file__).resolve().parents[1]


def identity():
    """Hash candidate source, including untracked files, in a checkout or source copy."""
    h = hashlib.sha256()
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in {
            ".git", "__pycache__", ".venv", "node_modules", "artifacts"
        } and not d.endswith(".egg-info") and Path(folder, d) != root/"local/backups")
        for name in sorted(files):
            if name in {".DS_Store"} or name.endswith(".pyc"):
                continue
            path = Path(folder, name)
            h.update(path.relative_to(root).as_posix().encode() + b"\0")
            if path.is_symlink():
                h.update(b"link" + str(path.readlink()).encode() + b"\0")
            else:
                h.update(bytes([bool(path.stat().st_mode & 0o111)]))
                h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()



parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--port")
parser.add_argument("--base", help="Select impacted contracts since this Git revision")
parser.add_argument("--plan", action="store_true", help="Print selection without running")
parser.add_argument("--offline", action="store_true", help="Run Python and portable C++ contracts")
args = parser.parse_args()
if args.base is not None and not args.base.strip():
    parser.error("Empty base revision")
if args.offline and args.port:
    parser.error("Choose either offline or connected validation")
if args.port is not None and not re.fullmatch(r"[a-zA-Z0-9_./-]+", args.port):
    parser.error("Invalid serial port")
validate_catalog()
inputs = changes(args.base) if args.base else None
selected = select(inputs) if inputs is not None else list(CONTRACTS)
plan = []
for spec in selected:
    contract, environment = CONTRACTS[spec]
    disposition = "selected"
    if args.offline and environment not in {"headless", "native"}:
        disposition = "outside-offline-profile"
    elif not args.port and environment in {"connected", "connected-gui"}:
        disposition = "requires-device"
    plan.append(dict(spec=spec, contract=contract, environment=environment, disposition=disposition))
if args.plan:
    print(json.dumps(plan, indent=2))
    sys.exit(0)
(root / "artifacts").mkdir(exist_ok=True)
arduino = shutil.which("arduino-cli") or "/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli"
(root / "artifacts/plan.json").write_text(json.dumps(plan, indent=2))
run_id = uuid.uuid4().hex
candidate = identity()
stages = []
matlab = "addpath('tests','host/matlab','tests/specs/host','tests/specs/host/matlab'); matlabSourceCheck;"
for item in plan:
    name = item["spec"]
    contract, environment = CONTRACTS[name]
    if item["disposition"] != "selected":
        print(f"{item['disposition']}: {name}", flush=True)
        continue
    if environment == "headless":
        stages.append((contract, [sys.executable, "tests/catalog.py", name]))
    elif environment == "native":
        binary = str(root / "artifacts/request_line")
        stages.append(("Build framing test", ["c++", "-std=c++17", "-Ihardware/xiao-esp32c6/RadioProbe",
                                             str(SPECS / name), "-o", binary]))
        stages.append((contract, [binary]))
    elif environment in {"matlab", "hidden-gui"}:
        matlab += f" {Path(name).stem};"
    elif environment == "connected-gui":
        matlab += f" {Path(name).stem}('{args.port}');"
    elif environment == "connected":
        stages.append((contract, [sys.executable, str(SPECS / name), args.port]))
if not args.offline:
    if any(name.startswith("hardware/") for name in selected):
        stages.insert(0, ("Arduino build", [arduino, "compile", "--fqbn",
                      "esp32:esp32:XIAO_ESP32C6:PartitionScheme=huge_app,CDCOnBoot=default",
                      "--build-path", str(root / "artifacts/build"), "hardware/xiao-esp32c6/RadioProbe"]))
        stages.insert(1, ("Firmware preflight", [sys.executable, "tests/check_image.py"]))
    if any(item["environment"] in {"matlab", "hidden-gui", "connected-gui"} and
           item["disposition"] == "selected" for item in plan):
        stages.append(("MATLAB source and GUI", ["matlab", "-batch", matlab]))
def execute(command, report):
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, [root/"tests",root/"host/python/src"])))
    env.pop("PYTHONOPTIMIZE", None)
    with subprocess.Popen(command, cwd=root, env=env) as process:
        try:
            for _ in range(24):
                try:
                    return process.wait(timeout=25)
                except subprocess.TimeoutExpired:
                    report("heartbeat")
            raise TimeoutError("Stage exceeded 10 minutes")
        finally:
            if process.poll() is None:
                process.kill()


manifest = dict(run=run_id, source_sha256=candidate, profile="offline" if args.offline else
                "connected" if args.port else "local", base=args.base, changed=inputs,
                python=sys.version.split()[0], stages=[name for name, _ in stages], plan=plan)
(root / "artifacts/candidate.json").write_text(json.dumps(manifest, indent=2))
with (root / "artifacts/verification.jsonl").open("w") as events:
    for index, (name, command) in enumerate(stages, 1):
        started = time.monotonic()

        def record(status):
            seconds = round(time.monotonic() - started, 2)
            event = dict(stage=name, index=index, total=len(stages), status=status, seconds=seconds,
                         run=run_id, source_sha256=candidate)
            print(json.dumps(event), file=events, flush=True)
            print(f"[{index}/{len(stages)}] {name}: {status} ({seconds}s)", flush=True)

        record("running")
        try:
            result = execute(command, record)
        except TimeoutError:
            record("timeout")
            raise
        except (OSError, KeyboardInterrupt):
            record("interrupted")
            raise
        if not result and identity() != candidate:
            record("source-changed")
            raise SystemExit("Source changed during verification. Rerun on a stable candidate.")
        record("failed" if result else "passed")
        if result:
            raise SystemExit(result)
