# December 12: Mexico determination and revised incident inventory

## Observation boundary

The primary-source reads below completed by 2026-12-12T08:06:48.049483+00:00, or 16:06 Singapore.
This is a conservative cutoff for this review's first observations, not a source publication timestamp, continuous monitoring record or measured network receipt latency.
The comparison is the [December 11 review](2026-12-11-event-review.md), whose observations and retrieval failure remain unchanged.
Newly observed information is not backfilled into the closed paper evaluation, its packets or its frozen watchlist.

## Mexico trade action: determination precedes any proposed response

The [USTR December 11 release](https://ustr.gov/about/policy-offices/press-office/press-releases/2026/december/ustr-makes-determinations-section-301-investigation-mexico-relating-structural-excess-capacity-and) announces a Section 301 finding concerning Mexico's manufacturing excess-capacity policies.
USTR determined that the policies it investigated are unreasonable and burden or restrict U.S. commerce.
That is the agency's administrative finding; this review does not independently establish every underlying allegation.
The release explicitly says responsive action will be proposed later.
It therefore does not establish a new tariff rate, product schedule or effective date.
This investigation is distinct from the December 10 facility-specific Hansuh labor-enforcement action covered yesterday.
The inspected release gives December 11 as its publication date but no precise clock time, so intraday availability before this review is unknown.

## Maritime inventory changed, but occurrence dates remain earlier

The [IMO confirmed-incident inventory](https://www.imo.org/en/mediacentre/hottopics/pages/middle-east-highlighted-incidents.aspx) now reports 157 incidents as of December 11 and 27 seafarer fatalities.
Yesterday's observation was 156 incidents as of December 10 and 26 fatalities.
The current table includes NAVE ANDROMEDA, damaged east of Fujairah on December 5 with one seafarer fatality.
Its listed occurrence date, the inventory's as-of date and today's observation date are separate fields.
The aggregate change alone does not establish when that entry or fatality was first reported, nor that it alone explains the count change.
No precise publication or revision time is supplied in the inspected inventory.
These are reported maritime events, not measured oil-price effects or a directional equity-trading signal.

## The real-earnings archive is retrievable today

The [dated BLS real-earnings archive](https://www.bls.gov/news.release/archives/realer_12102026.htm) returned successfully today after yesterday's research-tool retrieval failed.
It identifies November 2026 data and a December 10 release at 08:30 Eastern, equivalent to 21:30 Singapore.
It confirms real average hourly earnings for all employees rose 0.3% monthly and fell 0.7% annually, both seasonally adjusted, matching yesterday's rolling-page observation.
This resolves the citation limitation for today's note without proving that BLS first published the archive today or that yesterday's failure reflected a publisher outage.
No byte-level comparison or absence-of-revision claim is made.

The [dated CPI release](https://www.bls.gov/news.release/archives/cpi_12102026.htm) still reports a 0.1% monthly seasonally adjusted headline decline and 3.7% annual unadjusted increase.
The [December 9 FOMC statement](https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm) still records a 25 bp increase to a 4.00%-4.25% target range, released at 14:00 Eastern or December 10 at 03:00 Singapore.
These are reverified prior releases, not new December 12 decisions or surprises relative to a collected forecast.
The policy statement preceded the CPI release by 18.5 hours.

## Upcoming dates checked against primary sources

The [BLS December calendar](https://www.bls.gov/schedule/2026/12_sched_list.htm) retains November PPI on December 15 and import/export prices on December 17, both at 08:30 Eastern or 21:30 Singapore.
Its displayed last-modified date is December 7; today's retrieval does not replace that source metadata.
The existing December 15 PPI watchlist entry matches this schedule and was not edited.

The [FactSet issuer notice published November 23](https://factset.gcs-web.com/news-releases/news-release-details/factset-schedules-first-quarter-2027-earnings-call) still schedules December 17 results, an 08:30 Eastern presentation and a 09:00 call.
The presentation and call correspond to 21:30 and 22:00 Singapore.
The notice does not establish the first publication clock time of the results themselves.
This single-issuer check is not a complete earnings calendar.

The [Federal Reserve December calendar](https://www.federalreserve.gov/newsevents/2026-december.htm) schedules minutes for the December 8-9 meeting on December 30.
Minutes are a later publication about an earlier meeting, not a separately scheduled rate decision.
All future entries remain subject to source revision.

## Research consequence and validation

The actionable research distinction today is between a policy finding and an effective tariff, and between an incident occurrence and its later observation.
Neither justifies selecting a strategy or imputing a price reaction without the missing availability and market evidence.
The existing [inactive release-capture protocol](../../docs/RELEASE_CAPTURE_PROTOCOL_V1.md) already addresses the availability-measurement gap; no duplicate protocol or new collection process was created.

Six Python `zoneinfo` assertions passed for the FOMC statement, shared CPI/real-earnings release time, PPI, import/export prices, and FactSet presentation/call times.
An additional assertion verified the 18.5-hour policy-to-CPI interval.
The event-watchlist SHA-256 remained `4c0256520e03659b3f0f103adbaaff821aa5b5ec3b336c30faba142297061702`.
No model, broker or price request was made, and no telemetry, strategy configuration or historical holdout was modified.
