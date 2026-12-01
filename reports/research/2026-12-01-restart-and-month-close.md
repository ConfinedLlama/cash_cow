# December 1: restart incident and November coverage closeout

Observed on December 1, 2026, with final read-only broker checks at 08:25:41 UTC.
This supersedes the November 30 pre-session status, without rewriting earlier reports or pretending the later observations were available then.

## Incident evidence and correction

The existing service had begun repeatedly launching again while the November 23 STOP marker remained present.
Initial launchd inspection reported 508 runs and last exit code 1.
The captured error-log tail contained repeated `OSError: Resource deadlock avoided` tracebacks at the CLI console write, after the durable stopped event had already been written.
An output failure therefore prevented the normal cleanup/break path and caused the configured unsuccessful-exit retry policy to launch another process.
The physical cause of the descriptor error remains unknown; this is not evidence of a resolved disk or sleep problem.

Synthetic subprocesses reproduced the failure before the fix: two failing tests.
The validated fix isolates event-console failures from the authoritative journal and STOP cleanup.
Direct descriptor writes also avoid retaining failed buffered output for a shutdown retry.
The isolated full suite passed 528 tests after supplying both existing ignored sample-data inputs; the active checkout subsequently passed the same 528 tests.
Two earlier full-suite attempts had ten fixture errors each, first for the sample archive and then for the independent SPY CSV; these were environment prerequisites, not passing runs.
An intervening command used the root checkout before the new test file had been copied and collected no tests.

The tested source was installed atomically at 08:24:41 UTC.
The existing launchd retry then exited with code 0; observations at 08:25:10 and 08:26:09 UTC both showed 519 runs, not running, and last exit code 0.
No manual restart, service-definition edit, STOP removal, model request or order submission was made during this maintenance.
The lifecycle correction is versioned in commit `34f10204c1f1517b23c3db3fbd56a0cb323d5345`.
The strategy, prompt, model, configuration and risk limits remain frozen.

STOP's modification time remains November 23 at 18:08:22.092664 UTC.
Final readiness still requires review: no worker, no worker-owned idle-sleep assertion, closed lid, STOP present and an unmatched process manifest after exit.
The Mac was on AC power at that observation.
A fresh stopped heartbeat or recently refreshed news status must not be interpreted as a healthy trading worker.
The journal's runtime halt field was null; that does not override the separate STOP marker.
A separately controlled resumption still requires resolving STOP ownership and checking operational readiness.

## Reconciled paper evidence

Fresh account identity and reconciliation checks passed: zero positions, zero open orders, zero pending intents, zero cash difference and a USD 2,000 paper sleeve.
The journal contains no order intents, broker order acknowledgements or filled orders.
The 44 unique completed model decisions are still all HOLD, referenced by 263 proposal events including 219 repeats.
November 30 had zero model decisions, which is not an additional HOLD decision.
Three failed subscription requests remain in the November 3 setup record; no new requests or quota-exhaustion evidence were found.
Stored successful attempts do not prove present subscription availability, and no paid fallback was enabled.

Fifteen exported accounting closes now exist, all with zero observed cost-stressed P&L and zero recorded fill cost.
November 23 was finalized only on November 30 at 08:31:06.185587 UTC; November 30 was finalized at 21:34:29.226138 UTC.
Retain those observation times rather than backdating knowledge of their closes.
November 23's local state flag alone is insufficient: the independent attendance audit still classifies its session as incomplete.

All 18 elapsed trial sessions require coverage review: 15 incomplete and three missing (November 24, 25 and 27).
No elapsed session is certified complete.
December 1 and 2 are the remaining scheduled sessions, not missing closes at this pre-open inspection.
November's 15 recorded rows form only a partial accounting segment: 0% observed return, USD 0 observed P&L and 0% session-close drawdown.
Complete-month compounded return, profitable-month count, 10%-target-hit count and worst month are unavailable.
This evidence does not establish trading skill, executable fill quality, intraday drawdown or a live-deployment case.
Research/subscription spending is not deducted from trading P&L.

November 30 logged 201 flat events, 201 stopped events and two transport-error needs-attention events during the session.
The first logged event was 14:46:57.791331 UTC and the last 20:31:53.397121 UTC, leaving opening and closing gaps of 1,017.79 and 1,686.60 seconds.
Seven event gaps exceeded 120 seconds; the maximum was 3,808.50 seconds.
Flat events are not executions, and repeated launches did not produce continuous attendance.

## Frozen comparison and provenance

A new private immutable IEX minute snapshot extends the existing reference through the closed November 30 session, within the registered November 4 to December 2 evaluation window.
All 17 earlier SPY reference rows remain unchanged.
November 30 has 390/390 reference minutes, two whole shares, USD 1.385552 modeled round-trip cost and a -0.0312776% independent-day sleeve return.
The reference resets to USD 2,000 each day, allocates at most 95% with the declared USD 1 reserve, and charges max(USD 0.40, USD 0.0035/share) plus 2 bp per side.
It is a retrospective price comparison, not a broker fill or a compounded portfolio.
Across the 18 reference sessions there are 6,838/6,840 minutes; the retained November 11 and 16 interior gaps remain visible.
No missing minute was filled, prior reference replaced, or historical holdout queried.

| Evidence | SHA-256 |
| --- | --- |
| Immutable reference | `1bafa8106b2ff5a49694bc3de0545b67ff3112665a1a89dfcc061a580f25be04` |
| Full trial calendar | `cff467bd2358203e75e473a7c555f51edc92e6b79046a3dd73e5a7a56d549885` |
| Final accounting state | `1b0f1c922af1cf265ac37de76998d20f3051add4274f4373f10a11ccd70a2506` |
| Exported sessions | `6a4c1e7e66ec0e693851600cf3510ec811042a5c624fdf7342b37b44f1ea84cc` |

Private source files, account identifiers and raw news are excluded from Git.
The original historical 44 base and 440 sensitivity runs remain blocked by unresolved data evidence; no new strategy results are claimed.
Preserve losing trials, original inputs, the 10 bp validation gate and the protected 2025+ historical holdout.
