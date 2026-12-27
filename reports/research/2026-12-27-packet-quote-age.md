# How old was the quote the paper AI saw?

All 44 first reads used a proposal whose original input quote was less than 23 seconds old.
At the final read of each proposal, that same input quote was over 94 seconds old.
Of 263 reads, 131 (49.8%) came more than 60 seconds after the original quote.

The [paper runner](../../cash_cow/paper/runner.py) requests a quote on each eligible pass before it reads a saved proposal.
A repeated read can therefore combine an older model assessment with a newer market check.
The 60-second threshold here describes the saved model input.
There is no evidence of an order sent against an expired quote.
All 44 decisions were HOLD, and the trial had no orders.

## Quote age in seconds

| When measured | Count | Minimum | Median | 95th percentile | Maximum | Over 60 s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Packet assembly | 44 | 0.294 | 0.423 | 0.907 | 1.434 | 0 |
| Response received | 44 | 7.424 | 10.082 | 12.012 | 13.271 | 0 |
| First read | 44 | 18.433 | 19.232 | 22.133 | 22.173 | 0 |
| Last read | 44 | 94.096 | 107.832 | 111.539 | 113.258 | 44 |
| Every read | 263 | 18.433 | 57.862 | 109.462 | 113.258 | 131 |

## Checks and interpretation

The retrospective plan was recorded at 03:19:16 UTC on December 27 against `1da969b` before this measurement.
Its digest is shared with the [news review](2026-12-27-news-reuse.md).
Use the original twenty dates and all completed decisions, including any without later reads in the first two rows.
No decision lacked a read in this archive.
A missing poll would contribute no measured age to the last three rows.
The last row weights proposals with more reads more heavily.
It cannot establish the fraction of market time spent with an old quote.

Run `.venv/bin/python -B -m cash_cow.paper.decision_coverage --calendar .local/daily/2026-12-03-evidence/calendar.json --watchlist` and inspect `packet_quote_age`.
For each stage subtract the original provider timestamp before rounding, retain nanoseconds and count only ages strictly above the configured limit.
Use nearest rank for the 95th percentile.
An independent calculation with pandas timestamps reproduced all counts and statistics.
Existing coverage results matched the earlier run apart from its audit time.
The [lifetime review](2026-12-21-decision-lifetime.md) separately measures the 120-second proposal lifetime.

A future study could record the difference between the original quote and each later executable quote, with both timestamps.
The present calculation cannot measure price drift or establish how a different lifetime would have affected fills or returns.
It changes no model, limit, cost assumption or historical data.
