# Where the paper trial lost five-minute coverage

All 44 distinct decisions were received and first used before the next five-minute interval.
Only 44 of 1,144 nominal intervals had a decision (3.85%).
The missing intervals were concentrated in whole sessions and long stretches at the end of sessions.

| Trial dates | Scheduled intervals | Completed while flat | Before first | Between decisions | After last | Entirely empty dates, in intervals |
|---|---:|---:|---:|---:|---:|---:|
| November 5 | 59 | 16 | 2 | 0 | 41 | 0 |
| November 6 | 59 | 13 | 0 | 0 | 46 | 0 |
| November 12 | 59 | 6 | 0 | 0 | 53 | 0 |
| November 18 | 59 | 8 | 0 | 0 | 51 | 0 |
| November 23 | 59 | 1 | 0 | 0 | 58 | 0 |
| 14 other full-length dates | 826 | 0 | 0 | 0 | 0 | 826 |
| Shortened November 27 | 23 | 0 | 0 | 0 | 0 | 23 |
| Total | 1,144 | 44 | 2 | 0 | 249 | 849 |

Among the 1,100 intervals without decisions, 849 (77.2%) belonged to dates with no decisions.
On the other dates, 249 of the 251 intervals without decisions came after the last decision of the day.
A future operational review should check sustained collection through the cutoff as well as the first response of the morning.
These counts cannot identify the cause of an interruption or how many trades would have qualified.

## Counting rule

The diagnostic plan was recorded at 01:23:35 UTC on December 22 against `5f37892` after the aggregate pilot results were known.
The plan's SHA-256 is `b6e8607762c34252d4a1ac1bc1cab9b52004c9375751560c17eb37a09bfe2dd4`.
This is a retrospective audit of the original November 4 to December 2 trial.

Run `.venv/bin/python -B -m cash_cow.paper.decision_coverage --calendar .local/daily/2026-12-03-evidence/calendar.json` and inspect `feature_slots`.
Use [the same clock windows](../../docs/DECISION_COVERAGE.md) as the earlier time analysis, including missing dates.
Start 35 minutes after the open and enumerate five-minute boundaries strictly before the earlier of the entry and flatten cutoffs.
November 27 contributes to the proposal clock even though new entries were disallowed.
Excluding that shortened date leaves 44 of 1,121 full-session intervals (3.93%).

Assign each completed flat-position packet by the close of its feature bar, one minute after the saved final minute's start.
Record nonflat or out-of-window completions separately, both zero here.
A receipt or first poll counts as in time for this diagnostic only if it precedes the next boundary and the cutoff.
Repeated polls cannot add coverage.
The longest run of empty intervals resets each session.
A day without decisions contributes only to the entire-day category, preventing double counting.
All completed decisions were HOLD and missing decisions have no assigned action.

The [earlier 1.29% measurement](2026-12-21-decision-lifetime.md) uses seconds remaining until expiration, so it answers a different question.
An independent reconstruction from the calendar, packet keys and journal reproduced the counts and longest gaps.
The earlier diagnostic fields were unchanged apart from the audit time.
No return, cost or execution estimate enters either measurement.
