# Historical gaps and primary dissemination-incident evidence

Review date: December 13, 2026.
The source receipt cutoff is 08:11:19.189324 UTC.
This is retrospective data investigation, not information available to the historical strategy or a new performance test.

## New finding

Three primary CTA incident records provide dissemination context on dates containing 39 of the 48 missing regular minutes outside the previously listed market-wide halts.
Nine minutes lie entirely within reported approximate processing-unavailability intervals.
Thirty have same-session intermittent-disruption context with no exact continuous interval inferred.
The remaining nine minutes on February 2, 2016 have no matching incident evidence retrieved in this review.
**Zero gaps are repaired or exempted by these findings.**

| Session | Retained missing interval in New York time, end exclusive | Missing minutes | New source relationship |
|---|---|---:|---|
| 2016-02-02 | 11:19-11:28 | 9 | No matching source retrieved |
| 2019-08-12 | 15:29-15:31 and 15:32-16:00 | 30 | After reported CTS disruption start on the same session, exact continuous end unknown |
| 2021-05-05 | 11:27-11:32 | 5 | Inside reported approximate 11:26:56-11:32:21 restart interval |
| 2023-06-05 | 09:52-09:56 | 4 | Inside reported approximate 09:51:22-09:56:39 rollback interval |

## Primary-source interpretation

The [August 2019 CTA post-mortem](https://www.ctaplan.com/alerts#110000144324) distinguishes a CQS quotation problem around 14:48 Eastern from CTS/CQS connectivity trouble around 15:12.
It describes intermittent participant connectivity after the attempted failover, extending into after-hours, and possible missing or delayed messages.
The [NYSE filing preserved by the SEC, Release 34-86930](https://www.sec.gov/file/34-86930), corroborates that sequence and the intraday message-gap concern.
The reference records the trade-related 15:12 start, leaves the end null and labels the scope network context only.
This avoids treating the earlier quote-only symptom as a trade outage or assuming every subsequent minute was continuously unavailable.

The [May 2021 CTA post-mortem](https://www.ctaplan.com/alerts#110000353886) separates an earlier Tape B line-6 problem affecting KJ-RMZZZZ from the later CTS/CQS restart.
The earlier symbol range does not establish SPY-specific impact.
During the approximately 11:26:56-11:32:21 restart, the notice reports unavailable participant input and multicast dissemination, followed by normal processing for all symbols.
All five retained 11:27-11:32 missing minutes fall inside those reported bounds.
This is stronger temporal correspondence than merely sharing an incident date, but approximate source times and provider causality remain unverified.

The [June 2023 CTA post-mortem](https://www.ctaplan.com/alerts#110000564636) describes increased latency after the open and a software rollback around 09:51:22-09:56:39.
It reports unavailable quote and trade processing during the rollback.
That interval contains all four retained 09:52-09:56 missing minutes.
The notice also says earlier trades were absent from the original end-of-day summaries and points to a complete replacement summary file.
An end-of-day summary is not a reconstruction of the missing minute prices.

The [Nasdaq August 13, 2019 notice](https://www.nasdaqtrader.com/TraderNews.aspx?id=fpnews2019-24) independently reports problems with supplied official closing information and its index contingency process.
It says Nasdaq trading systems and the UTP SIP were unaffected.
That distinction reinforces why dissemination failure must not automatically become a market-wide trading halt.
None of the three incident dates is among this cache's twenty daily-close discrepancies above 10 bp, so the new records do not resolve those price discrepancies.

## Retrieval and provenance

The CTA HTML archive exposes its notices through a public JSON service.
All three direct GET requests below returned HTTP 200.
The timestamps in the reference are the first timestamped receipts recorded for these specific source snapshots during this review, not claimed historical observation times.
The post-mortem publication timestamps were converted from the service's epoch-millisecond fields.
The [sanitized reference](historical_sip_incidents_2026-12-13.json) retains response hashes, publication times, reviewed scope and approximate bounds without republishing full notices or attached datasets.

| Incident | Post-mortem publication UTC | Recorded receipt UTC | Direct source |
|---|---|---|---|
| 2019-08-12 | 2019-08-13 21:47:48.363 | 2026-12-13 08:06:35.118541 | [CTA JSON 110000144324](https://www.ctaplan.com/api/notifications/public/summary/110000144324?systemId=7) |
| 2021-05-05 | 2021-05-06 18:44:17 | 2026-12-13 08:06:34.258418 | [CTA JSON 110000353886](https://www.ctaplan.com/api/notifications/public/summary/110000353886?systemId=7) |
| 2023-06-05 | 2023-06-06 02:21:23 | 2026-12-13 08:11:19.189324 | [CTA JSON 110000564636](https://www.ctaplan.com/api/notifications/public/summary/110000564636?systemId=7) |

A date-filtered CTA search returned no notice for February 2, 2016.
Search absence does not prove that trading or data dissemination was normal, nor that the archive is complete.
An initial filter request using date strings returned HTTP 400.
The site's own client documented epoch milliseconds, which produced the successful date-filter responses and identified the June 2023 notice.
The web text viewer could not retrieve the direct JSON URLs, so the successful HTTPS responses were inspected with the local read-only HTTP client.

## Reproduction and validation

Run the new [offline incident audit](../../docs/HISTORICAL_INCIDENT_AUDIT.md):

```sh
.venv/bin/python -m cash_cow.intraday.incident_audit reports/research/historical_sip_incidents_2026-12-13.json
```

The retained-cache CLI returns exit 2, preserves all 104 missing minutes and all three original input issues, and reports nine full-minute overlaps with reported approximate unavailability, thirty unknown-end context minutes and sixty-five minutes without these incident references.
The latter sixty-five comprise the previously documented fifty-six halt-contained minutes and nine February 2016 minutes.
The known-halt and newly referenced incident dates do not overlap.
Repeated references cannot inflate the unique-minute denominator.

The original five complete-gap trade probes still pass the response auditor with zero returned records and complete pagination.
They remain same-provider observations and cannot prove no trading occurred during these dissemination incidents.
The separate halt audit still reports 56 contained and 48 outside-known-halt missing minutes.
No existing halt classification was changed.

The minute, daily and reference input SHA-256 values still match the [November 22 reconciliation](2026-11-22-historical-source-reconciliation.md).
Assertions checked the 104-minute total, exact category counts, no intersection with the twenty close-discrepancy dates, disjoint halt dates, and the five empty fully paginated probes.
Synthetic tests cover full and partial minute boundaries, exact touches, New York dates across UTC midnight, unknown ends, overlapping notices, quote-only rejection, symbol applicability, source timing, reserved dates, unchanged inputs and sanitized CLI failure output.
No return or drawdown is calculated from this diagnostic.

## Next evidence requirement

The August 2019 CTA notice identifies participant trade files as a possible independently documented recovery source for that date.
Their availability, entitlement and completeness still need verification before any separately authorized acquisition.
The May notice's advertised participant-trade window ends around 11:26:56, before our 11:27-11:32 missing interval, so that advertised file cannot be assumed to reconstruct this gap.
The June corrected summary likewise does not supply minute-level executions.
No linked trade file, corrected summary, price dataset or protected 2025+ historical price was downloaded.

Next seek independently documented execution-level coverage for the exact missing intervals and preserve source versions and corrections.
Any recovery would be a separately versioned data treatment evaluated across all original defects and previously passing dates.
All 104 missing minutes, twenty close discrepancies and twelve local-date boundary rows remain blockers under the frozen validator.
The 44 base and 440 sensitivity runs remain unexecuted, and the original results, holdout, costs and stopped paper trial are unchanged.
