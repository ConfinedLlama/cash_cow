# How often did the saved news include the newest publications?

The trial selected articles by when the collector first observed their revisions.
Ranking the same eligible articles by publication time would have retained **208 of 352 selected IDs across decisions (59.09%)**.
The remaining 144 selections would have differed.
Every saved packet shared at least one article with the newest publications.

| Collection history | Packets | Selected slots | Minimum shared | Maximum shared | Overlap |
| --- | ---: | ---: | ---: | ---: | ---: |
| All | 44 | 352 | 208 | 208 | 59.09% |
| Reported gap | 2 | 16 | 4 | 4 | 25.00% |
| No gap flag | 42 | 336 | 204 | 204 | 60.71% |

The counts compare membership within each packet, irrespective of display order.
An article appearing across several decisions counts once per decision.
The two flagged packets had identical saved ID sets and provide little independent evidence about interruptions.
The [December 28 selection analysis](2026-12-28-news-selection.md) gives the full pool sizes.

## How the comparison works

This retrospective plan was recorded locally on December 29 at 01:20:36 UTC against `68a9694`, after the earlier poll-order and coverage studies.
Run `python -m cash_cow.paper.news_revision_study --directory data/telemetry/paper_ai_v1` and inspect `publication_overlap`.
First require each saved item to match the archive under the original selection rules.
Keep only revisions observed by the decision and published in the preceding four hours, including both endpoints.
For each ID use the latest eligible observation and retain the full publication timestamp, including nanoseconds.
If equally recent revisions disagree on that timestamp, the packet remains in the count but contributes no measured slots.
There were no such packets in this sample.

Articles published strictly after the eighth publication timestamp necessarily qualify.
At that boundary, selecting previously omitted IDs first gives the minimum saved overlap and selecting saved IDs first gives the maximum.
Those bounds agreed for every packet.
A second calculation sorted raw timestamps as integer nanoseconds with both tie orders and reproduced all three rows.

The [original poll-time selection](2026-12-28-news-selection.md) had ties across the eighth slot in 41 packets.
This separate calculation holds the saved packets fixed and varies publication-time ties only.
A later poll can pick up a new revision of an older article.
Neither clock establishes the exact network receipt time, article relevance or the best way to trade.
No model was queried, no orders were simulated and no prompt, selector or cost assumption changed.
