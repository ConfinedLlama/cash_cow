# How long after bar close did the runner read a decision?

The median delay from a five-minute bar closing to the runner's first recorded use of a proposal was **29.715 seconds**.
Of 44 first reads, 21 occurred more than 30 seconds after the close and one more than 60 seconds after it.
Each decision was HOLD.
No order followed, so there is no measurement of time to fill.

## Where the time went

| Stage | Minimum, s | Median, s | 95th percentile, s | Maximum, s | Share of total delay |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bar close to packet timestamp | 3.880 | 10.524 | 20.606 | 147.600 | 42.70% |
| Packet timestamp to saved response | 7.025 | 9.576 | 11.667 | 12.778 | 28.53% |
| Saved response to first read | 7.741 | 9.821 | 11.523 | 12.594 | 28.78% |
| Bar close to first read | 22.055 | 29.715 | 40.691 | 166.061 | 100.00% |

The slowest case took 147.600 seconds to reach the packet timestamp, another 8.420 to record the response and 10.041 to log its first read.
The [proposal clock](../../cash_cow/paper/ai.py) starts at the packet timestamp.
Only 18.461 seconds of the 120-second proposal lifetime had elapsed at first use in that case.
An adequate remaining lifetime can therefore coexist with a much older five-minute feature.

The [signal calculation](../../cash_cow/paper/strategy.py) checks the age of the newest completed one-minute bar, then uses the most recent complete group of five.
Its 120-second freshness check applies to the one-minute data.
A 147.600-second interval measured from the five-minute close alone cannot establish a breach of that check.
For a future evaluation, timestamp the receipt of the minute bars separately so data arrival and local scheduling can be distinguished.

## How to reproduce the measurement

The retrospective plan was recorded locally on December 31 at 02:38:32 UTC against `e362b52` after earlier [quote age](2026-12-27-packet-quote-age.md) and [decision lifetime](2026-12-21-decision-lifetime.md) results were known.
Run `python -m cash_cow.paper.decision_coverage --calendar PATH_TO_RETAINED_CALENDAR` and inspect `feature_to_first_poll`.
Use the original 20-session calendar from November 4 through December 2.
The 44 completed decisions cover only five dates.
Each had a recorded first read.
The 219 additional reads are excluded, and no duration is assigned to absent decisions.

Add one minute to the start of the feature's final one-minute bar to obtain its nominal close.
Match the packet timestamp and saved response time to the first logged proposal with the same decision ID.
The packet timestamp precedes news assembly and the response timestamp precedes persistence.
These intervals include work beyond the model call, polling and local scheduling.
The logs cannot isolate network time, model computation or the cause of the longest delay.

Compute each total before taking medians and nearest-rank percentiles across the matched decisions.
Each phase's share divides its summed duration by the sum of the full delays across the same decisions.
Rounded shares can differ from 100% in total.
An independent reconstruction using integer nanoseconds matched the phase totals, counts and distributions.
No new model calls, price retrieval, fees, performance estimates or trading rules enter this calculation.
