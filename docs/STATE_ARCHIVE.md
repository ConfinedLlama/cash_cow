# Retain a paper state at a future closeout

A later stop event can change a runner's mutable state after a trial closes.
The [December 20 review](../reports/daily/2026-12-20.md) could reproduce the decision history but lacked the original state bytes for comparison.
This offline tool can preserve a future closeout's exact state before any later writes.
It cannot recreate earlier evidence or clear a [closeout audit](CLOSEOUT_AUDIT.md) failure.

## Procedure

Use the checkout root.
Obtain the expected lowercase SHA-256 of the raw state file from the independently reviewed, dated closeout record.
Use the same trusted digest for both commands.
Do not replace a missing or mismatched pin with a hash computed from today's mutable file.

With the future trial quiescent, set `STATE_SHA256` to that digest and replace `paper_example` with the actual trial directory.

```sh
.venv/bin/python -B -m cash_cow.paper.state_archive retain \
  --source data/telemetry/paper_example/state.json --sha256 "$STATE_SHA256"
```

Success returns `retained`.
The archive is a private, exact byte copy in the ignored directory `.local/state_archive/<sha256>.json`.
The source must be a regular JSON object file at the indicated repository-relative path, up to 16 MiB.
The tool rejects symlinks along the path and refuses to replace any existing destination, even for identical content.

For later verification, use only the recorded digest.

```sh
.venv/bin/python -B -m cash_cow.paper.state_archive verify --sha256 "$STATE_SHA256"
```

Success returns `verified` without reading the current runner state.
The check requires an owner-only archive directory (0700), an unaliased owner-only file (0600), valid JSON and exact agreement with the supplied digest.
Neither command prints the private data.

## Failure and scope

Exit 2 returns `review_required`.
Check the dated pin, paths, permissions and evidence of concurrent writes.
The tool syncs a private temporary file, then publishes it with a hard link that requires an unused destination.
A late race or sync failure can leave a complete file even when the command fails.
Preserve it for investigation and verify it independently.
Sequential checks cannot guarantee a single atomic snapshot across files or prove who produced the input.
An owner can still edit or remove the local copy.
Keep separate records of journal, configuration, decisions and reference data.
The tool makes no brokerage calls, restores no files and runs only on explicit invocation.
