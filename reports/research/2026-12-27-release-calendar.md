# US release calendar at the year boundary

The [December Federal Reserve calendar](https://www.federalreserve.gov/newsevents/2026-december.htm) puts the December 8 and 9 meeting minutes at 14:00 Eastern on December 30.
In Singapore that is 03:00 on December 31.
The minutes concern the [December 9 decision](https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm) to increase the target range by 25 basis points to 4.00% to 4.25%.
Treat the minutes and the decision as separate releases about the same meeting.

## Scheduled times

The [January BLS list](https://www.bls.gov/schedule/2027/01_sched_list.htm) gives four dates for the same series tracked in the pilot.
The last column uses the [NYSE regular equity opening time](https://www.nyse.com/trade/hours-calendars) of 09:30 Eastern.
A negative number means the release precedes the open.

| Release | New York | UTC | Singapore | Minutes from open |
| --- | --- | --- | --- | ---: |
| FOMC minutes | Dec 30 14:00 | Dec 30 19:00 | Dec 31 03:00 | +270 |
| November job openings | Jan 5 10:00 | Jan 5 15:00 | Jan 5 23:00 | +30 |
| December employment | Jan 8 08:30 | Jan 8 13:30 | Jan 8 21:30 | -60 |
| December consumer prices | Jan 13 08:30 | Jan 13 13:30 | Jan 13 21:30 | -60 |
| December producer prices | Jan 14 08:30 | Jan 14 13:30 | Jan 14 21:30 | -60 |

For a study starting 35 minutes into a normal session, the first scheduled check would be five minutes after job openings and 95 minutes after each 08:30 release.
That design would miss the immediate reaction in both cases.
Three of the four economic releases also occur before regular-session prices are available for that date.
Any prospective study of surprises needs separate timestamps for the forecast, the first actual figure received and later revisions.
Neither the schedule nor the first bar after the open establishes those timestamps.

The Fed also schedules December 24 statistical releases for December 28 due to the federal office closure.
The [revised 2027 FOMC schedule](https://www.federalreserve.gov/newsevents/pressreleases/monetary20261112a.htm) lists January 26 and 27 for the next meeting.
No January announcement time is assumed.

## Recheck of the frozen list

All nine [watchlist entries](../../configs/event_watchlist_2026.json) have elapsed.
The [November](https://www.bls.gov/schedule/2026/11_sched_list.htm) and [December](https://www.bls.gov/schedule/2026/12_sched_list.htm) BLS schedules confirm job openings at 10:00 on November 3 and December 1.
They confirm employment, CPI and PPI at 08:30 on November 6, 10 and 13 and December 4, 10 and 15 respectively.
The [FOMC calendar](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm) confirms the December 8 and 9 meeting.
Only November 6 had saved decisions among the four listed dates inside the original trial.
The [watchlist analysis](2026-12-24-watchlist-coverage.md) explains the limitation.

This review first checked the 2026 calendars, policy statement and exchange hours on December 27 at 03:19:52 UTC.
It checked January BLS dates at 03:22:11 UTC and located the revised Fed schedule at 03:23:35 UTC, opening the revision and rechecking exchange hours at 03:24:03 UTC.
New York and Singapore times were converted with the named time zones for each date.
The future entries are for research only.
No pilot files, trading permissions or maintenance dates changed.
