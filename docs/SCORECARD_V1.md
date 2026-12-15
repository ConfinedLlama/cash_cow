# Paper progress scorecard v1

Registered November 15, 2026 before fetching reference prices. This is an
evaluation/reporting change, not a trading signal or change to paper_ai_v1.

Keep all scheduled sessions starting November 4, including missed and blocked
days. Show actual paper accounting returns alongside cash (zero interest) and
a hypothetical SPY regular-session reference. For each day independently,
start with USD 2,000, buy whole shares at the opening minute's open using at most
95% allocation minus a USD 1 reserve, sell at the last regular minute's close,
and subtract max(USD 0.40, USD 0.0035/share) plus 2bp of notional on each side.
The reference resets capital daily: do not sum or compound its daily returns
and label them a realized portfolio. It is not a buy-and-hold benchmark.

Use raw IEX one-minute bars, matching the trial feed. Endpoint minutes must
exist exactly; do not substitute later opens or earlier closes. Missing or
invalid evidence stays unavailable. No market-price data before trial start
or beyond December 2 (the original twenty-session window) may be fetched by
this tool. Require sessions to have closed at least fifteen minutes earlier.
Preserve fetched snapshots privately, including receipt time and source hash.
These retrospective reference bars cannot become historical model inputs.

Report unique model decisions separately from repeated polls, submitted orders
separately from fills, and coverage separately from accounting return. Broker
reconciliation and service health remain separate checks. Frozen strategy
success requires evidence of actual fills and reliable coverage; do not infer
skill from cash outperforming SPY on days the computer slept. Full-month
performance remains unavailable until independently verified complete months.

The SPY reference uses bar prices, not executable bid/ask quotes or simulated
broker fills. The stress model does not capture market impact, timing,
queue priority or all real-world fees. Subscription/hosting costs are separate.
No new brokerage orders, model calls, or runtime changes are made by this tool.

Usage (new private destination each fetch):

```sh
.venv/bin/python -m cash_cow.paper.scorecard --fetch data/research/scorecard-YYYYMMDDTHHMMSSZ.json --calendar PATH
.venv/bin/python -m cash_cow.paper.scorecard --snapshot data/research/scorecard-YYYYMMDDTHHMMSSZ.json --calendar PATH
```

Only aggregate returns/costs and source hashes may be published. Raw bars,
account identifiers and private telemetry stay out of Git.

November 15 correction (output version v1.1): supply an independently captured
full twenty-session calendar in the format documented in AI_PAPER_TRIAL.md.
The original implementation used the union of price and accounting dates and
could omit a day missing from both. All elapsed scheduled days now remain in
the scorecard, with missing data explicitly unavailable. Reference intervals
must match this calendar; future/out-of-window accounting rows are rejected.
Old price snapshots remain readable and are not rewritten. Pricing, allocation
and cost assumptions are unchanged. Attendance comes from the calendar audit,
including unresolved exposure and operational errors; it is not certification
of complete market-data coverage or profitability.

November 16 execution measurements: cumulative fills count once per order,
including canceled partial fills. Gross turnover is total buy plus sell filled
notional divided by initial sleeve capital (not halved or annualized). Modeled
fill costs use the existing per-order stress formula, not broker-reported fees.
Signed quote shortfall compares cumulative average fill price with saved ask
for buys and bid for sells; positive means worse execution. It is weighted by
eligible reference notional. Quotes must pass the configured age bound at
intent creation. Missing/invalid quotes are counted separately and excluded;
zero eligible fills yields unavailable, never zero bps. Exits often have no
saved reference quote. This metric includes price movement since submission;
it is not an estimate of market impact or true live slippage. Broker identity,
cash and position reconciliation remain independent checks.


November 18 decision attribution: every elapsed calendar row now includes
unique AI record counts, pending/failed/completed statuses and completed
BUY/EXIT/HOLD counts from the integrity-checked decision audit. Repeated
proposal polls and setup requests do not count. A valid archive with no
records for that day shows zero decisions, not HOLD; failed or inconsistent
evidence shows unavailable. This is stored-record evidence, not complete
session attendance, actual fills or proof that no opportunity existed.


