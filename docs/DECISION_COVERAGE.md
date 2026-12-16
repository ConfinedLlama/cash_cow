# Logged decision time in the closed trial

The [health audit](PAPER_RUNNER.md) already reports event gaps, first and last proposals, and problem counts for individual sessions.
This offline diagnostic adds a disjoint time denominator and joins verified unique completed decisions and repeated proposal consumption to it.
It retains every date from the original twenty-session calendar, including missing attendance.

```sh
.venv/bin/python -B -m cash_cow.paper.decision_coverage \
  --calendar .local/daily/2026-12-03-evidence/calendar.json
```

The diagnostic reads the frozen configuration, calendar, state, journal, subscription ledger and decision files.
It reuses attendance, health and decision integrity checks before classification, then checks source hashes and decision-file membership again.
It does not read price snapshots, accounting returns or stored bar files, and makes no network, broker or model call.
Sequential checks cannot detect every competing write that is reverted between reads.

## Time denominator

For each regular session, the clock window begins 35 minutes after the calendar open, matching the frozen runner's flat-account warmup.
It ends at the earlier of the configured entry cutoff and flatten cutoff.
With the retained configuration, a full session contributes 295 minutes and the shortened November 27 session contributes 115 minutes.
The shortened session remains visible because the runner can evaluate proposals before its separate new-entry exclusion.
An empty clock window contributes zero time rather than a negative interval.
These are hypothetical flat-account clock gates, not a count of eligible trades or demonstrated model uptime.
Prior entries, pending orders, signal readiness, data availability and other blockers can further restrict actual decisions.

Each second in the window belongs to one of three regions.

- `after_monitoring_gap_action` covers time after the first explicit journal action whose reason is `monitoring_gap` in that session.
- `pre_action_event_silence` covers earlier intervals between adjacent journal timestamps or calendar boundaries that exceed 120 seconds, clipped to the clock window.
- `pre_action_short_event_intervals` covers the remaining earlier time, with adjacent event intervals at most 120 seconds.

The explicit monitoring action takes precedence over event silence, so time is never counted twice.
An action before the window assigns the entire window to the first region.
An action after the window contributes no post-action time.
An entry filter such as a spread rejection does not create a monitoring-gap marker.
The 120-second diagnostic threshold is the existing health-audit gap threshold, not the runner's 90-second monitoring-gap trigger.
No session state is projected backward from its final blocked flag.

## Decision evidence and interpretation

Completed decisions are counted once at their saved response receipt time after the existing decision audit validates the archive.
Journal proposal polls are counted at their own event time.
The first consumption of each decision and repeated consumption are tracked separately, including polls outside the clock window.
Observations at the entry cutoff are outside the half-open window.
Other interval-boundary observations belong to the following half-open span.
A logged observation at a long interval's boundary is still an observation, and a completed response can occur inside a long journal interval.

No missing decision is assigned HOLD, and repeated polls are not new decisions.
Missing attendance can coexist with separately saved decision evidence and is not relabeled as complete attendance.
Long journal intervals are not measured downtime, and short intervals do not prove successful market-data coverage or eligibility.
Time after a recorded monitoring-gap action does not prove that action alone caused every later absent proposal.
The output cannot estimate lost profitable opportunities or justify changing the frozen strategy.

Exit 0 means a consistent observational partition was constructed, even when attendance remains incomplete or missing.
Exit 2 emits a fixed failure label for unverifiable or changed evidence without private packet text.
Synthetic CLI controls cover missing sessions, real decision receipts inside long journal intervals, duplicate proposal polls, exact entry cutoffs, shortened sessions and competing writes.
No runtime service, telemetry or strategy input is modified.

## Time to first recorded use

The `first_use_timing` section measures how old a packet was when the runner first logged its proposal.
For each completed decision, the audit measures elapsed seconds from packet creation (`context.as_of`) to saved response receipt (`received_at`).
For decisions with an `ai_proposal` event it also measures the wait from receipt to the first logged poll, total packet age at that poll, and the remaining proposal lifetime.
The configured lifetime begins at packet creation, so an event exactly at expiry has zero time remaining.
A later poll of the same decision adds no timing sample, even across a session boundary.
All matched decisions count, including those first used outside the hypothetical entry window.
A completion with no poll contributes only to the response statistics and the count of unused completions.

Each distribution reports its own sample size, minimum, median, nearest-rank 95th percentile and maximum.
An empty distribution has count zero and null statistics.
Calculate percentiles on paired observations before aggregating because percentiles of individual stages do not generally add up.
These wall-clock differences include local processing and scheduling.
They cannot isolate network or model latency, establish uninterrupted availability, or measure order execution.
