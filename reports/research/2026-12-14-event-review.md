# Agency and exchange calendars for December 14, 2026

## Observation boundary

The fresh primary-source review completed by 2026-12-14T08:08:09.837572+00:00, or 16:08 Singapore.
The review uses this time as the first recorded observation for new findings.
Individual request receipt times and earliest public availability remain unknown.
Existing findings retain the earlier observation in the [December 13 note](2026-12-13-event-review.md).
Publisher dates, event dates and the present observation are distinguished below, without revising yesterday's evidence or the frozen watchlist.
No source provides a comprehensive real-time account of every policy or geopolitical development.

## A federal closure does not define the exchange session

A [White House order dated December 11](https://www.whitehouse.gov/presidential-actions/2026/12/providing-for-the-closing-of-executive-departments-and-agencies-of-the-federal-government-on-december-24-2026/) provides for closure of federal executive departments and agencies on Thursday, December 24.
Agency heads may keep offices and employees working for national security, defense or other public needs.
The page supplies the order date but no precise publication clock.
This is newly reviewed context here, not an order issued on December 14.

The separate [NYSE calendar](https://www.nyse.com/trade/hours-calendars) still specifies an equity-market early close at 13:00 Eastern on December 24, equivalent to December 25 at 02:00 Singapore.
It lists December 25 as the Christmas holiday and separately describes eligible-options and late-session exceptions.
Its exact publication or revision time was not established from the retrieved page.
Treating the federal closure as a full NYSE trading holiday would therefore erase a scheduled session from a research calendar.
This observation does not authorize extended-hours trading or change any runtime calendar.

The [Fed's December calendar](https://www.federalreserve.gov/newsevents/2026-december.htm) still lists selected statistical releases on December 24 and explicitly moves releases scheduled for Christmas Day to December 28.
Its displayed last-update field is June 24, 2025, so that metadata is not evidence of a fresh reconciliation with the December 11 order.
The two sources require release-specific reverification closer to the event rather than an inferred blanket cancellation or a guarantee of publication.

## The next frozen watchlist entry remains November PPI

The [BLS list calendar](https://www.bls.gov/schedule/2026/12_sched_list.htm) still matches the frozen December 15 PPI entry, with a displayed modification date of December 7.
The following schedule checks preserve the distinction between a macro release, an issuer presentation and an earnings call.
All remain future events at this note's cutoff.

| Event | Publisher's scheduled time | Singapore time | Source and notice metadata |
| --- | --- | --- | --- |
| November PPI | December 15, 08:30 Eastern | December 15, 21:30 | [BLS calendar](https://www.bls.gov/schedule/2026/12_sched_list.htm), modified December 7 |
| September employer compensation costs | December 16, 10:00 Eastern | December 16, 23:00 | [BLS calendar](https://www.bls.gov/schedule/2026/12_sched_list.htm), modified December 7 |
| November import/export prices | December 17, 08:30 Eastern | December 17, 21:30 | [BLS calendar](https://www.bls.gov/schedule/2026/12_sched_list.htm), modified December 7 |
| FactSet presentation and call | December 17, 08:30 and 09:00 Eastern | December 17, 21:30 and 22:00 | [Issuer notice](https://factset.gcs-web.com/news-releases/news-release-details/factset-schedules-first-quarter-2027-earnings-call), November 23 |
| Nike results and call | December 17, approximately 13:15 and 14:00 Pacific | December 18, approximately 05:15 and 06:00 | [Issuer notice](https://investors.nike.com/news-events/press-releases/detail/580/nike-inc-announces-second-quarter-fiscal-2027-earnings-and-conference-call), November 20 |
| Micron call | December 17, 14:30 Mountain | December 18, 05:30 | [Issuer notice](https://micron.gcs-web.com/news-releases/news-release-details/micron-technology-report-fiscal-first-quarter-results-december-7), November 19 at 16:01 Eastern |

The issuer dates and PPI/import-price times are unchanged from yesterday's review.
Employer compensation costs add a separately identified release rather than a newly announced schedule change.
FactSet and Micron call information does not establish an exact first results-publication clock.
Nike labels its planned results time approximate.
These three issuers are a bounded supplement, not an exhaustive earnings calendar or evidence of an actionable surprise.

## Upcoming policy hearings

The [December 9 FOMC statement](https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm) continues to report a 25-basis-point increase to a 4.00%-4.25% target range, approved 12-0.
Its stated release time is December 9 at 14:00 EST, equivalent to December 10 at 03:00 Singapore.
This is a reverified historical decision rather than a new rate action.
The [Fed calendar](https://www.federalreserve.gov/newsevents/2026-december.htm) still lists minutes of that meeting for December 30.

The Senate Banking Committee's [prudential-regulator hearing](https://www.banking.senate.gov/hearings/oversight-of-prudential-regulators/) lists December 15 at 10:00 AM and includes Michelle Bowman among its witnesses.
Its separate [export-controls hearing](https://www.banking.senate.gov/hearings/oversight-of-u-s-export-controls/) lists December 17 at 9:00 AM, with Commerce Secretary Howard Lutnick as witness.
These notices are newly checked in this review, but neither retrieved notice establishes its original publication time or explicitly labels the clock timezone.
The table above omits Singapore conversions for these two hearings because their timezones remain unverified.
The agendas establish topics and scheduled appearances only.
The content of future testimony and any resulting export restrictions remain unknown.

## Tariff and maritime evidence remains unchanged

The retrieved [USTR December index](https://ustr.gov/about/policy-offices/press-office/press-releases/2026/december) continues to end with December 11 entries.
The [Mexico Section 301 determination](https://ustr.gov/about/policy-offices/press-office/press-releases/2026/december/ustr-makes-determinations-section-301-investigation-mexico-relating-structural-excess-capacity-and) still states that responsive action will be proposed later.
It is not evidence of an effective new tariff rate.
The [IMO incident inventory](https://www.imo.org/en/mediacentre/hottopics/pages/middle-east-highlighted-incidents.aspx) still reports 157 incidents and 27 seafarer fatalities as of December 11, matching yesterday.
That inventory's as-of date is not a precise publication clock, and an unchanged count cannot establish an absence of unreported incidents.
No price reaction, surprise estimate or direction-of-return claim follows from these checks.

## Access limitations and validation

One direct manual request for the official BLS list-page HTML returned HTTP 403, without retry, alternate endpoint or access workaround.
The research tool could still display the page text, which supports the schedule review but does not provide the saved raw HTML evidence needed to validate the offline parser against current official markup.
No raw publisher page or real pilot roster was saved or committed.

Nine distinct Python `zoneinfo` conversions passed, covering the schedule table, the NYSE early close and the FOMC release time.
Additional assertions checked five event weekdays, source-date ordering, the frozen PPI entry and unchanged watchlist SHA-256 `4c0256520e03659b3f0f103adbaaff821aa5b5ec3b336c30faba142297061702`.
Local-link, punctuation and whitespace checks passed.
This review makes no broker, price-series, model or holdout query and changes no telemetry, trading configuration or original result.
