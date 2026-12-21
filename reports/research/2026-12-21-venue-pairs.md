# Are the two Arca records independent observations?

On 30 of the 40 dates, both records shared a reported trade identifier.
All 40 pairs agreed on exact reported price, size, condition set and tape.
The pattern held equally often on disputed and comparison dates.
Counting two matching records as two votes for a daily price would overstate what the evidence establishes.

## Sample and rule

The [December 18 study](2026-12-18-closing-prints.md) found two exchange-P records bearing condition 6 on each date.
This follow-up uses its original 20 disputed sessions and 20 matched controls in 2016-2024.
The [December 21 plan](2026-12-21-decision-lifetime.md) was recorded at 01:24:11 UTC before comparing identifiers, sizes and timestamp differences.
The probe manifest still has SHA-256 `c88170c47e9d9d17e7a1714fa3fbb4cbce0ad85ee40a1c1208830de1e6bcaacb`.

Within the first second beginning at the scheduled close, require exactly two such records with distinct timestamps to order the pair.
Keep other counts and timestamp ties unresolved.
Compare the provider's identifier within the same day and venue only.
Use exact decimal prices and sizes before rounding to cents.
Treat missing or incompatible identifier types as unavailable.
The reported separation is the later SIP record timestamp minus the earlier one, without an estimate of feed latency.

| Measure | Disputed | Controls |
|---|---:|---:|
| Ordered pairs | 20 | 20 |
| Missing or extra records, timestamp ties or unavailable IDs | 0 | 0 |
| Same ID with unchanged price and size | 15 | 15 |
| Same ID with changed price or size | 0 | 0 |
| Different IDs | 5 | 5 |
| Exact price agreement | 20 | 20 |
| Second size smaller / equal / larger | 0 / 20 / 0 | 0 / 20 / 0 |
| Same condition set and tape | 20 | 20 |
| Minimum separation in ns | 513,090 | 1,426,000 |
| Median separation in ns | 9,857,920.5 | 14,191,644.5 |
| Maximum separation in ns | 41,780,000 | 41,785,000 |

The fractional nanoseconds in the medians come from averaging the two middle integer observations.
The ten different-ID pairs also had identical economics, so dropping every matching price and size would discard records with distinct identifiers.
Matching identifiers alone cannot prove that two messages refer to one execution.
Neither rule justifies adjusting volume.

## Reproduction

Run `.venv/bin/python -B -m cash_cow.intraday.closing_prints <private-manifest>` and inspect `venue_pairs` in version 3.
An independent pass over the 40 hash-checked responses reproduced both groups and all six timing statistics.
All prior sequence counts, group results, input issues and hashes were unchanged.
Exit 2 still applies to the retained historical evidence.
The [exchange archive checklist](2026-12-20-arca-archive.md) describes the missing correction and official-price records.
No holdout data, trading costs or strategy returns enter this comparison.
