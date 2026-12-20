# Retained paper closeout audit

The original `paper_ai_v1` trial ended on December 2 and its [December 3 closeout](../reports/research/2026-12-03-paper-ai-v1-closeout.md) remains the reference.
This offline command replaces manual comparisons of fresh scorecard output against that retained artifact.
It makes no network, model or broker request and changes no source file.

```sh
.venv/bin/python -m cash_cow.paper.closeout_audit \
  --calendar .local/daily/2026-12-03-evidence/calendar.json
```

The reference defaults to `data/research/scorecard-20261203T0801.json`.
The sanitized closeout defaults to `reports/research/paper_ai_v1_closeout_2026-12-03.json` and its original file digest is pinned in the audit source.
Optional `--snapshot` and `--closeout` paths select retained copies, not replacement evidence or fetch destinations.
A changed closeout fails before its claims can become the new baseline.
An intentional revision requires a separately dated artifact and explicit review rather than updating the pin to make the check pass.

The audit freshly invokes the existing accounting, attendance, health, execution and decision checks through the same `scorecard.build_report` assembly used by the scorecard CLI.
It accepts no supplied scorecard summary.
It compares all twenty dated rows, including missing `null` returns, against the original rows.
It also compares coverage counts, execution totals, unique decisions versus repeated proposal polls, partial accounting and the original reference, calendar, state, accounting, decision-manifest and configuration bindings.
Configuration provenance uses canonical JSON content, matching the original broker audit, while input race detection also checks raw configuration bytes.
Assertions of a complete-month return or monthly success count are rejected for this incomplete trial.

Raw input hashes and the entire decision-file inventory are checked again after recomputation.
State, event and accounting consistency checks inside the scorecard remain in force.
Sequential reads are not atomic and cannot detect every concurrent change that is reverted between reads.
The audit cannot establish that a source assertion is true merely because its bytes are unchanged.

Exit 0 with `closed_trial_unchanged` means the dated evidence still agrees.
It does not mean healthy collection, complete attendance, profitability, broker reconciliation or permission to restart.
Exit 2 emits fixed issue labels without private rows, headlines, account identifiers or exception text.
Source failures and unsupported claims remain failures rather than being repaired or replaced with zero.

The synthetic CLI tests retain a losing session and missing sessions, forbid network access, verify no source writes and exercise changed provenance, incomplete rows, false monthly claims, decision inconsistencies and competing writes.
The shared scorecard fetch-path regression separately verifies that response receipts are evaluated after request time.
These tests are software validation, not new trial or trading results.

## Stop events after the trial

A login after the trial can leave an additional stopped event and change the state file.
The decision manifest includes the entire event journal.
When only the state and decision hashes differ, the command tests whether the journal bytes through the original closeout timestamp, together with today's decision files and subscription ledger, reproduce the pinned decision manifest.
It checks that every later event is a strictly ordered, completed stop record and that the final record matches the current state.
The optional `journal_diagnostic` reports the count only when the observations agree and the sources remain stable.
It cannot verify the original state bytes, the cause of a launch or historical account ownership.

Both original issues, exit 2 and the strict daily report refusal stay in force.
Keep the original pin and all journal records.
Use a dated comparison for investigation and report every unverifiable binding explicitly.
