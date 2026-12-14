# Identical article order under file permutations, sensitivity to receipt delay

The offline selector reproduced the same ordered article IDs and revision hashes in all 3,168 comparisons.
A simulated one-minute delay still changed nine of 44 selections, even though all 44 packets still contained eight articles.
Counting headlines alone would have missed every change.

## Design and checks

The [registered rules](../../docs/NEWS_SELECTION_V1.md) and selector were pushed in [8841f91](https://github.com/ConfinedLlama/cash_cow/commit/8841f9130b85165777be4358b4ea2eac917dda07) before the archive run.
The first replay finished at 2026-12-14 08:04:14.623107 UTC.
All 44 previously seen decision times were included, including two packets with recorded coverage gaps.
The original twenty-session pilot has decisions on only five dates.
This is a reproducibility test on known evidence and cannot establish predictive skill.

At each cutoff and delay I compared ascending file order with descending order and eight seeded permutations.
That makes 44 × 8 × 9 comparisons against the ascending reference.
The runner checked the selector code digest and combined archive digest before accepting the results.
An independent calculation sorted the archive by newest observation and source update, kept each ID's first eligible occurrence, then ranked by age and ID digest.
It reproduced the packet changes, lost IDs, changed revisions, empty slots and age statistics.

## Two separate comparisons

With zero added delay, the new ordering changed which articles appeared in 39 packets relative to the original saved inputs.
It displaced 146 of the original 352 article appearances.
The other five packets retained their members in a different order.
This rule therefore cannot be substituted into the historical decision record.

The table below instead holds the new ordering rule fixed and varies only the simulated receipt delay.
Each row compares against its zero-delay selection.

| Seconds added to each poll start | Changed ordered packets / 44 | Lost ID appearances / 352 | Changed revisions of retained IDs | Empty slots |
|---:|---:|---:|---:|---:|
| 0 | 0 | 0 | 0 | 0 |
| 1 | 0 | 0 | 0 | 0 |
| 5 | 0 | 0 | 0 | 0 |
| 15 | 1 | 8 | 0 | 0 |
| 30 | 5 | 38 | 0 | 0 |
| 60 | 9 | 57 | 0 | 0 |
| 120 | 10 | 59 | 0 | 0 |
| 300 | 38 | 270 | 0 | 0 |

The newest selected poll began between 10.29 and 1,568.85 seconds before the cutoff, with a median of 171.60 seconds across 44 nonempty packets.
That minimum explains why one and five seconds displaced nothing in this sample.
No measured network delay is available.
A uniform shift preserves relative ordering within the archive and cannot represent every combination of page delays, interruptions or source revisions.
Repeated articles across decisions make these observations dependent.

## Reproduction and limits

Run `.venv/bin/python -B -m cash_cow.packet_research.news_replay` with the retained private archive.
It stops on unverified inputs or an ordering mismatch and emits only aggregate results.
The focused selector, replay and packet suites passed 38 tests.
Synthetic controls cover an exact deadline, a delayed correction falling back to its prior revision, an empty packet, a deliberately broken permutation and a changed archive.

A future collector should preserve completion time by response page, the ordered revision identities, and the observed gap status.
The tie rule provides repeatability without establishing relevance or actual availability.
Do not pick a preferred delay using the original decisions.
No prompts, prices, trading rules or service state changed.
The replay made no model request, generated no orders and measured no return or execution cost.