November 19 correction: decision labels now come from the frozen AI response
schema. The initial per-session join incorrectly used SELL instead of EXIT,
which would have made a valid EXIT record unavailable. Broker order sides
remain buy/sell; model decisions remain BUY/HOLD/EXIT. Contract tests pass
actual decision-audit output through the scorecard for all three model actions.
Previously observed HOLD counts and benchmark prices are unchanged. No prompt,
configuration, order side or running decision/execution behavior was altered.


November 28 coverage fields (output version v1.2): each observed reference now includes `expected_minute_count` and `missing_minute_count` alongside `minute_count`, including when its opening or closing boundary is absent.
The expected grid follows the registered calendar: 390 minutes for a normal session and 210 for a 13:00 close.
Missing interior minutes do not change the frozen endpoint-only return calculation or trigger price filling; they remain visible as coverage limitations.
A missing minute can reflect the selected IEX feed and trade eligibility, not necessarily a provider outage or missing consolidated-market trading.
An absent session snapshot still has unavailable coverage rather than a fabricated zero count.
These fields do not establish quote coverage, intraday drawdown, executable prices or continuous service attendance.
Old private snapshots remain readable and unchanged, and all prior return/cost calculations are preserved.

## December 9: refuse inconsistent reporting snapshots (v1.3)

The CLI previously could publish accounting from one state snapshot together with executions, health or attendance from a later state.
A synthetic child-process CLI reproduction changed a session flag after accounting was read and still received a successful JSON report with differing state hashes.
The report now requires matching state hashes across accounting coverage, execution counts, health and attendance, and matching event hashes between the health and attendance audits.
It also rechecks state, accounting-export and event file hashes immediately before rendering.
An observed change, missing provenance or unverifiable attendance evidence raises a sanitized retry/reconcile error before any scorecard JSON is printed.

Expected incomplete/missing-session findings remain reportable; their losses and unavailable returns are preserved.
The fixed calendar, reference prices, cost assumptions and all stable-input per-session results are unchanged.
The regression suite runs the real CLI parser, file loaders, audits and renderer against synthetic files, with network access prohibited and deterministic writes injected between reads.
It covers changes after accounting, health and attendance, plus an unchanged loss-bearing snapshot with missing dates.

This is a best-effort consistency check, not a transaction or file lock.
A write after the last check, or a change reverted between reads, may escape detection.
The decision archive remains separately integrity-audited; this check does not establish atomicity across all decision/news/configuration files or certify broker state.
No runtime strategy source, model prompt, configuration, STOP marker or private telemetry is modified by the report.

## December 15 decision and scorecard consistency checks (v1.4)

A synthetic CLI run appended an unmatched proposal immediately after the decision audit.
Health and attendance agreed on the newer journal, so the old scorecard reported verified decision integrity with zero proposal events.

The scorecard now rebuilds the decision manifest from the shared journal and subscription ledger hashes and the current decision files.
It checks whether the decision directory appeared or disappeared, including an empty directory.
Health and attendance must agree on the complete set of hashed sources, including news status and subscription usage.
Before returning a report, the command rechecks those sources, the accounting export, calendar, reference snapshot and configuration.
Changes to the recorded bytes alone can trigger review even when the decoded values are identical.

On a detected mismatch the CLI stops before printing scorecard JSON.
Stable missing subscription evidence still permits reporting available accounting losses with decision attribution marked unavailable.
Synthetic CLI tests cover ten additional changes between reads, a stable loss with no ledger and a stable decision archive with repeated proposal polls.
No input data is rewritten.

Sequential reads cannot detect every write after a file's final check or a change reverted between checks.
The checks establish consistency of observed bytes only.
They do not authenticate providers, certify strategy performance or independently reconcile the broker.
The frozen reference, session window, costs and stable-input return calculations are unchanged.
