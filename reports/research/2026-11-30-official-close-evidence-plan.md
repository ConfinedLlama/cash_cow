# Closing-price adjudication: exchange definition and matching trades

Recorded at 2026-11-30T08:07:41.086859+00:00.
This is exploratory historical-data research after observing discrepancies, not an independent strategy test.
The existing validation gates and all original prices remain unchanged.

## New bounded cross-check

The retained March 12, 2020 trade probes were joined to the same cached daily close and secondary Yahoo Close used in the November 26 analysis.
The comparison retains the exact original predicate, `abs(trade_price - close) < 0.010001`, including its floating-point tolerance.
Condition membership is evaluated on the same matching records, not on independently summed marginal counts.
The source file hashes match the earlier audit, and the new matching totals exactly reproduce its 4 and 44 reference matches and zero daily-close matches.

| UTC half-open probe interval | Reference-price matches | Matching records carrying I or T | Matching records carrying 6 |
|---|---:|---:|---:|
| 19:59:59 to 20:00:00 | 4 | 1 | 0 |
| 20:00:00 to 20:00:01 | 44 | 30 | 2 |

Thus 31 of the 48 reference-matching records carry I or T.
The remaining 17 are not thereby certified official-close observations.
The two condition-6 records share one reported venue code and one price and are both within the reference tolerance.
That is useful vendor-record agreement, but it does not identify the primary exchange, establish unique executions or exclude subsequent corrections.
No raw prices, venue/trade identifiers or licensed records are published here.
Private aggregate output is `.local/daily/2026-11-30-evidence/reference-condition-crosscheck.json`.

The [Alpaca aggregation rules](https://docs.alpaca.markets/us/docs/market-data-faq) distinguish minute and daily updates and apply the strictest combined condition.
I excludes price updates; T can update minute prices but not daily prices; 6 denotes a market-center closing trade.
The current documentation does not establish the exact historical implementation or whether the two records determine the official close.
A price match alone remains insufficient.

## Primary-exchange evidence and revised acquisition requirement

The [NYSE October 1, 2018 explanation](https://www.nyse.com/data-insights/product-innovation-nyse-arca-official-closing-price-calculation) describes a primary-exchange auction as the usual source of the official close for liquid instruments.
For Arca ETPs without an eligible auction, it describes a different method combining last-sale information with the time-weighted NBBO midpoint from the final five minutes.
The related [NYSE implementation article](https://www.nyse.com/network/article/nyse-arca-closing-auction-enhancements) identifies the June 4 introduction and explains that the weighting depends on when the last sale occurred.
This establishes that last trade, vendor daily close and exchange official close need not be identical concepts.
It does not establish that SPY used the fallback on March 12, 2020; no such claim is made.

The [NYSE Arca EOD ETF product catalogue](https://www.nyse.com/data-products/catalog/nyse-arca-eod-etf-report) describes closing-trade and quote statistics and provides a purchase link.
It is a concrete source to investigate, not evidence that this account has access, that the needed 2020 dates are covered, or that its fields include every required correction.
No purchase, subscription, raw sample download or request covering the protected holdout was made.

Before any price replacement, acquire a date-bounded official record for the discrepant session and verify its definition, primary listing venue, auction/fallback status, adjustment basis and correction vintage.
A fallback reconstruction, if applicable, requires the documented quote inputs and effective rules; more trade prints alone would not supply them.
Match any trade-based interpretation to the venue and historical eligibility rules, retaining corrections rather than selecting the most convenient matching price.
Record source URL/product, request bounds, observation time, response hash and entitlement/coverage limits.
Do not silently reuse an older generic rule document across a period containing methodology changes.

## Acceptance boundary and validation

This is an evidence acquisition plan, not an approved data repair or a new trading candidate.
Keep the existing 10 bp discrepancy gate and evaluate any separately versioned treatment across every original discrepant date plus previously passing dates.
Report newly introduced discrepancies as well as resolved ones; never select a treatment using strategy returns or the 10% monthly target.
No strategy may pass solely because the secondary reference agrees with one condition-labelled print.

The retained manifest passes the offline trade audit, with 775 and 241 records and complete pagination for those two seconds only.
Manifest SHA-256: `bdf3fafcbea1b2b8d86513948d9734f319d52f77dbed717fc2570cfbf4723b1c`.
All three historical price-input hashes still match the retained November 25 audit.
The focused trade, close and calendar-report suites passed 41 tests in 1.51 seconds.
No production code or test fixture changed; no full-suite rerun is claimed today.
The protected historical 2025+ holdout remains untouched.
The 44 base and 440 sensitivity runs remain blocked pending sufficient data evidence, with missing-minute and date-boundary issues also unresolved.
