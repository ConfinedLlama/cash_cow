# Did the saved bars reproduce the inputs to the AI?

All 44 archived packets agreed exactly with two local records of their quantitative features.
The first saved bars reproduced the inputs and the last matching journal observation through each packet time contained the same values.
These are two records from one system, so agreement cannot verify the provider's feed independently.

## What the archive can explain

| Check | Result |
|---|---:|
| First bar snapshots | 46 |
| Saved decisions | 44 |
| Matches to recomputed features | 44 |
| Matches to journal features | 44 |
| Matches to both | 44 |
| Snapshots without a corresponding decision | 2 |

One snapshot from November 5 had seven observation events with no saved decision for that bar.
One from November 19 had one such observation.
All eight were immediately followed by `ai_waiting_or_unavailable`.
This label covers several paths in the [decision provider](../../cash_cow/paper/ai.py), including an outstanding request or stale news.
It cannot identify which condition applied.
The extra snapshots do not justify adding HOLD decisions to the denominator.

The [clock audit](2026-12-22-feature-slots.md) found 1,100 nominal intervals without a completed decision.
Only two of those intervals have a first bar snapshot.
That leaves 1,098 intervals without either kind of record.
Missing records do not prove missing market activity, model failure or a missed trading opportunity.

## Reproduction

The retrospective plan was recorded with the clock audit at 01:23:35 UTC on December 22 against `5f37892`.
The total packet and snapshot counts were already known.
Run `.venv/bin/python -B -m cash_cow.paper.feature_audit --calendar .local/daily/2026-12-03-evidence/calendar.json` with the original paper archive.
The local snapshot manifest for this review has SHA-256 `de8d041936d308bfba1f2abf6bd67fe5564edc84349137a313f0d7840653dbe7`.

For each snapshot the audit checks the name, session, feed, timestamp precision and numeric bar fields.
It calls the frozen [feature calculation](../../cash_cow/paper/strategy.py) with the session open and saved clock, retaining its contiguous-minute, freshness and completed-bar checks.
It compares the exact saved fields for readiness, bar label, close, opening high and low, volume-weighted price proxy and both signal flags.
The flags are quantitative observations in the packet, separate from the model's proposed action.
A second comparison takes the latest journal observation of the same bar and position quantity at or before packet construction.
No later observation can fill a gap.
The audit rechecks file membership and bytes, emits aggregate counts only and returns exit 2 for unverifiable or inconsistent evidence.

An independent calculation reproduced the opening range and cumulative volume-weighted typical price from the local bars.
The typical price uses the mean of high, low and close for each minute through the last completed five-minute boundary.
A separate pass over all 711 ready journal observations matched their corresponding first snapshot features, including repeated observations.
The file clock is the runner's tick time, which can precede network receipt.
No independent receipt time or guarantee against all concurrent changes follows from this check.
These comparisons leave the original state verification issue open and supply no new execution, cost or performance result.
