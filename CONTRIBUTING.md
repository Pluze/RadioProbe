# Contributing to RadioProbe

Start with a small reproducible observation. Strip scan data, names, serial
numbers and paths from reports. Use synthetic fixtures for regression tests.
For a sensitive issue, contact the maintainer privately before posting details.

## Test a change

Install the [host tools](docs/use/setup.md) and a C++17 compiler.
Run these commands from the repository root.

    .venv/bin/python tests/verify.py --offline --plan
    .venv/bin/python tests/verify.py --offline

Use [ownership and evidence](docs/develop/governance.md) to select additional
checks. Run tests/verify.py without flags in a clean checkout with Arduino CLI
for the local build. The build replaces artifacts/build. Keep the installed
board's matching build separate. Follow the [browser test instructions](docs/develop/engineering.md)
to exercise the Web controls.
Only pass a port for an explicitly planned connected test.

Open a focused pull request with a regression, updated operator documentation,
the commands run and outstanding environments. Require CI Gate before merging.
For a breaking USB change, update the Python driver and Studio, the protocol and migration
instructions together.

## Prepare a distribution

1. Update the project version in host/python/pyproject.toml, README, the
   sketch and the connected test. Keep the USB protocol independent.
   Run the offline suite. It checks agreement and the two MIT notices.
2. From a clean checkout of the reviewed commit, use an empty wheel folder.

       python -m pip wheel --no-deps -w artifacts/wheel ./host/python
       python tests/check_wheel.py artifacts/wheel
       python -m pip install artifacts/wheel/*.whl
       python -I -m radioprobe.cli --help

3. Check CI Gate at the same SHA. Inspect the source archive and wheel.
   Record their SHA-256 digests and validation scope. Never package local
   captures, board identifiers, recovery files or a developer environment.
4. Follow the [release template](.github/RELEASE_NOTES_TEMPLATE.md). For a
   hardware release, qualify the exact image and exercise the interactive
   workflows in the [engineering guide](docs/develop/engineering.md).
   With explicit release approval, sign a version tag on the accepted SHA.
   Keep prior tags immutable. Roll back via a reviewed revert and new version.
