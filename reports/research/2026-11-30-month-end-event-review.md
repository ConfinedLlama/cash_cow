# November month-end: observation timing and remaining trial events

Recorded at 2026-11-30T08:08:33.064456+00:00 after checking the primary sources below.
This is today's verification time, not the first public availability of each fact.
No web research is backdated into model packets, and no runtime news/configuration was edited.

## Calendar and accounting boundary

The independently fetched Alpaca calendar still ends the frozen twenty-session trial on December 2.
At this check there are 17 elapsed sessions, 14 incomplete and three missing; November 30, December 1 and December 2 remain scheduled.
Today's November 30 exchange session opens at 22:30 Singapore and closes at 05:00 Singapore on December 1.
It is not yet an elapsed or missing session and cannot have a final accounting return now.
The change of Singapore calendar month does not create a completed New York trading month.
Even after the exchange close, the existing missing/incomplete coverage prevents verified full-month performance statistics.
The original twenty-session denominator must retain failed dates; the evaluation window is not extended to replace them.

## Verified primary-source context

| Source | Checked fact | Research implication |
|---|---|---|
| [BLS December calendar](https://www.bls.gov/schedule/2026/12_sched_list.htm) | December 1 JOLTS at 10:00 Eastern, 23:00 Singapore; December 4 employment, December 10 CPI and December 15 PPI at 08:30 Eastern, 21:30 Singapore | JOLTS is 30 minutes after the December 1 regular open and within the frozen trial; the later releases are outside it |
| [BLS calendar](https://www.bls.gov/schedule/2026/12_sched_list.htm) and [BEA schedule](https://www.bea.gov/news/schedule) | December 2 county GDP/income at 08:30 Eastern; county wages and metro employment at 10:00 Eastern | Respect distinct release types and times; county GDP is not national GDP |
| [FOMC calendar](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm) | December 8-9 meeting with projections | Meeting dates verified; exact statement time not inferred |
| [Fed speeches index](https://www.federalreserve.gov/newsevents/2026-speeches.htm) | Latest listed entry is November 25 Bowman banking-supervision remarks | An index entry is not a new rate decision or proof that no other news exists |
| [FactSet announcement](https://factset.gcs-web.com/news-releases/news-release-details/factset-schedules-first-quarter-2027-earnings-call) | November 23 announcement: December 17 results and 09:00 Eastern call, with presentation at 08:30 | Call time does not establish first result availability; one issuer is not complete earnings coverage |

All December BLS/Fed dates in `configs/event_watchlist_2026.json` match the checked sources.
Its `requires_reverification` flag remains intact, and this review creates no automatic trading blackout or signal.

The [November 25 BEA release](https://www.bea.gov/news/2026/personal-income-and-outlays-october-2026) retains October headline/core PCE inflation of 0.3% month over month and 3.8%/3.3% year over year.
It warns that linked live tables are superseded at the next release and points to an archive for the original vintage.
Any future surprise feature therefore needs timestamped consensus and the correct release vintage, not a modern revised table labelled with an old release date.

The [USTR manufacturing announcement](https://ustr.gov/about/policy-offices/press-office/press-releases/2026/november/ustr-makes-determinations-and-proposes-actions-14-section-301-investigations-relating-structural) still describes proposed actions across 14 investigations, including Singapore tariffs up to 20%, net of existing Section 301 duties with exemptions and a possible conditional 10% adjustment.
January 5 comments and January 25 hearings are future procedural dates, not proof the proposed tariff rates are effective.
The [US-China working-group readout](https://ustr.gov/about/policy-offices/press-office/press-releases/2026/november/readout-first-meeting-agricultural-working-group-under-framework-us-china-board-trade) concerns agricultural discussions; it does not establish a broad implemented trade settlement.

The [IMO incident page](https://www.imo.org/en/mediacentre/hottopics/pages/middle-east-highlighted-incidents.aspx) still lists 146 confirmed incidents as of November 27 and 25 fatalities, with November 23 the latest listed incident date.
An event date is not a first-publication timestamp, and this unchanged page is not proof of no new conflict developments elsewhere.
None of these observations establishes a directional SPY edge.

## Collector and execution limits

The archive integrity check still passes 18,261 revisions across 18,203 identities, but its latest first observation is November 23 16:02:35.229757 UTC.
No new saved AI decisions exist; the 44 retained decisions are HOLD and must not be portrayed as evaluations of later releases.
At 08:05:00 UTC the account reconciliation was flat, while readiness found no worker, STOP present, an open lid and battery power at 48%.
External power and a controlled restart remain unresolved before prospective collection can resume.
Caffeinate is not verified for this worker and only prevents idle sleep when active.
The stopped trial, archived research and today's web observations remain separate evidence streams.

The 41 focused trade/close/calendar-report tests passed in 1.51 seconds, and all 17 reused reference scorecard rows exactly match yesterday.
No new session return, model call, order, funded exposure, strategy adjustment or full-month result was generated.
