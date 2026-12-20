# Which exchange records could resolve the two 2016 SPY closes?

Request the legacy NYSE Arca records for both February 29 and March 1, 2016.
The exchange had temporarily moved all production symbols back to its previous platform.
A reconstruction that assumes Pillar auction rules on those days could admit an auction that the earlier rules would have rejected.

## Identify the market and the applicable rule

The [January SPY prospectus](https://www.sec.gov/Archives/edgar/data/884394/000119312516435459/d74633d497.htm) identifies NYSE Arca as the principal US listing exchange.
The [February 25 exchange update](https://www.nyse.com/publicdocs/nyse/markets/nyse/Pillar_Phase_I_Update_Rollback_to_test.pdf#page=1) puts production symbols on UTP from February 26 through March 7.
Here UTP names the exchange trading platform.
The [March 4 update](https://www.nyse.com/publicdocs/nyse/markets/nyse-arca/Pillar_Phase_I_Update_March_4.pdf#page=1) confirms a March 8 resumption of production migration.
Both dates therefore fall inside the rollback.

The [SEC approval of the transition, page 2](https://www.sec.gov/files/rules/sro/nysearca/2015/34-75494.pdf#page=2) keeps symbols awaiting migration under the earlier rules.
The [auction filing, page 42](https://www.sec.gov/files/rules/sro/nysearca/2015/34-76085.pdf#page=42) traces the closing execution modifier to the existing rule.
The [January approval, pages 15-16](https://www.sec.gov/files/rules/sro/nysearca/2016/34-76869.pdf#page=15) describes an auction with only market orders as part of Pillar.
The later [cleanup filing, pages 3 and 5](https://www.sec.gov/files/rules/sro/nysearca/2016/34-79078.pdf#page=3) explains the retirement of the legacy rule after migration.
Its [marked exhibit, PDF page 42](https://www.sec.gov/files/rules/sro/nysearca/2016/34-79078-ex5.pdf#page=42) preserves the deleted text of Rule 7.35(e)(3).

Under that text, eligible limit interest allowed the auction to execute at the indicative match price at 13:00 Pacific.
Without it, market-on-close orders were rejected.
Any remaining unexecuted eligible market-on-close orders were canceled at auction end.
Auction executions required a distinguishing modifier.
That requirement alone cannot identify a particular record or establish how the exchange determined the official price on either day.

## Two requests for the archive

The [previous comparison](2026-12-19-closing-sequence.md) used the first second after the scheduled close across venues.
Its earliest and latest matches were different on both dates.

| Session | Scheduled close UTC | Singapore | Earliest to latest match | Evidence required |
|---|---|---|---|---|
| February 29 | 21:00 | March 1 at 05:00 | Yahoo only to Alpaca only | Check both prices against the venue's original and corrected close |
| March 1 | 21:00 | March 2 at 05:00 | Neither to both | Test the same linkage even on a day of vendor agreement |

For each session, seek the exchange's original official value and all replacements, their dissemination times, the auction record and any fallback determination with the effective rule.
Obtain the full correction chain even when a revision arrived outside the first second.
Confirm feed coverage, licensing and the applicable schema version before parsing.
The [exchange documentation index](https://www.nyse.com/market-data/technical-documents) and the 2014 Arca Integrated specification below provide a field checklist, with actual 2016 file availability still unverified.

| Record | Fields to preserve | Interpretation |
|---|---|---|
| [Type 3, pages 20-23](https://www.nyse.com/publicdocs/nyse/data/TAQ_NYSE_Arca_Integrated_Feed_Client_Specification_v1.8.pdf#page=20) | Originating market (5), listing exchange (7), scale (8), lot size (10) | Distinguish venue from listing and check Arca listing code P before comparing prices |
| [Type 220, pages 11-13](https://www.nyse.com/publicdocs/nyse/data/TAQ_NYSE_Arca_Integrated_Feed_Client_Specification_v1.8.pdf#page=11) | Sequence, timestamp, symbol, trade ID (6), price (7), size (8), all four conditions | Field 10 value 6 identifies a market center close and field 12 value M identifies an official closing price |
| [Types 221 and 222, pages 14-16](https://www.nyse.com/publicdocs/nyse/data/TAQ_NYSE_Arca_Integrated_Feed_Client_Specification_v1.8.pdf#page=14) | Original identifiers, source sequences, cancellation or correction, replacement ID and conditions | Reconstruct broken or revised trades in dissemination order |
| [Type 105, page 18](https://www.nyse.com/publicdocs/nyse/data/TAQ_NYSE_Arca_Integrated_Feed_Client_Specification_v1.8.pdf#page=18) | Auction type C in field 11 | Closing imbalance evidence alone cannot confirm execution |

The specification describes field 6 of type 221 as the original trade ID and the same label in type 222 as a source sequence number.
Type 222 also has its own trade ID in field 7.
Confirm those link keys with the archive documentation before joining records.
Retain both original and revised versions and leave any ambiguous chain unresolved.

## Provenance and limits

First observations in this December 20 review were at 01:51:42 UTC for the exchange notices, 01:52:12 for the auction filing, 01:52:33 for the marked exhibit, 01:52:39 for the cleanup notice and 01:52:53 for the approvals.
The technical index was found at 01:53:16 UTC, the feed specification opened at 01:53:28 and the prospectus checked at 01:54:20.
These are research timestamps years after the sessions.
No archive purchase, outside request or price substitution occurred.
All 20 disputed closes remain unresolved.
