# How sensitive are overnight SPY gaps to the price source?

Using both Yahoo fields in place of Alpaca changed 42 of 2,263 gaps by more than 10 basis points.
In 21 pairs the gap switched from positive to negative or vice versa.
Changing only the prior close produced 20 sign reversals, 19 of them outside the 20 dates flagged by the [daily field check](2026-12-17-daily-price-fields.md).
A small difference in price can change the direction of a near-zero gap.

## Scope and method

I recorded the comparison at 01:53:51 UTC on December 20 against `c8f233b`, before running it on the previously studied data.
The shared local diagnostic plan has SHA-256 `1d871a2bb294e4ecddb884d89326cc9104e1df9dd49723c507770feb24697769`.
The two retained daily series cover all 2,264 scheduled sessions from January 4, 2016 through December 31, 2024.
Each consecutive pair uses the prior session's close and the next scheduled opening, including weekends and holidays.
The first session has no previous close in the sample and the last has no successor.
No other pairs are missing.

For opening O and previous close C, the gap in basis points is `10000 * (O / C - 1)`.
The baseline uses Alpaca raw fields for both prices.
The full comparison uses Yahoo unadjusted fields for both.
A separate diagnostic holds the Alpaca opening fixed and substitutes only the Yahoo denominator.
Group on the prior session's absolute Yahoo-to-Alpaca close difference above 10 basis points.
An exact zero paired with a nonzero value counts separately from a strict sign reversal.
The change threshold is strict and applies before rounding.

| Fields changed | Prior close group | Pairs | Absolute change >10 bp | Reversals | One zero | Largest change (bp) |
|---|---|---:|---:|---:|---:|---:|
| Both | Flagged | 20 | 20 | 1 | 0 | 296.210611 |
| Both | Other | 2,243 | 22 | 20 | 24 | 138.569237 |
| Prior close | Flagged | 20 | 20 | 1 | 0 | 296.210758 |
| Prior close | Other | 2,243 | 1 | 19 | 6 | 10.055822 |

With the opening fixed, the absolute difference between gaps is the original absolute close discrepancy scaled by the Alpaca opening divided by the Yahoo close.
That ratio can push an otherwise unflagged difference across 10 basis points.
The two comparisons share a baseline and their counts overlap.
Neither comparison establishes which provider recorded the official price.

## Reproduction and limits

Run `.venv/bin/python -m cash_cow.intraday.daily_field_audit` against the bound files and read `overnight_by_prior_close` in version 2.
An independent calculation using 70-digit decimal arithmetic agreed on every count and on maxima to six decimal places.
The original groups, input fingerprints and issues match version 1.
Exit 2 still flags missing minutes, close differences and out-of-interval rows.
These unadjusted price gaps do not account for distributions or represent executable returns.
No orders, costs or profit estimates apply to this diagnostic.
The historical trial remains blocked and its holdout untouched.
