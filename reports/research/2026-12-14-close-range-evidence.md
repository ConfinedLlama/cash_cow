# Daily-close range evidence across cases and controls

Observation started at 2026-12-14T08:10:24.521524+00:00 and completed at 2026-12-14T08:10:27.397575+00:00.
This is a retrospective data-quality investigation of retained 2016-2024 inputs, chosen after reviewing earlier discrepancy findings.
It is not a strategy test or a claim about information available on the historical dates.

## Result and decision

Observed minute ranges do not identify either daily-close source as uniformly correct.
Among the 20 original discrepancies, each source has one close outside the entire observed regular-session envelope on a different complete session.
The corresponding daily and reference closes both lie inside the closing-boundary minute on each of those two dates.
The 2,244 within-threshold controls also include outside-envelope observations, so this feature alone cannot distinguish the original discrepancies or justify a repair.
The original 10 bp gate, all 20 discrepancies, all 104 missing minutes and the 12 exchange-local boundary rows remain unchanged.
The 44 base and 440 sensitivity runs remain blocked and unexecuted.

The new [range diagnostic](../../docs/HISTORICAL_CLOSE_RANGE_AUDIT.md) complements the [November 25 endpoint comparison](2026-11-25-close-definition-check.md) and [November 30 official-close evidence plan](2026-11-30-official-close-evidence-plan.md).
Earlier work compared endpoint closes and a narrow two-second trade sample.
This analysis measures where each daily comparison price falls within all observed regular-session minute ranges and includes every previously passing date as a descriptive control.

## Comparison definition and complete results

A containing minute satisfies `low <= comparison_price <= high` using the stored precision and no price tolerance.
The entire observed envelope runs from the minimum regular-minute low to the maximum regular-minute high.
An envelope can contain a price that lies in none of the individual observed minute ranges, although that did not occur in this retained comparison.
Small stored-value differences can change exact range membership without exceeding the unchanged 10 bp discrepancy threshold.
The daily and reference labels mean retained Alpaca daily close and retained Yahoo Close respectively.
The group predicate is `abs(reference / daily - 1) * 10000 > 10` on all 2,264 sessions.

| Measurement | Original discrepancies | Within-threshold controls |
|---|---:|---:|
| Sessions | 20 | 2,244 |
| Sessions with every scheduled regular minute | 16 | 2,240 |
| Missing regular minutes | 56 | 48 |
| Exact final regular minute available | 20 | 2,243 |
| Exact closing-boundary minute available | 20 | 2,243 |
| Daily close inside at least one regular-minute range | 19 | 2,218 |
| Reference close inside at least one regular-minute range | 19 | 2,196 |
| Daily close outside entire observed regular envelope | 1 | 26 |
| Reference close outside entire observed regular envelope | 1 | 48 |
| Daily close inside exact final regular-minute range | 9 | 2,022 |
| Reference close inside exact final regular-minute range | 14 | 1,910 |
| Daily close inside exact closing-boundary-minute range | 17 | 2,243 |
| Reference close inside exact closing-boundary-minute range | 18 | 1,986 |
| Latest daily-containing range ends before final regular minute | 10 | 196 |
| Latest reference-containing range ends before final regular minute | 5 | 286 |

All sessions have some observed regular-minute evidence, so no whole-session envelope is unavailable.
The final and boundary availability counts are separate and do not imply that their missing observations occur on the same date.
Counts of containment use the full group denominator and never count a missing exact bar as a successful match.
The controls are previously inspected observations from the same sources, not an independent holdout or a new accuracy benchmark.
No statistical significance or population error rate is claimed.

## All 20 original discrepant dates

Offsets below are whole minutes between the latest containing regular bar's end and the scheduled close.
Zero means the comparison price lies within the final regular-minute range.
The offset is not an execution timestamp, the age of an official close or proof of a stale price.
A high-low interval does not prove that a transaction occurred at every price within it.
The final column reports membership in the exact minute beginning at the scheduled close, in daily/reference order.

| Session | Missing regular minutes | Daily offset | Reference offset | Boundary range daily/reference |
|---|---:|---:|---:|---|
| 2016-02-29 | 0 | Outside observed envelope | 0 | yes/yes |
| 2018-03-29 | 0 | 22 | 136 | yes/no |
| 2018-06-27 | 0 | 2 | 0 | yes/yes |
| 2018-10-11 | 0 | 0 | 46 | yes/yes |
| 2018-12-26 | 0 | 0 | Outside observed envelope | yes/yes |
| 2020-03-09 | 14 | 2 | 73 | no/yes |
| 2020-03-12 | 14 | 67 | 0 | no/yes |
| 2020-03-13 | 0 | 0 | 0 | yes/yes |
| 2020-03-16 | 14 | 3 | 0 | yes/yes |
| 2020-03-17 | 0 | 0 | 0 | yes/yes |
| 2020-03-18 | 14 | 8 | 0 | no/yes |
| 2020-03-20 | 0 | 0 | 0 | yes/yes |
| 2020-03-23 | 0 | 0 | 0 | yes/yes |
| 2020-03-24 | 0 | 5 | 0 | yes/yes |
| 2020-03-26 | 0 | 1 | 0 | yes/yes |
| 2020-03-27 | 0 | 9 | 0 | yes/yes |
| 2020-03-31 | 0 | 0 | 0 | yes/yes |
| 2020-06-30 | 0 | 0 | 10 | yes/no |
| 2020-08-31 | 0 | 0 | 265 | yes/yes |
| 2020-09-30 | 0 | 16 | 0 | yes/yes |

