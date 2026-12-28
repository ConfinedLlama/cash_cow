# How much of the archived news appeared in the AI inputs?

Among 4,963 articles eligible at least once, **272 appeared in a saved packet (5.48%)**.
The remaining 4,691 never appeared.
The eight-item cap applied to all 44 packets, including all 42 without a reported gap.
This measures the selection of articles from a local archive.
It cannot establish whether omitted articles mattered for any decision.

## Two denominators

Each article can qualify for more than one decision.
Counting each eligible article once per packet measures the share selected across all decision opportunities.
Counting each article once across the trial instead measures how many different articles the model could have encountered over time.

| Saved collector flag | Packets | Eligible article and packet pairs | Selected pairs | Share selected | Different articles eligible | Different articles selected |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gap | 2 | 2,354 | 16 | 0.680% | 1,178 | 8 |
| No gap flag | 42 | 41,393 | 336 | 0.812% | 4,954 | 264 |
| All | 44 | 43,747 | 352 | 0.805% | 4,963 | 272 |

The two flagged packets contained the same eight article IDs.
An article can be eligible in both groups, so adding their distinct counts would double-count 1,169 articles.
Two observations cannot support a claim that gaps caused a lower selection rate.
The [earlier input audit](../daily/2026-12-27.md) had already identified repeated articles.

## Reconstruction

This retrospective question and both denominators were recorded locally on December 28 at 00:54:56 UTC, before calculating the eligible sets.
Run `python -m cash_cow.paper.packet_news_audit --directory data/telemetry/paper_ai_v1` and read `selection`.
For each packet, use the inclusive four hours ending at its timestamp for publication and require local observation by that timestamp.
Use one ID for multiple eligible revisions and check selected content against the latest locally observed revision, allowing tied observations.
The audit withholds selection metrics if packet validation fails.
A second calculation scanned 19,087 archived revisions independently for each of the 44 distinct decision times and reproduced every count in the table.
The output contains aggregates only.

The archive records poll starts, so the timestamps do not prove when network responses arrived.
All 352 items matched, but 41 packets had ties at the eighth slot.
As many as 199 slots could have changed if tied items had been ordered differently.
We cannot tell whether any replacement would have changed a proposal.
A gap flag describes collection history and an absent flag does not certify full feed coverage.
No news was fetched into the archive, no proposal was regenerated and no execution or return was modeled.
