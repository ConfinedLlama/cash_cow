# How long did the closed pilot have an unexpired proposal?

At most **1.29%** of the scheduled entry window was between a proposal's first logged use and its expiration.
Counting from response receipt gives **1.41%**.
Neither measure establishes that an order could have been placed.
A large poll count can be misleading because the same decision is often reused.

## Denominator and method

The December 21 diagnostic plan was recorded at 01:24:11 UTC against `c263b75` before measuring the previously observed sample.
The local plan SHA-256 is `bddf91b6ec9c46c17778ff8bf6cc71b368bd61023b20a5e3f7c13dc37b49116a`.
The pilot has 44 completed HOLD decisions from five dates, each with a first poll.
There were 263 proposal polls including 219 repeats.

Keep all 20 original sessions, including missing dates and the shorter November 27 window.
Use the [existing clock partition](../../docs/DECISION_COVERAGE.md), which totals 343,200 seconds.
The configured 120-second lifetime starts when the packet is prepared.
For each completed decision, take the time from receipt to expiry.
Repeat separately from first recorded consumption to the same expiry, excluding completions without a poll in this second measure.
Merge overlapping intervals before intersecting them with the clock regions.
Intervals include the starting instant and exclude the end, so a poll exactly at expiry adds no duration.
A zero-duration interval says nothing about a proposal's action.

| Clock region | Window seconds | From receipt | From first poll |
|---|---:|---:|---:|
| After monitoring gap action | 203,437.270930 | 0 | 0 |
| Earlier journal silence over 120 seconds | 108,102.894518 | 26.728795 | 26.728795 |
| Earlier short intervals | 31,659.834552 | 4,827.982746 | 4,398.927505 |
| Total | 343,200 | 4,854.711541 | 4,425.656300 |

The difference between the two unions was 429.055241 seconds, all in short journal intervals.
Even instant response and consumption of the same 44 packets would allow at most 5,280 seconds, or 1.54% of the scheduled windows.
Model latency alone cannot explain the much larger absence of decisions across the calendar.
An earlier proposal can remain within its age limit after its last recorded poll, including during journal silence.
State changes, a replacement proposal, incomplete attendance and other filters may reduce actual use further.

## Verification

Run `.venv/bin/python -B -m cash_cow.paper.decision_coverage --calendar .local/daily/2026-12-03-evidence/calendar.json` and inspect `proposal_lifetime`.
All previous fields except the observation timestamp were unchanged.
An independent sweep of interval endpoints reproduced both totals and all six region values to the microsecond.
No observed intervals overlapped or needed clipping at entry-window boundaries.
The synthetic tests cover both cases.
No prices, returns, fills or costs enter this retrospective measurement.
Neither the trial window nor any rule changed.
