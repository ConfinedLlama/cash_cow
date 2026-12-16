# What the historical trade queries cover

All 104 missing SPY minutes now have at least one fully paginated trade query covering the entire minute that returned zero records.
The four new comparison windows all returned records.
This rules out reconstructing the missing bars from these particular responses.
It does not establish that trading was absent, a halt caused a gap or the vendor archive is complete.

## March 2020 check

The earlier [November 24 investigation](2026-11-24-historical-trade-gap-check.md) covered 48 distinct missing minutes.
The other 56 are four 14-minute gaps inside the times listed in the [exchange working group report, pages 4 and 5](https://www.nyse.com/publicdocs/nyse/markets/nyse/Report_of_the_Market-Wide_Circuit_Breaker_Working_Group.pdf).
The exchange report describes the start of reopening auctions and cannot identify SPY's precise first resumed execution.
This retrospective diagnostic selected the gaps after seeing missing bars.

At 08:05:02 UTC on December 16, before querying, I fixed one interval per gap and a five-second control beginning one minute after its exclusive end.
All times below are UTC on the stated 2020 date.
The [Alpaca trades endpoint](https://docs.alpaca.markets/us/reference/stocktrades-1) uses an inclusive end, so each query ended one nanosecond before the exclusive bound.
Requests used SPY, SIP, ascending time and a 10,000-record limit.
All eight returned HTTP 200 with no next page between 08:05:19 and 08:05:25 UTC on December 16.

| Date | Missing interval, end exclusive | Records | Control, end exclusive | Records |
|---|---|---:|---|---:|
| March 9 | 13:35 to 13:49 | 0 | 13:50:00 to 13:50:05 | 1,075 |
| March 12 | 13:36 to 13:50 | 0 | 13:51:00 to 13:51:05 | 2,064 |
| March 16 | 13:31 to 13:45 | 0 | 13:46:00 to 13:46:05 | 268 |
| March 18 | 16:57 to 17:11 | 0 | 17:12:00 to 17:12:05 | 602 |

The controls show records can be retrieved nearby from the same feed.
These are provider record counts, with no assertion about distinct transactions, sale eligibility or closing prices.

## Cross-check and reproduction

The three retained manifests contained 15 requests.
Nine empty gap requests covered 48 minutes because four one-minute samples overlapped the full intervals.
Four preceding-minute controls and two closing-boundary queries lay outside those gaps.
With the eight new queries, 13 of 23 windows overlap missing minutes, and ten are outside.
An independent minute-by-minute comparison of the empty response windows found 100 minutes covered once and four twice.
The 104 distinct timestamps exactly matched the missing-minute set.

Run the [coverage audit](../../docs/HISTORICAL_TRADE_AUDIT.md) locally with the private evidence.

```sh
.venv/bin/python -B -m cash_cow.intraday.gap_probe_coverage \
  .local/daily/2026-11-24-evidence/full-gap-manifest.json \
  .local/daily/2026-11-24-evidence/trade-manifest.json \
  .local/daily/2026-11-26-evidence/close-trades-manifest.json \
  .local/daily/2026-12-16-evidence/halt-manifest.json
```

The December 16 plan digest is `01c13750bed4d74785c6c31f4e564f8b105011790447ec779c15ed6899a2db38`.
Raw data and local manifests stay private.
The audit rechecks all four manifests against the retained responses and reports their SHA-256 digests.
A review status and exit 2 remain correct.
The [dissemination evidence](2026-12-13-dissemination-gap-context.md) still gives different levels of support for the remaining gaps outside the documented halts.
A separate venue record would be needed to establish what actually traded.
No bars were filled, omitted or exempted, and the 20 close discrepancies and 12 date-boundary rows remain unresolved.
No strategy test or post-2024 historical retrieval occurred.
