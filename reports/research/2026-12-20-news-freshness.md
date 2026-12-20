# How recent were the stories in saved decisions?

Of 352 appearances in 44 paper decisions, 307 had been observed within 15 minutes.
Only 302 had been published in that interval.
One of the five older stories had a recent provider update.
The other four had older updates too.
None of the five was cited.

## Matched evidence

The December 20 diagnostic plan was recorded at 01:53:51 UTC against `c8f233b` after the [revision study](2026-12-19-news-revisions.md).
It used the same archive manifest `35b57a4390337d51d3c50eb08063f94f797d8c12b8f3c7a063d5639152350605`.
The plan digest is recorded with the [paired price diagnostic](2026-12-20-overnight-gaps.md).
This is a retrospective description of previously seen packets.

Each saved item must match exactly one eligible raw revision on its projected fields.
The four-hour publication window, observation cutoff, ordering and eight-item limit stay fixed.
For each matched revision compare publication, provider update and local poll start separately with the saved decision time.
A clock is recent from 15 minutes before that cutoff through the cutoff, inclusive.
Use full provider precision, including the nanoseconds hidden in the saved display fields.
The 15-minute interval is descriptive and changes no decision rule.

Each cell reports appearances / distinct articles / distinct packets / cited appearances.
The right column restricts the same calculation to the two packets with a recorded coverage gap.

| Condition | All packets | Gap packets |
|---|---:|---:|
| All saved items | 352 / 272 / 44 / 4 | 16 / 8 / 2 / 0 |
| Recent publication | 302 / 260 / 41 / 4 | 14 / 8 / 2 / 0 |
| Recent provider update | 303 / 261 / 41 / 4 | 14 / 8 / 2 / 0 |
| Recent local observation | 307 / 261 / 41 / 4 | 16 / 8 / 2 / 0 |
| Recent observation, older publication | 5 / 5 / 4 / 0 | 2 / 2 / 1 / 0 |
| Recent update, older publication | 1 / 1 / 1 / 0 | 0 / 0 / 0 / 0 |
| Recent observation, older update | 4 / 4 / 3 / 0 | 2 / 2 / 1 / 0 |
| Older on all three clocks | 45 / 14 / 7 / 0 | 0 / 0 / 0 / 0 |

The two gap packets contained the same eight distinct IDs across 16 appearances.
The two cases of recent observation with older publication in that subset came from one packet.
An article can recur across packets, and a packet can contain both recent and older items.
Rows overlap and their distinct counts cannot be added.
All four citations were recent by every clock, too few to establish a preference or predictive value.

## Checks and limits

Run `.venv/bin/python -m cash_cow.paper.news_revision_study --directory data/telemetry/paper_ai_v1` and inspect `freshness`.
Independent aggregation reproduced all 64 counts.
The archive digest and all earlier revision counts were unchanged.
The comparison refuses ambiguous projected matches or changed evidence.
Local poll start cannot prove receipt, story accuracy or complete coverage.
No provider text is exported, and there is no performance, cost or trading inference.
