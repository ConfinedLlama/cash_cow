# Short-session coverage review - November 28, 2026

## Completed calendar session, missing paper observation

November 27 closed at 13:00 New York, or November 28 at 02:00 Singapore.
The original twenty-session trial now has 17 elapsed dates: 14 incomplete and three missing, with November 30, December 1 and December 2 still scheduled.
November 27 is missing entirely from the paper journal/accounting, not a zero-return trading day.
The frozen strategy excludes new entries on shortened sessions, but that rule does not turn absent monitoring into valid attendance.
November 26 was a holiday and is not counted as a missing session.
No future or replacement sessions were added.

## Independent-day reference

The freshly fetched November 27 reference uses all 210 calendar minutes and has a hypothetical return of +0.2289052%, with USD 1.381896 modeled costs and two whole shares.
It starts with USD 2,000 independently each day, allocates at most 95% in whole shares with USD 1 reserve, and charges max(USD 0.40, USD 0.0035/share) plus 2 bp per side.
It is not a broker execution, a compounded portfolio or evidence of strategy underperformance on the missing paper day.
Cash is a zero-interest reference, not an imputed paper return.

| Reference session | Observed minutes | Calendar grid | Missing grid minutes |
|---|---:|---:|---:|
| November 11 | 389 | 390 | 1 |
| November 16 | 389 | 390 | 1 |
| November 27 | 210 | 210 | 0 |

Across 17 reference sessions, 6,448 of 6,450 regular-session grid minutes are present.
This measures stored IEX bars, not consolidated-market completeness or successful runner coverage.
Missing interior minutes can reflect feed activity or trade-eligibility rules; the count alone cannot identify an outage.
The registered return uses exact opening and final-minute endpoints, so interior gaps remain visible without changing the endpoint calculation.
No missing price was filled, no source was substituted and no drawdown estimate was derived from incomplete minute paths.
Absent boundary minutes still produce an unavailable return.

## Reproducibility and validation

The read-only scorecard fetched `data/research/scorecard-20261128T0805.json` with the independently captured full trial calendar.
The private reference snapshot SHA-256 is `8d8b11325894356f93ea84b8bfaa43867320d92acf555e004aa25cb44e8a7643`.
The original snapshot and previous reports remain unchanged.
Before the reporting enhancement, the CLI exposed observed counts but no calendar denominator; the 210-bar short session and the two 389-bar sessions required manual interpretation.
After the enhancement, output v1.2 adds expected and missing counts, including boundary-missing cases.
All 17 existing return, cost, quantity and other session fields were compared exactly before and after; only the new coverage fields differ.
The first 16 session rows in the fresh fetch also exactly match the prior scorecard before adding coverage fields.

Eight synthetic cases cover full and short sessions with complete grids, missing interior minutes, missing opening minutes and empty responses.
They preserve transaction costs, unavailable boundary returns and source immutability.
The focused scorecard suite passed 40 tests in 1.87 seconds; the full suite passed 512 in 30.49 seconds.
The actual post-change CLI reproduced the counts above from the unchanged private snapshot.
These validations concern reporting behavior and provenance, not a profitable strategy.

## Account and service remain separate checks

Read-only reconciliation at 08:04:39.882850 UTC passed with matching identity, zero positions, zero open orders, zero pending intents and zero cash difference.
The sleeve remains USD 2,000 with zero modeled trading costs and no new executions.
Readiness at 08:04:40.015645 UTC found no verified worker, STOP present, no worker idle-sleep assertion, external power and a closed lid with battery at 90%.
The closed-lid observation is current only and does not establish the cause or timing of historical downtime.
The last journal event remains the November 23 stop, and the outstanding restart/STOP-ownership decision remains unresolved.
No stop marker, state, strategy or service was modified.
Only 13 accounting closes through November 20 exist; November 23, 24, 25 and 27 remain unavailable.
Full-month return, profitable months, target-hit months and worst month remain unavailable.
A controlled restart would require the pending decision and ownership to be resolved, then fresh reconciliation and verified process, news and power health.
