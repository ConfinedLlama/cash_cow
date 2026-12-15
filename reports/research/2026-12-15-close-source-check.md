# Which SPY close did an issuer use?

The Toronto-Dominion Bank used a February 29, 2016 SPY closing value that matches the retained Yahoo Close to the cent and differs from the Alpaca daily close.
The second case, December 26, 2018, remains unresolved.
Neither date has a verified exchange record in this review.
Keep all 20 original close disagreements and the unchanged 10 basis point threshold.

The [December 14 range check](2026-12-14-close-range-evidence.md) identified these two complete sessions because one comparison price on each date fell outside the entire regular-session range.
The direction reversed between dates.
We selected both cases after seeing those results, so this investigation cannot estimate a provider error rate.

## What the filings establish

The [TD pricing supplement](https://www.sec.gov/Archives/edgar/data/947263/000089109216012960/e68593_424b2.pdf#page=2) identifies SPY in the initial component table and defines its initial value using the February 29 pricing-date close.
The [final term sheet](https://www.sec.gov/Archives/edgar/data/947263/000089109216012967/e68594fwp.pdf#page=1) gives the same amount for SPY.
The two documents describe the same issuer, pricing date and September 3, 2020 maturity.
They count as one contractual observation.
Both use the closing value in a structured product, and neither establishes which exchange message set that value or whether it was later corrected.

The [GS Finance preliminary supplement](https://www.sec.gov/Archives/edgar/data/886982/000114036118046019/form424b2.htm) dated December 28, 2018 identifies NYSE Arca for SPY.
Its SPY historical-performance section describes an unverified Bloomberg chart ending December 26.
That chart supplies no cent-accurate endpoint for this check.
I did not estimate a price from the graph.

| SPY date | Explicit issuer close | Alpaca daily agreement | Yahoo Close agreement | Official close established |
|---|---|---|---|---|
| 2016-02-29 | One contract | No | Yes | No |
| 2018-12-26 | Unavailable here | Unavailable | Unavailable | No |

The February filings were observed by 2026-12-15 08:06:01 UTC, before the first local comparison.
I recorded the remaining public-source review by 08:07:55 UTC the same day.
These conservative observation times do not establish original publication or data availability in 2016 or 2018.
The research tool could read the cited filings but could not retrieve their EDGAR index pages to confirm precise acceptance timestamps.

## How to repeat the comparison

I fixed the cent comparison before checking the retained values.
Use the SPY row in TD's initial component table, cross-check it against the term sheet and require agreement before proceeding.
Check the two daily file and manifest hashes against [the retained digest table](2026-12-14-close-range-evidence.md#reproduction-integrity-and-limits).
Both historical manifests have an exclusive end of January 1, 2025.
Select the Alpaca daily row by its New York calendar date and the Yahoo row by its date column.
Use the unadjusted `Close` column and require exactly one row per source.
Parse the text as decimals, round each cached value to cents with `ROUND_HALF_UP` and compare it to the disclosed amount.

The CSV check finished at 08:06:01 UTC and the independent pandas read reproduced both flags at 08:08:07 UTC.
The same two flags held using a strict absolute difference below half a cent.
The original pair still differed by more than 10 basis points.
Synthetic decimal controls below, at and above half a cent passed.
No rounding enters the original validator.
The filing comparison omitted all market prices from the published output.

## What to request from the exchange

The product name alone can mislead.
The NYSE TAQ Closing Prices specifications from [February 2016, page 4](https://www.nyse.com/publicdocs/nyse/data/TAQ_Closing_Prices_Client_Spec_v1.2.pdf#page=4) and [July 2018, page 5](https://www.nyse.com/publicdocs/nyse/data/Closing_Prices_Client_Spec_v1.2.pdf#page=5) define field 6 as a final trade value that can carry forward when there was no trade.
That field alone cannot certify a primary listing venue's official close.

1. Request only SPY for February 29, 2016 and December 26, 2018 initially.
   Ask for the primary listing venue’s unadjusted official close, whether an auction or fallback set it, original dissemination time and all correction or replacement records.
   Obtain written coverage, currency, precision, schema and redistribution terms before an acquisition.
2. If using [NYSE Daily TAQ](https://www.nyse.com/data-products/catalog/daily-taq), pair the dated security master with the full session’s trades and subsequent corrections.
   Verify the primary listing exchange and tape from that date’s master first.
   For CTA issues distinguish the venue's official close (`M`), closing trade (`6`) and listing-market correction of the consolidated close (`9`).
   The [2015 specification, section 5](https://www.nyse.com/publicdocs/nyse/data/Daily_TAQ_Client_Spec_v2.1.pdf#page=28) and [2017 specification, section 3](https://www.nyse.com/publicdocs/nyse/data/Daily_TAQ_Client_Spec_v3.0.pdf#page=17) also distinguish sale conditions from trade corrections.
   Retain all condition codes, venue, event sequence and correction links instead of selecting the last print or assuming every official-close message belongs to SPY's listing exchange.
3. Verify the delivered format before parsing.
   The [2017 change history](https://www.nyse.com/publicdocs/nyse/data/Daily_TAQ_Client_Spec_v3.0.pdf#page=72) records a 2016 transition from fixed fields to delimited records and a timestamp precision change.
   The two dates straddle that change, and a current historical reissue may differ from the original delivery.
4. For a potential fallback in December 2018, establish the applicable rule version before collecting quotes.
   [NYSE describes the June 2018 rollout](https://www.nyse.com/network/article/nyse-arca-closing-auction-enhancements).
   [SEC Release 34-84471](https://www.sec.gov/files/rules/sro/nysearca/2018/34-84471.pdf) approved additional restrictions on crossed or unusually wide quotes on October 23.
   Approval alone cannot establish the deployment date or whether SPY used a fallback that day.
   The June methodology cannot be projected back to February 2016.

One alternative is the [NYSE Group EOD ETP Report specification, pages 2 and 6](https://www.nyse.com/publicdocs/nyse/data/NYSE_Arca_EOD_ETF_Report_Product_Spec.pdf#page=6).
Its current layout separates consolidated and primary close fields, allows missing values and describes truncation to two decimals.
Its first documented specification dates from November 2016, after the first target date.
Confirm historical coverage, the original layout and the meaning of the closing fields before relying on this product.

No exchange entitlement, exact archive availability or correction completeness was established.
No subscription, order, paid request, raw-data redistribution or historical holdout access occurred.
An eventual repair would still require separate validation across every disagreement and all 2,244 controls, without selecting prices by strategy performance.
