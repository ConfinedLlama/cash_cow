# SPY closing trades across 20 disputed dates and 20 controls

On all 20 disputed dates the SPY closing trades labelled with exchange code P matched the retained Yahoo Close to the cent.
On 19 of 20 controls they did too.
**One control disagreed with both daily series even though those series agreed with each other.**
That exception is a reason to request the official record, including corrections, before replacing any prices.

## What the data show

For each date, compare each unadjusted daily close with the set of cent prices among records carrying condition 6 in the first second at the scheduled close.
A date can match both sources at different prices.
Count the date once in exactly one of the four agreement columns.

| Cohort and filter | Dates | Condition 6 records | Multiple cent prices | Both | Yahoo only | Alpaca daily only | Neither |
|---|---:|---:|---:|---:|---:|---:|---:|
| Disputed, all venues | 20 | 68 | 14 | 11 | 9 | 0 | 0 |
| Controls, all venues | 20 | 75 | 18 | 18 | 2 | 0 | 0 |
| Disputed, P only | 20 | 40 | 0 | 0 | 20 | 0 | 0 |
| Controls, P only | 20 | 40 | 0 | 1 | 18 | 0 | 1 |

Across all venues, condition 6 alone left both candidate prices plausible on 11 disputed dates.
The exchange-code check was exploratory and followed that result.
Exactly two P records carrying condition 6 appeared on each date, with the same cent price within each pair.
The pairs do not establish two independent executions.
Only two controls had equal candidate prices after rounding.

The underlying SIP responses contained 8,981 records on disputed dates and 5,321 on controls.
Every date had at least one condition 6 record.
No response had a missing condition or exchange, an update field, a market-center official close label (M) or a corrected consolidated close label (9).
Their absence from this second cannot rule out a later correction or an omitted message.
The [Alpaca condition table](https://docs.alpaca.markets/us/docs/market-data-faq) distinguishes these labels.
Other condition codes are retained and no attempt was made to reconstruct bar eligibility.

## How the dates and sources were fixed

The private comparison plan was recorded on December 18 at 00:29:05 UTC before requesting new trade data.
Take every [previously flagged date](2026-12-17-daily-price-fields.md) where the absolute unadjusted close difference exceeds ten basis points, using the 2016-2024 calendar.
Process dates chronologically and assign the next unused unflagged session in the same year to each.
These controls are nearby and may cluster in volatile periods.
Twelve disputed dates fall in March 2020, so these observations should not be treated as independent draws.

[Historical trades](https://docs.alpaca.markets/us/reference/stocktrades-1) were requested for SPY on the SIP feed in ascending time order, with a 10,000 record page limit.
Use the scheduled NYSE close as inclusive start and the last nanosecond of the same second as inclusive end.
All 40 windows were complete according to the returned pagination fields.
Thirty-nine new responses were observed between 00:29:23 and 00:29:52 UTC on December 18.
The [March 12, 2020 boundary response](2026-11-26-closing-trade-probes.md) was reused byte for byte from November 26 at 08:09:20 UTC.
The mixed retrieval dates and the much earlier daily data vintages limit comparisons.
The new cent comparison uses decimal half-up rounding for each price, distinct from the earlier one-cent tolerance.
The original ten basis point screening calculation is unchanged.

The narrower check was recorded at 00:33:37 UTC after inspecting the all-venue results.
Alpaca's [exchange code endpoint](https://data.alpaca.markets/v2/stocks/meta/exchanges) identified P as NYSE Arca at 00:33:45 UTC.
The [2015 Daily TAQ specification, page 15](https://www.nyse.com/publicdocs/nyse/data/Daily_TAQ_Client_Spec_v2.1.pdf#page=15) and [2017 edition, page 63](https://www.nyse.com/publicdocs/nyse/data/Daily_TAQ_Client_Spec_v3.0.pdf#page=63) also indicate that mapping.
The dated security master and the applicable auction or fallback rule still need to be established for each date.
Both the trade records and one candidate daily series come from Alpaca.
This is a cross-check within the available data, without independent exchange certification.

## Reproducing and challenging the result

Run `python -m cash_cow.intraday.closing_prints <private-manifest>` on the retained inputs.
The manifest SHA-256 is `c88170c47e9d9d17e7a1714fa3fbb4cbce0ad85ee40a1c1208830de1e6bcaacb`.
The original daily inputs and their manifests are bound to the [retained source hashes](2026-12-14-close-range-evidence.md#reproduction-integrity-and-limits).
The tool checks dates, response hashes, requested intervals, pagination, price inputs and changes during analysis.
Its exit status remains 2 because the existing data issues remain open.
An independent CSV and decimal calculation verified the 40 responses, both daily files and all agreement counts.
The 80 focused tests covered the new comparison, trade evidence and daily field checks.

Start the next source investigation with March 1, 2016, the control where both daily series agree but the P records differ.
Its paired date, February 29, is the one with a separate [issuer observation](2026-12-15-close-source-check.md).
Request the date-specific listing venue, original and revised official closing messages, and whether an auction or fallback set that price, following the [exchange evidence plan](2026-12-15-close-source-check.md).
Any proposed repair still requires a separate version and checks across all 2,264 sessions.
No historical price was changed, no holdout data were requested and no strategy return was evaluated.
