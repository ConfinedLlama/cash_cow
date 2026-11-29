# Historical close investigation: joint trade conditions

Recorded at 2026-11-29T08:11:25.507410+00:00.
This is a new offline interpretation of responses collected November 26, not information observed in 2020 or supplied to the running model.

The historical validator still blocks the v4 experiments.
The proposed improvement is evidence organization: retain tape and combined sale conditions before deciding whether a returned price can explain a daily close.
No source price, validation threshold, strategy or holdout boundary changes.

## Reproducible evidence

Ran `cash_cow.intraday.trade_audit` against the unchanged private November 26 manifest before and after audit version 1.1.
Manifest SHA-256: `bdf3fafcbea1b2b8d86513948d9734f319d52f77dbed717fc2570cfbf4723b1c`.
The before/after comparison preserved every original per-probe field, including counts, pagination status, intervals and response hashes.
Both bounded SIP responses have complete pagination and no missing tape or condition fields.
Every returned record is labelled tape B.
The command does not establish unique trade identities or independently authenticate vendor metadata.

| March 12, 2020 UTC interval | Returned records | Contains I | Contains T | Contains either I or T | Contains 6 |
|---|---:|---:|---:|---:|---:|
| 19:59:59 inclusive to 20:00:00 exclusive | 775 | 108 | 0 | 108 | 0 |
| 20:00:00 inclusive to 20:00:01 exclusive | 241 | 14 | 165 | 169 | 2 |

Counts overlap: ten boundary records carry both I and T.
Subtracting the union leaves 667 pre-close and 72 boundary records without either label, not certified eligible closing trades.
The two boundary records carrying 6 also carry the regular-sale space condition.
The complete metadata groups remain private; this report publishes only diagnostic aggregates.

Pre-close response SHA-256: `693f3bbb5ea29d5394a4d7bcc6a88f117a97e4b671c1f718881c0191b27af850`.
Boundary response SHA-256: `91e90bd422483621525f774a17b71ba01421aad1c6ef40734f42d2196664f95e`.

## What this supports

The current [Alpaca aggregation documentation](https://docs.alpaca.markets/us/docs/market-data-faq) applies the strictest combined condition rule.
It describes I as odd lot with no price update, T as updating minute prices but not daily prices, and 6 as a market-center closing trade that can update prices.
M, the market-center official-close condition, and 9, the corrected consolidated-close condition, have different rules.
These are current documented rules, not a verified reconstruction of the rules or correction history applied to the historical snapshot.

Consequently, taking the last returned trade, treating all trades at the boundary as a closing auction, or selecting the price nearest the reference would be unsupported.
The 667 and 72 counts are investigation subsets only.
No M or 9 condition appears within these two seconds; absence in a tiny window says nothing about their presence elsewhere in the session.
The earlier comparison found 48 records near the secondary reference and none near the cached daily close, but that alone still does not adjudicate which close is correct.

## Validation and remaining blocker

The focused synthetic suite passed 22 tests; the full suite passed 523 tests in 16.39 seconds.
Tests cover joint combinations, tape separation, unknown metadata, empty responses, malformed values, unchanged inputs and sanitized CLI failure output.
These tests and counts are not backtest returns.
The three historical price-input hashes still match the retained November 25 close audit.
No new market-price request was made for this analysis, and the historical 2025+ holdout remains untouched.

The next evidence requirement remains an independently identified official close, historical aggregation semantics and relevant corrections across a sufficient session interval.
Any reconstruction must preserve original prices, identify its source/version and be evaluated as a separate data treatment across all discrepancies, including cases it makes worse.
The 44 base and 440 sensitivity runs remain blocked; there is no newly validated strategy or monthly-return evidence.
