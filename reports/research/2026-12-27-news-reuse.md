# How often did the paper AI see the same news?

Of 352 saved article appearances, 80 (22.7%) repeated an ID from the immediately preceding decision that day.
Seven of the 39 consecutive pairs contained exactly the same set of article IDs.
Each of the four cited IDs was appearing for the first time that day in the saved decisions.
Four citations cannot establish a preference for new information.

## Comparison

The December 27 plan was recorded at 03:19:16 UTC against `1da969b` before measuring reuse in the already known 44 HOLD decisions.
The local plan digest is `915fe98e009a485d728d062dff2c7394f255f2d2ddb42d47f81be3a733b2112c`.
The [revision study](2026-12-19-news-revisions.md) and [freshness analysis](2026-12-20-news-freshness.md) address different questions.
An item can be recent and still appear in multiple decisions.

Sort packets by their saved cutoff and restart the comparison at midnight in New York.
Use the previous saved packet even when scheduled decisions are missing between observations.
With equal cutoffs, the sequence is unavailable.
Compare an article with its own most recent saved fields that day, without importing a later revision.
Count citations once per ID per packet.

| Article appearances | All packets | In packets with a coverage gap | Cited |
| --- | ---: | ---: | ---: |
| First that day | 272 | 8 | 4 |
| Also in previous packet, unchanged | 79 | 8 | 0 |
| Also in previous packet, changed | 1 | 0 | 0 |
| Returned after absence, unchanged | 0 | 0 | 0 |
| Returned after absence, changed | 0 | 0 | 0 |

Only the update and observation times differed on the one changed item.
The first packet on each of five dates had no prior comparison.
Among the remaining 39 packets, 21 had no ID in common with their predecessor, 11 overlapped partially and seven matched the entire set.
No pair had an empty packet.
The gap column selects the current packet after comparing against the full sequence.
Of the two packets with gaps, one began a date and one repeated all eight IDs unchanged.

## Verification and limits

Run `.venv/bin/python -B -m cash_cow.paper.news_revision_study --directory data/telemetry/paper_ai_v1` and inspect `reuse`.
The combined evidence manifest remained `35b57a4390337d51d3c50eb08063f94f797d8c12b8f3c7a063d5639152350605`.
A separate calculation grouped occurrences by session and article and reproduced the counts.
Distinct IDs can still describe the same event.
These saved packets cannot establish complete news coverage, independent information, trading performance or the reason for any decision.
