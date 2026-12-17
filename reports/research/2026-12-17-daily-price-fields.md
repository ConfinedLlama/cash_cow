# Which SPY daily prices disagree?

The 20 days previously flagged for a closing-price difference above 10 basis points had no equally large differences in their opening, high or low prices.
This makes a uniform price multiplier across the four daily fields a poor explanation at the observed precision.
The comparison cannot establish which close is correct.

## Method

At 01:33:03 UTC on December 17, I recorded the diagnostic plan against commit `a88863d` before running this comparison.
The local plan has SHA-256 `1de212106ce731279b58e03b5ef013d2d189dce17433738ba3e0751571e3c90f`.
The 20 discrepancies and the earlier [minute range diagnostic](../../docs/HISTORICAL_CLOSE_RANGE_AUDIT.md) were already known.
This retrospective check uses all 2,264 scheduled sessions in the retained 2016-2024 SPY cache.
It does not test a trading rule or use the historical holdout.

For each of the four fields, calculate `(Yahoo unadjusted field / Alpaca raw daily field - 1) * 10000`.
Count a difference only if its absolute value exceeds 10 basis points.
Group by the original daily close criterion, using the other 2,244 sessions as descriptive controls.
If one constant multiplier explained all four observations on a day exactly, the four ratios would coincide.
The common-direction check is a necessary condition for that exact explanation on a flagged day, and passing it alone would be insufficient.
Different rounding, aggregation or record corrections could affect individual fields.
The data do not identify which mechanism applies.

| Test | Flagged sessions | Other sessions |
|---|---:|---:|
| Sessions compared | 20 | 2,244 |
| Opening difference above threshold | 0 | 21 |
| High difference above threshold | 0 | 7 |
| Low difference above threshold | 0 | 8 |
| Closing difference above threshold | 20 | 0 |
| All four above threshold in one direction | 0 | 0 |
| Yahoo close outside the Alpaca daily range | 0 | 18 |
| Alpaca close outside the Yahoo daily range | 0 | 11 |

On the control dates, 2,212 had no other fields above threshold, 28 had exactly one and four had exactly two.
Each field can count the same date, so 36 field differences represent 32 distinct control dates.
The range checks include both endpoints and use no tolerance.
Small differences on control dates can cross a range boundary.
On the 20 flagged dates both closes were inside both daily ranges, so range membership cannot select the official close.

## Reproduction and limits

Run `.venv/bin/python -B -m cash_cow.intraday.daily_field_audit` with the original private cache.
The command checks paired dates, positive prices, internal ranges and the original list of flagged dates.
It verifies the bytes used and rechecks three data and three manifest hashes.
The output contains aggregate counts and the flagged dates without raw price series.
An independent calculation parsed the verified CSV bytes separately and used decimal cross multiplication to reproduce all dates and counts.

The command retained the existing issues and returned review status with exit 2.
No bar was replaced, no validation threshold changed and no simulated performance was generated.
For the next check, prioritize independent closing auction records and corrections on these 20 dates while retaining the controls.
