# Which part of the opening range rule was missing?

Of 44 completed flat SPY packets on five dates, 19 closed above the running VWAP estimate.
**None closed above the first 30 minutes' high.**
The closest close was still 14.28 basis points below that high.
The other 25 packets cleared neither threshold.

| Baseline threshold | Strictly above | Equal | Median distance in bp | Smallest shortfall in bp |
| --- | ---: | ---: | ---: | ---: |
| Opening high | 0 | 0 | -47.70 | 14.28 |
| Cumulative volume-weighted typical price | 19 | 0 | -8.22 | 0.98 |

## Interpretation

The [baseline](../../cash_cow/paper/strategy.py) requires the completed five-minute close to exceed both levels.
A VWAP crossing alone would have passed a different rule.
The [AI runner](../../cash_cow/paper/runner.py) replaces the baseline entry flag with the proposal and confidence check.
The opening high therefore explains the absence of baseline breakouts in these packets, but cannot explain the model's 44 HOLD proposals.
No conclusion follows about unobserved minutes or whether a different rule would have made money.

## Method and checks

This is a retrospective breakdown of the [December 27 comparison](../daily/2026-12-27.md).
The HOLD and joint breakout counts were already known.
At 00:54:56 UTC on December 28, before computing this split, the local plan specified the four strict comparisons, equality counts, medians and closest negative distances.
Run `python -m cash_cow.paper.feature_audit --calendar <retained-calendar> --compare-entries` on the retained local files and read `entry_comparison.baseline_gates`.
All 44 packets matched the bar replay and the latest journal observation, including quantity and stressed account value.
Each contributes once, regardless of how many times the runner read it.
Distance equals 10,000 times the difference between close and threshold divided by the threshold.
The smallest shortfall is the magnitude of the nearest strictly negative distance for each column independently.
A second computation from saved inputs using decimal ratios agreed after rounding.
These observations cluster within five incomplete sessions.
Missing intervals stay missing.
There are no simulated executions, transaction costs, parameter changes or return estimates in this comparison.
