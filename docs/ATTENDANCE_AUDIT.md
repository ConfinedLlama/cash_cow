# Fixed-trial attendance evidence

Run `.venv/bin/python -m cash_cow.paper.attendance --calendar PATH --start 2026-11-04` against a separately verified full twenty-session calendar snapshot.
The command reads local state and journal evidence only; it never requests prices, submits orders or repairs files.
It keeps missing, incomplete and unverifiable elapsed sessions in the original denominator and lists future or in-progress sessions separately.
No attendance status substitutes for broker reconciliation, strategy profitability or complete price coverage.

## Snapshot consistency

The standalone audit compares its state read with the health snapshot and rechecks state and event file hashes after constructing session rows.
An observed replacement, truncation, deletion or other change produces `evidence_changed_or_unreadable_during_audit` and exit 2.
Elapsed rows become `unverifiable`, and event-coverage statistics are withheld.
Future and in-progress statuses remain schedule observations, not completed samples.
Prior local reasons remain visible; the audit does not rewrite the journal or discard failed sessions.

The CLI regression fixtures reproduce a journal replacement after the health read and state/event changes during row construction.
An unchanged fixture retains its complete local attendance, missing sessions and future date exactly.
These are synthetic diagnostics, not executed trades or proof of successful market collection.

Hash rechecks are best-effort consistency checks, not locks or an atomic transaction.
Changes after the final check, or changes reverted between reads, may remain undetected.
Calendar completeness and provider authenticity still require separate verification.
Retry a suspected concurrent-write failure after independently verifying ownership; do not clear STOP, regenerate state or restart trading to make an audit pass.