On February 29, 2016, the daily close is below the entire observed regular-session envelope while the reference lies within the final regular minute.
On December 26, 2018, the reference is above the entire observed regular-session envelope while the daily close lies within the final regular minute.
Both dates contain all 390 scheduled regular minutes, so those particular observations cannot be attributed to missing regular bars.
Both comparison prices fit the closing-boundary range on both dates, but membership does not establish an auction price, trade identity or correction status.

March 12, 2020 has a 67-minute daily offset while the reference fits the final regular minute.
August 31, 2020 has a 265-minute reference offset while the daily close fits the final regular minute.
The reversed source pattern prevents treating a long offset as a general basis for selecting either provider.
The four incomplete discrepant dates retain all 56 missing minutes already associated with market-wide halts in prior work.
No dates are deleted, imputed or reclassified by this diagnostic.

## Primary-source interpretation and observation times

The public documents below were re-opened during this run and the review receipt was recorded at 2026-12-14T08:09:09+00:00.
This is a newly recorded review time, not the first publication time or a claim that these documents were unseen in prior research.
These sources explain distinctions in close definitions but do not certify any retained comparison price.

[Alpaca's current aggregation documentation](https://docs.alpaca.markets/us/docs/market-data-faq) assigns minute bars by the SIP timestamp truncated to the minute and daily bars by the New York day.
It specifies different update rules by tape, condition and bar type.
Its table allows condition T to update minute prices but not daily prices and allows corrected-consolidated-close condition 9 to update daily prices but not minute prices.
The strictest combined condition governs a trade carrying several conditions.
These documented differences mean a daily close need not be reconstructible from the final regular-minute range alone.
They do not establish which rule, correction or historical implementation produced any observed discrepancy.

[Investor.gov's closing-price explanation](https://www.investor.gov/introduction-investing/investing-basics/glossary/closing-price) distinguishes regular-session closing prices from vendors' after-hours last-trade conventions.
It explains that extended-hours transactions should not update the regular-session close or high-low prices under CTA conventions.
This supports keeping the closing-boundary minute separate from regular-session observations rather than treating all nearby prints as eligible closing evidence.
It does not identify which convention Yahoo applied to the specific retained dates.

[NYSE's October 1, 2018 article](https://www.nyse.com/data-insights/product-innovation-nyse-arca-official-closing-price-calculation) describes the primary-exchange auction as the usual official-close source for liquid instruments.
For Arca ETPs without an eligible closing auction, it describes a fallback introduced in June 2018 that combines last-sale and time-weighted NBBO midpoint inputs.
The article's implementation comparison begins June 4, 2018.
This is not evidence that SPY used the fallback on any date in this table, and the described 2018 change cannot explain a 2016 observation without separate historical evidence.
An official close based on qualifying quote inputs also cannot be certified solely by membership in a trade-bar range.

## Reproduction, integrity and limits

Run `.venv/bin/python -m cash_cow.intraday.close_range_audit` from the repository.
The retained-input command exited 2 and preserved `missing_regular_minutes`, `daily_close_difference_exceeds_10bps` and `minute_rows_outside_local_date_interval`.
Its UTF-8 stdout SHA-256 was `9b6f31f5308fe36af3d7193c8e17baabb85350faf18c681249fe59e28099f4b5`.
The tool checks source and manifest bindings before and after analysis and publishes only aggregate counts, dates, membership flags and time offsets.
No raw prices, quotes, licensed bars or trade identifiers appear in this note.

| Retained input or manifest | SHA-256 |
|---|---|
| Alpaca minute file | `2a4b87ac1c745533cef13e14d76bf639e3e8148e2a29478540706a1dee41be6e` |
| Alpaca daily file | `c164b66481de6ef01294f0eef3e059460cebc635cc060a2335a38a876c906d32` |
| Yahoo reference file | `67371e45a62f59f0dd6ad6c10d220ad5365c8dc6c612003240968f3f2acd26e4` |
| Minute manifest | `a5a3c6165cc53cd33ec10476356f6ee01cf607602bd51995e57c11a2d7ae3b66` |
| Daily manifest | `a3123447840e390a3a4e210ed81600ee1a0d86361fcd0f4eea8c58f0f6c933f6` |
| Reference manifest | `43d952c9600c8ca16f996bba55a93dc137360886afbe836eaec80ef1a937acaf` |

The new diagnostic's 17 tests passed in 1.32 seconds.
The combined range, close, input-audit and daily-validation suites passed 49 tests in 14.07 seconds with `.venv/bin/python -m pytest tests/test_close_range_audit.py tests/test_close_audit.py tests/test_intraday_input_audit.py tests/test_intraday_daily_validation.py -q --tb=short`.
Tests exercise inclusive ranges, unavailable observations, exact endpoints, early closes, daylight saving, malformed inputs, controls, source binding and subprocess CLI output.
The CLI fixture uses synthetic bound CSV and gzip files with a stubbed baseline audit, while the separate retained-cache command above exercises the real input auditor.
No trading experiment, market-data download, historical 2025+ price access or runtime configuration change occurred.
No returns, costs, drawdowns or funded-trade results were calculated.

The evidence requirement remains an independently identified official-close record with the effective venue, auction or fallback method, adjustment basis and correction vintage.
Start by retrieving records for the two complete sessions with a close outside the observed range and the two dates with long offsets.
Any future treatment must still account for all 20 original discrepancies and every control date, preserving newly introduced failures as well as apparent resolutions.
The frozen evaluation plan and original results remain unchanged.
