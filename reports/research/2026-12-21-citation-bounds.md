# Could a tie change which cited articles appeared?

Two of the four cited articles could have fallen outside the eight saved slots under another ordering of articles observed at the same time.
The other two would be included in every such ordering.
These are bounds on what would be shown to the model.
They say nothing about what it would cite or decide if shown other stories.

## Method

The [diagnostic plan](2026-12-21-decision-lifetime.md) was recorded on December 21 at 01:24:11 UTC before measuring these bounds.
The [earlier replay](2026-12-13-news-selection.md) already established that selection could depend on file order.
Instead of sampling more orders, count the feasible choices separately at each cutoff.

Use all 44 saved packets and the same archive as the [freshness study](2026-12-20-news-freshness.md).
Keep the four-hour publication window, observed-by cutoff, latest observation per ID and eight newest slots.
Count each saved cited ID once per packet.
IDs newer than the final observation group always remain included.

Suppose T IDs tie for S remaining slots, C of those IDs were cited, and F citations precede the tie.
There are T minus C uncited IDs in the group.
Filling the slots with uncited IDs first gives a minimum retained count of `F + max(0, S - (T - C))`.
The maximum is `F + C` because the saved selection is feasible.
If S is less than T, each tied ID can be excluded individually, even when some cited IDs must survive together.
Packets with fewer than eight eligible IDs retain every citation.

## Observed bounds

| Packets | Total | Selection ties | Citing packets | Saved citations | Minimum retained | Maximum retained |
|---|---:|---:|---:|---:|---:|---:|
| All | 44 | 41 | 4 | 4 | 2 | 4 |
| Collector gap subset | 2 | 2 | 0 | 0 | 0 | 0 |

For each of the two vulnerable packets, 15 IDs competed for eight slots.
Each had a single citation in that group.
In the other two packets the cited ID preceded the boundary group.
Neither collector gap packet had a citation.
Extrema allow a separate ordering per packet and do not imply one fixed file traversal attains every extreme.
There is no assumption of random selection.

## Checks and limits

Run `.venv/bin/python -B -m cash_cow.paper.news_revision_study --directory data/telemetry/paper_ai_v1` and read `citation_bounds`.
An independent exact-time aggregation matched the counts, and synthetic tests enumerated all selections for groups of up to 11 IDs and at most eight slots.
The 352 matched appearances, earlier revision and freshness counts and combined archive digest were unchanged.
The 44 decisions remain HOLD.
No model replay, estimated trading impact, costs, new prices or changes to the selector were involved.
