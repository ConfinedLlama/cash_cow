# paper_ai_v1: original twenty-session closeout

The original November 4 to December 2, 2026 evaluation window has elapsed.
It produced **zero complete-attendance sessions and zero trades**: fifteen sessions were incomplete and five were missing.
The operational pilot did not establish usable execution or strategy-performance evidence.
This is not evidence that the underlying trading rule is profitable or unprofitable; it is evidence that this deployment did not complete the planned evaluation.

The [sanitized closeout JSON](paper_ai_v1_closeout_2026-12-03.json) records every original date, accounting availability, unique decision counts, independent-day reference and source hashes.
It is a dated observation, not permission to overwrite later evidence or erase earlier reports.
Any later correction must use a separately dated artifact with a reason and source comparison.
Raw prices, news, account identifiers and private telemetry remain excluded from Git.

## Full denominator and observed results

| Measure | Result | Interpretation |
| --- | --- | --- |
| Scheduled/elapsed sessions | 20/20 | Original dates retained; no replacements |
| Incomplete sessions | 15 | Accounting rows exist, but attendance is insufficient |
| Missing sessions | 5 | November 24, 25, 27 and December 1, 2 |
| Complete-attendance sessions | 0 | No complete-session strategy comparison |
| Unique completed AI decisions | 44 HOLD | Decisions occurred on five dates; absent decisions are not HOLD |
| Proposal journal events | 263 | Includes 219 repeats, not 263 decisions |
| Order intents / acknowledgements / filled orders | 0 / 0 / 0 | No realized execution-quality sample |
| Recorded partial accounting | USD 0 P&L, 0% observed return | Fifteen incomplete November closes only |
| Recorded modeled fill costs | USD 0 | No fills; research/subscription costs excluded |
| Recorded session-close drawdown | 0% | Not intraday drawdown or a verified risk profile |
| Complete-month return and monthly success statistics | Unavailable | No verified complete calendar month |

Full-month compounded return, profitable-month count, 10%-target-hit count and worst month are intentionally null in the closeout artifact.
Missing paper returns are null, never zero.
Fill rates, rejection rates and executable slippage are unavailable without orders; a zero denominator is not a perfect execution score.
No funded results or funded-deployment approval follows from this pilot.

## Final reference acquisition

The final December 2 session closed December 3 at 05:00 Singapore, and the fifteen-minute reference eligibility delay had elapsed before today's fetch.
The fresh independent calendar still contains exactly the original twenty sessions.
All nineteen earlier SPY reference rows match yesterday's snapshot.
December 2 has 390/390 minutes and an independent-day sleeve return of +0.0199641%, after USD 1.390718 modeled cost for two whole shares.
The paper return for that same day remains unavailable because there is no accounting close.

The twenty reference sessions contain 7,618/7,620 minute bars; November 11 and 16 retain one missing interior minute each.
Each day resets to USD 2,000 and sizes whole shares with USD 1,899, charging max(USD 0.40, USD 0.0035/share) plus 2 bp per side.
Raw IEX minute opening/closing prices are not executable quotes or broker fills.
These independent-day values are not compounded into a portfolio or used to infer outperformance from missed sessions.

The final ignored reference is `data/research/scorecard-20261203T0801.json`.
Its SHA-256 is `9e212f0bd3b147e492456b897d1526cca37465c54b42998292affbc58573d6d2`.
The full calendar SHA-256 is `e988900e196fc33cf4d3f3af89eb69bb97954bdd61ec42110383ae9db9afcb7e`.
The closeout also binds accounting state, exported sessions, configuration and decision-manifest hashes.
The protected historical 2025+ holdout was not queried; this is the explicitly registered prospective trial reference window.

## Service and account at closeout review

At December 3, 08:00:25 UTC, authenticated read-only broker checks passed identity and reconciliation, with USD 2,000 sleeve cash and no positions, open orders, pending intents or cash discrepancy.
The installed service still selects `paper_ai_v1`; launchd shows 519 launches, last exit code 0 and no running worker, unchanged from the December 1 fix outcome.
STOP retains its November 23 modification time.
The state, journal, subscription ledger and news-status hashes match the preceding final audits.
No manual restart, state repair, STOP removal, order or model request occurred during this closeout.

The last stopped heartbeat and collector status were approximately 47.59 hours old.
Readiness observed an open lid and AC power, but no worker-owned caffeinate assertion and an unmatched post-exit process record.
The runtime halt field is not a substitute for the persistent STOP marker or independent readiness checks.
The archive retains three failed November 3 setup requests and 44 completed market decisions, with no new quota-exhaustion evidence.
Current model access was not freshly tested; stored attempts do not prove present availability.

The news archive remains at 19,087 revisions for 19,029 articles, with 53 multi-revision articles and a last observed revision on December 1 at 08:11:56 UTC.
Integrity passed, but the collector is stopped and coverage is stale.
No later primary-source facts were retroactively inserted into the frozen packets.

## Decision and next work

Do not promote this trial to funded trading or select a strategy from these incomplete results.
Do not extend its denominator, alter the prompt to force BUY, or replace failed dates with later sessions.
The evaluation window ended December 2; the separate runtime configuration end date remains December 31 and does not implement an automatic twenty-session stop.
The existing STOP remains in place and its ownership must be resolved before any separately controlled resumption.

The next useful step is an operationally reliable prospective evaluation, not optimization against these zero-trade results.
Before activating any next version, specify its dates, unchanged comparison/cost rules, data-availability criteria and treatment of missing sessions, then verify actual worker ownership, power, continuous collection, broker reconciliation and model access.
No new version, dates, request budget or activation is authorized by this closeout itself.
Until then, use the retained final reference for offline reporting instead of silently adding December 3 or later prices to v1.
Any deliberate revision audit should create a new snapshot and report changes explicitly.
Daily engineering/research maintenance remains authorized through December 31, separately from this closed evaluation window.

Validation today: 81 focused attendance, scorecard and daily-report tests passed in 0.61 seconds.
The actual calendar, scorecard and consistency checks verified twenty elapsed rows, five null missing returns, zero fills and nineteen unchanged prior references.
No production source changed and no new profitability experiment was run.
