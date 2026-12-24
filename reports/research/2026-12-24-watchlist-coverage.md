# Which scheduled events appeared in the saved decisions?

Only one of four listed sessions in the original twenty-session trial produced a saved decision.
On November 6 all thirteen completed packets included the scheduled employment release and all thirteen responses were HOLD.
The other 31 completed packets were on dates without a listed event.

| Session in 2026 | Calendar entry | Scheduled New York time | Completed decisions |
| --- | --- | --- | ---: |
| November 6 | Employment Situation | 08:30 | 13 |
| November 10 | Consumer Price Index | 08:30 | 0 |
| November 13 | Producer Price Index | 08:30 | 0 |
| December 1 | Job openings | 10:00 | 0 |

The first November 6 packet was assembled in the 10:05 minute and the last in the 11:05 minute, New York time.
The [BLS release](https://www.bls.gov/news.release/archives/empsit_11062026.htm) gives the embargo time as 08:30 that morning.
The saved calendar entry contains a date, time, label and source link.
It cannot tell us when the system received any actual payroll number.
The [November](https://www.bls.gov/schedule/2026/11_sched_list.htm) and [December](https://www.bls.gov/schedule/2026/12_sched_list.htm) schedules were consulted at 02:50:38 UTC on December 24 and the archived release at 02:52:28 UTC.

The 13 decisions represent 29.5% of the 44 completed packets, but they describe a single event date.
Treating them as thirteen independent tests of employment news would exaggerate the evidence.
There is no observation of a decision on the three other listed dates, and no comparison of strategy returns or counterfactual trades.

## Reproduce the comparison

The retrospective question and counting rule were recorded locally at 02:49:40 UTC on December 24 against `5c415d3` with prior coverage and HOLD totals already known.
The date range remains November 4 to December 2.
The [watchlist](../../configs/event_watchlist_2026.json) matches the version in Git at `323925a`.
This checks the current file and stored packet contents, without proving which file was on disk during a particular request.

```sh
.venv/bin/python -B -m cash_cow.paper.decision_coverage --calendar .local/daily/2026-12-03-evidence/calendar.json --watchlist
```

The optional check compares each saved list in order with all entries whose inclusive date ranges cover that session.
A missing list, disagreement or file change prevents a successful comparison.
Only completed packets enter the timing counts.
Multiple events count separately for timing but the decision counts once per session.
Untimed entries remain separate.
An independent pass checked dates, packet counts and observation times against the saved decisions.
No model, broker, price request or news replay is needed.
