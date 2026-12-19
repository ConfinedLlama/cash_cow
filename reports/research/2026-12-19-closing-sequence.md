# The last closing trade does not resolve the SPY disagreements

The earliest condition 6 price matched Yahoo alone and the latest matched Alpaca alone on 11 of the 20 disputed days.
That pattern was more common on comparison days, occurring on 16 of 20.
A rule that simply picked the last such price would still miss the Alpaca daily close on nine disputed dates.
Keep all 20 discrepancies open.

## Question and evidence

At 02:06:27 UTC on December 19 I recorded the ordering question, the two directions to count, the rounding rule, the tie policy and the two 2016 dates to inspect.
The plan reused the [December 18 sample](2026-12-18-closing-prints.md) and its previously observed prices.
The retrospective question was whether time order distinguished large disagreements from ordinary differences between the two sources.
The sample covers the 20 raw SPY daily close differences exceeding 10 basis points in 2016-2024 plus the next unused unflagged session in the same year for each, matched chronologically.
Controls can differ by less than the threshold.
The pinned probe manifest has SHA-256 `c88170c47e9d9d17e7a1714fa3fbb4cbce0ad85ee40a1c1208830de1e6bcaacb`.

Run `python -m cash_cow.intraday.closing_prints <private-manifest>` with the bound daily files and saved [SIP trade responses](https://docs.alpaca.markets/us/reference/stocktrades-1).
Version 2 checks coverage, pagination and source hashes before accepting the original groups and a new sequence table.
It uses the first second starting at each scheduled close and excludes the next second.
For each session compare the set of prices at the earliest and latest condition 6 timestamps across all venues with both raw closes, rounded half up to a cent.
All records at an identical instant enter the same set, preserving nanoseconds.
Missing condition 6 evidence has its own category.
The [provider's condition table](https://docs.alpaca.markets/us/docs/market-data-faq) distinguishes a market center closing trade (6), an official close (M) and a corrected consolidated close (9).
Other conditions can also affect bar eligibility.

## All observed transitions

| Earliest match | Latest match | Disputed dates | Controls |
|---|---|---:|---:|
| Yahoo only | Alpaca daily only | 11 | 16 |
| Yahoo only | Yahoo only | 6 | 2 |
| Yahoo only | Neither | 3 | 0 |
| Neither | Both | 0 | 2 |
| Alpaca daily only | Yahoo only | 0 | 0 |
| Total | | 20 | 20 |

There were 68 qualifying records on disputed dates and 75 on controls among 14,302 records of all types.
No session lacked either close or condition 6 observations.
Each session had at least two distinct timestamps and a price that recurred at different times.
There were no ties in time within any session.
Fourteen disputed days and eighteen controls had multiple prices.
The first and last prices agreed on six disputed dates and two controls.
The two daily sources agreed to a cent on just two controls, both in the neither-to-both row.
On February 29, 2016 the match went from Yahoo only to Alpaca only.
On March 1 it went from neither to both.
Each had four separate timestamps and two prices.

An independent decimal calculation with integer nanoseconds reproduced the transitions and denominators.
The integrated audit matched the original groups, hashes and blocking issues at 02:14:46 UTC.
The CLI retained exit 2 for unresolved input defects.
All 66 closing-print and trade-audit tests passed, including synthetic ties and a one-nanosecond separation.

## Limits

This comparison uses a selected sample, a short observation interval and two series with a common provider for the probes and one daily close.
A timestamp does not establish venue precedence, auction status, correction history or a tradable price.
The next evidence needed is the listing venue's date-specific original and revised official close record.
No prices were replaced, no 2025 or later historical prices were examined and no performance or execution costs were estimated.
