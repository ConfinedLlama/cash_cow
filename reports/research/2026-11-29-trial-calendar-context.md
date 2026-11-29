# Remaining trial dates and primary-source context

Recorded at 2026-11-29T08:12:03.231437+00:00 after reading the linked primary sources.
This timestamp records today's verification, not the first-ever publication or first market availability of those facts.
Earlier dated research notes are retained.
No observation was inserted into past model packets or the runtime news archive.

## Fixed evaluation window

The independently retrieved Alpaca calendar still contains 20 scheduled sessions from November 4 through December 2.
At this Sunday check, 17 sessions have elapsed: 14 incomplete and three missing.
November 30, December 1 and December 2 are the three remaining scheduled dates, each opening at 22:30 Singapore and closing at 05:00 Singapore the following morning.
There is no new Sunday exchange session or fresh market-price observation.
Reusing the immutable November 28 reference snapshot preserves all 17 existing scorecard session rows exactly.
The calendar is not evidence that the stopped service will run.
Missed dates cannot be replaced after the evaluation window.

## Verified dates and reported facts

| Primary source | Verified information | Interpretation limit |
|---|---|---|
| [BLS December calendar](https://www.bls.gov/schedule/2026/12_sched_list.htm) | December 1 JOLTS at 10:00 Eastern, 23:00 Singapore; December 2 county wages and metro employment at the same time | JOLTS falls within the remaining trial; different releases are not interchangeable |
| [BLS December calendar](https://www.bls.gov/schedule/2026/12_sched_list.htm) | December 4 employment, December 10 CPI and December 15 PPI at 08:30 Eastern, 21:30 Singapore | These dates fall after the frozen twenty-session evaluation window |
| [Federal Reserve calendar](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm) | December 8-9 FOMC meeting, associated with projections | No statement release time inferred from a date-only listing |
| [BEA schedule](https://www.bea.gov/news/schedule) | December 2 county GDP/income and December 8 international trade at 08:30 Eastern, 21:30 Singapore | County GDP is not the national quarterly GDP estimate |
| [FactSet issuer announcement](https://factset.gcs-web.com/news-releases/news-release-details/factset-schedules-first-quarter-2027-earnings-call) | Announced November 23: December 17 results, presentation at 08:30 Eastern and call at 09:00 Eastern, respectively 21:30 and 22:00 Singapore | Call time is not proof of first results availability; this is one issuer, not a comprehensive earnings calendar |

The December entries in `configs/event_watchlist_2026.json` match the checked BLS/Fed dates.
The seed remains unchanged, incomplete and flagged for reverification; external review does not silently change the frozen model inputs.

The [November 25 BEA income/outlays release](https://www.bea.gov/news/2026/personal-income-and-outlays-october-2026) reports October headline and core PCE price increases of 0.3% month over month and 3.8%/3.3% year over year.
Those are released observations, not a new Sunday surprise or a computed consensus surprise.
Without timestamped expectations and price-response evidence, no directional SPY claim follows.

The [USTR November announcement](https://ustr.gov/about/policy-offices/press-office/press-releases/2026/november/ustr-makes-determinations-and-proposes-actions-14-section-301-investigations-relating-structural) describes proposed actions across 14 investigations.
For Singapore it proposes up to 20%, net of existing Section 301 tariffs with exemptions, with a potential conditional adjustment to 10% through responsive commitments.
Comments are due January 5 and hearings begin January 25, 2027.
These are proposals and conditions, not verification that the proposed rates are already effective.

The [IMO incident page](https://www.imo.org/en/mediacentre/hottopics/pages/middle-east-highlighted-incidents.aspx) still reports 146 confirmed incidents as of November 27 and 25 fatalities.
Its latest listed incident date is November 23; that date does not identify first publication or the precise time a trader could know each report.
The unchanged checked page is not proof of no new geopolitical developments elsewhere.

## Causal and operational limits

The private collector's latest first-observed revision remains November 23 at 16:02:35.229757 UTC.
Today's integrity audit confirms 18,261 stored revisions and 18,203 identities, not current collection.
The 44 saved model decisions remain HOLD; this does not mean the model evaluated every subsequent release or session.
New web research must not be replayed at an article's old event or publication time.

Any later news-informed candidate needs a new registered version, source universe, observation-time/revision rules, costs, risk limits and frozen evaluation before testing.
No hypothesis was deployed, no blackout rule added and no restart performed during this review.
The immediate operational blocker remains unresolved STOP ownership and restart direction, plus an unverified worker and absent worker-owned idle-sleep assertion.
The fresh local check found the lid open but battery power at 30%; external power still requires verification before a separately controlled restart.
