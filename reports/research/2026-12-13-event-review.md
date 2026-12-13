# December 13: funding law and the next earnings schedule

## Observation boundary

The primary-source review completed by 2026-12-13T08:04:16.655507+00:00, or 16:04 Singapore.
This conservative observation cutoff is not a precise publication time or a continuous monitoring record.
New information below means newly observed in this review, including notices originally published in November.
The [December 12 note](2026-12-12-event-review.md), closed paper evaluation and frozen event watchlist remain unchanged.

## Funding legislation has a confirmed signing date

The [White House notice published December 12](https://www.whitehouse.gov/briefings-statements/2026/12/congressional-bill-h-r-1520-signed-into-law/) states that the President signed H.R. 1520 that Saturday.
It provides continuing appropriations for other federal agencies through March 19, 2027, alongside full-year appropriations for the legislative branch, military construction and veterans affairs.
This is stronger evidence than treating an anticipated signature as completed.
The [Senate's December 11 proceedings](https://www.senate.gov/legislative/LIS/floor_activity/12_11_2026_Senate_Floor.htm) separately record agreement to the House amendment by 82-14.
The signing notice supplies no clock time, so this review does not infer the duration or absence of any intervening funding gap.
Funding enactment also does not prove that each economic release will arrive on schedule.

The Congress.gov all-actions page could not be retrieved through the research tool.
The signing conclusion instead rests on the retrieved White House notice, with the Senate record supporting the earlier legislative action.

## Financial-stability scenarios are not policy forecasts

Governor Cook's [December 11 speech](https://www.federalreserve.gov/newsevents/speech/cook20261211a.htm) describes expanding scenario analysis alongside monitoring financial-system vulnerabilities.
She identifies possible amplification through deleveraging, fund redemptions and dealer balance-sheet constraints.
She explicitly distinguishes mapping a shock's propagation from predicting that the shock will occur.
The [speech PDF](https://www.federalreserve.gov/newsevents/speech/files/cook20261211a.pdf) specifies release on delivery at 14:15 Eastern on December 11, equivalent to December 12 at 03:15 Singapore.
It also identifies the remarks as her own views rather than necessarily those of the Board or FOMC.
These remarks are research context, not a new committee rate decision or an estimated probability of an equity crash.
The freshly reviewed [Fed calendar](https://www.federalreserve.gov/newsevents/2026-december.htm) continues to list December 30 minutes for the December 8-9 meeting.

## Newly checked issuer notices sharpen the overnight calendar

The [BLS December schedule](https://www.bls.gov/schedule/2026/12_sched_list.htm) still lists November PPI on December 15 and import/export prices on December 17 at 08:30 Eastern.
Its displayed last-modified date remains December 7, separate from today's observation.
The following times were converted with named timezones, including the Singapore date rollover.

| Event | Publisher's scheduled time | Singapore time | Primary source and notice date |
| --- | --- | --- | --- |
| November PPI | December 15, 08:30 Eastern | December 15, 21:30 | [BLS calendar](https://www.bls.gov/schedule/2026/12_sched_list.htm), modified December 7 |
| November import/export prices | December 17, 08:30 Eastern | December 17, 21:30 | [BLS calendar](https://www.bls.gov/schedule/2026/12_sched_list.htm), modified December 7 |
| FactSet earnings presentation and call | December 17, 08:30 and 09:00 Eastern | December 17, 21:30 and 22:00 | [Issuer notice](https://factset.gcs-web.com/news-releases/news-release-details/factset-schedules-first-quarter-2027-earnings-call), November 23 |
| Nike results and call | December 17, approximately 13:15 and 14:00 Pacific | December 18, approximately 05:15 and 06:00 | [Issuer notice](https://investors.nike.com/news-events/press-releases/detail/580/nike-inc-announces-second-quarter-fiscal-2027-earnings-and-conference-call), November 20 |
| Micron earnings call | December 17, 14:30 Mountain | December 18, 05:30 | [Issuer notice](https://micron.gcs-web.com/news-releases/news-release-details/micron-technology-report-fiscal-first-quarter-results-december-7), November 19 at 16:01 Eastern |

Nike explicitly schedules an approximate results-publication time.
The cited Micron notice establishes its call time, not the exact first publication time of results.
FactSet's presentation and call likewise do not independently establish the first results-publication time.
The Micron URL slug ends in `december-7`, but the page title and body identify December 17, 2026, so the URL suffix must not be parsed as the event date.
These three issuer checks are a bounded calendar supplement, not a complete earnings universe or authorization for extended-hours trading.

## Trade and maritime checks did not establish a new change

The retrieved [USTR December index](https://ustr.gov/about/policy-offices/press-office/press-releases/2026/december) still ends with December 11 entries.
The [Mexico Section 301 determination](https://ustr.gov/about/policy-offices/press-office/press-releases/2026/december/ustr-makes-determinations-section-301-investigation-mexico-relating-structural-excess-capacity-and) continues to defer proposed responsive action, rather than specifying an effective tariff rate.
The [IMO inventory](https://www.imo.org/en/mediacentre/hottopics/pages/middle-east-highlighted-incidents.aspx) retains 157 incidents and 27 fatalities as of December 11, matching yesterday's observation.
An unchanged retrieved inventory is not evidence that no unreported incident occurred or that maritime risk disappeared.

## Validation and scope

Eight Python `zoneinfo` assertions passed for the seven scheduled calendar times above and Cook's release-on-delivery time.
Separate assertions checked the issuer event weekday, source-before-observation ordering, the frozen PPI entry and the unchanged watchlist SHA-256 of `4c0256520e03659b3f0f103adbaaff821aa5b5ec3b336c30faba142297061702`.
Local-link, punctuation and whitespace checks passed.
No price series, model, broker endpoint or historical holdout was queried for this review.
No trading configuration, telemetry or original research result was changed.
