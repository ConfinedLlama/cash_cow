# One saved news item would acquire a later timestamp in a replay

Looking up each article ID in the final observed archive would give one of the 352 saved items a revision the collector first observed after the decision.
The provider update time on that revision was already at or before the decision cutoff.
Filtering by provider time alone would therefore miss this case.
The displayed headline, source and publication time were unchanged.
Only the displayed provider update and local first-observation times differed.
No saved proposal cited that item.

## What was compared

At 02:12:06 UTC on December 19 I fixed the question, the archive digest, the comparison fields and the treatment of ties.
This diagnostic uses an already examined archive.
It holds every saved article choice and position fixed, unlike the [selection replay](2026-12-14-news-replay.md).
The scope includes all 44 saved decisions over five dates, including both packets with collector gaps.
The other trial dates have no recorded decisions to compare.

Run `python -m cash_cow.paper.news_revision_study --directory data/telemetry/paper_ai_v1` locally.
The study verifies the original as-of selections, checks the exact file digest list during the comparison and repeats the audit afterward.
It joins each original item to all revisions of its ID over the entire retained archive and finds the latest first-observation time.
A time strictly after the packet cutoff counts as exposure to future observations.
Equal latest times contribute to exposure if late, with no arbitrary choice of text or provider timestamp.
For a unique latest revision, the comparison uses the frozen 350-character headline and 80-character source projection and all three displayed clocks.
The separate provider cutoff check keeps nanoseconds.
No articles are reselected or added.

## Counts and verification

The independent check completed at 02:13:16 UTC, including a reversed traversal.
The implementation ran with a 02:16:16 UTC cutoff and reproduced the counts on manifest `35b57a4390337d51d3c50eb08063f94f797d8c12b8f3c7a063d5639152350605`.

| Unit | Observed | Would use a later observation |
|---|---:|---:|
| Packet | 44 | 1 |
| Distinct selected article | 272 | 1 |
| Displayed article appearance | 352 | 1 |
| Distinct citation within a proposal, summed | 4 | 0 |
| Packets with coverage gaps | 2 | 0 |

Of 19,029 archived articles, 53 had multiple versions among 19,087 saved revisions.
Only two of those IDs appeared in the packets, across three appearances.
None of the selected IDs had a tie for latest observation.
The collector's last saved observation was December 1 at 08:11:56 UTC.
All 34 revision and packet tests passed, including late observations, timestamp ties, changed files, invalid citations and an update one nanosecond beyond the cutoff.

## Implication for future research

Retain the ordered decision inputs, the selected revision digest and completed receipt time.
The archive records poll starts, so it cannot prove availability at the end of each HTTP response.
The hypothetical join shows how replay can introduce later metadata even when every headline looks unchanged.
It does not establish that a historical proposal used future information or that different timestamps would change behavior.
No prompts, orders, costs or returns were generated.
