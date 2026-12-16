# Maintenance and evidence

<!-- page-id: governance | type: concept | audience: maintainer | summary: Select owners, validate changes and hand off evidence. -->

## From issue to acceptance

1. Reproduce the operator outcome with synthetic inputs where possible.
   Mark assumptions about a physical board, peer or interactive browser.
2. Identify the contract owner in the [engineering guide](engineering.md).
   Add a regression that fails before the fix and covers recovery afterwards.
3. Use tests/catalog.py to declare every specification and environment.
   Check selection for both new and removed paths. Unknown paths must fail.
4. Run the full applicable profile against the candidate. Report skipped
   environments, residual risks and the next reproducible action in the PR.
5. Follow the [contribution guide](../../CONTRIBUTING.md) for distribution.

Use the [engineering guide](engineering.md) to select commands. In a release record capture the firmware version, board variant, serial protocol version and compatible host versions. Keep build identity separate from the connected board's reported identity. A rebuild that changes firmware source must pass a board test on that image before it is described as hardware-qualified.

Public releases and private backups have different owners. Real board identifiers and raw field data belong in private storage. Use synthetic names and observations for checked-in regressions. Review ignored artifacts separately before retiring a worktree.

## Current product boundaries and handoff

The repository owns its controls. No external governance library is needed.
Use the [engineering guide](engineering.md) for local commands. Choose a
specific comparison commit, inspect the merge base and check the union of
the base-to-HEAD, index, worktree and untracked paths. Selection includes
both sides of moves. A staged change undone only on disk still selects
its owners. That does not test the staged bytes. An index delivery needs
its own isolated build and review. No remote configuration is assumed.

| Unit | Evidence and next consumer | Separate proof |
|---|---|---|
| Firmware and USB updater | Framing, backup, digest, board identity, pinned C6 build, USB exclusions | Actual matching board and three reopens. No implicit upload. |
| USB protocol | Shared positive and negative transcript in both native sessions | Hardware timing, cancellation, mode switching and endurance |
| Python CLI and package | Transport, capability checks, host monitoring and installed assets | Operator-visible exit and a private capture |
| Studio and macOS launcher | Recording suite, installed static files, passive schedule and terminal status | Browser retry, export readback, launcher and physical device separately |
| MATLAB client and panel | Native transcript, source analysis, missing-port recovery | Hidden GUI with its own device and exported results |
| Skill and examples | Route, links, cases, CLI survey failures | A fresh operator must demonstrate the task from the checkout alone |
| Manuals, selection and CI | Ownership, discovery, supported environments, plan and terminal receipts | Actual hosted checks, branch rules, review and release are independent |

The native hosts share meaning, not a runtime. Do not require Studio replay
for transient CLI results, or treat a MATLAB summary export as a Studio
journal. Host summaries use the documented thresholds. Studio learns from
a moving history while the two comparison tools use fixed baselines.
When changing a threshold, check both native examples and the dashboard.
If interchange or cross-client resumption becomes a requirement, resolve
the format and migration with the operator before changing existing readers.

A board test proves reception only for observed signals. A peer fixture,
the 30-cycle soak, a browser workflow and a package install are different
claims. Test removal of an important assertion in a disposable copy and
require the intended failure before restoring it. Preserve previous
captures and backups. For an independent handoff, ask a new maintainer
to diagnose a truncated recording and identify the release candidate
without giving them the answer or another repository.
