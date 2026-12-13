# File order changed the news selected for 41 of 44 packets

Two replays of the original selector shared no article IDs for 13 of the 44 decisions.
Both used identical data, packet cutoffs and eligibility rules.
The only difference was how the selector visited files with the same observation time.
This is evidence that reproducing the model inputs requires preserving the actual packet or specifying a tie rule.

## Evidence and timing

The [archive audit](../../docs/PACKET_NEWS_AUDIT.md) completed at 08:07:30 UTC on December 13.
All 352 saved item appearances across the 44 packets matched the latest eligible saved revisions of 272 distinct articles.
Two packets retained an explicit collector coverage-gap flag.
Of 19,087 revisions, 19,029 distinct articles were represented and 53 had more than one revision.
No selected article had two latest revisions tied at its packet cutoff.

The frozen collector assigns its poll-start timestamp to an entire batch.
The original selector keeps the latest observed revision per article and sorts by observation time, retaining the first eight.
Equal keys preserve traversal order.
In 41 packets the eighth and ninth eligible article had the same observation time.
The largest such group was 128 articles.
For each group, the smaller of the number selected and number omitted bounds how many different article IDs could replace the selected ones.
The sum of these bounds was 199.

## Traversal sensitivity

After observing those ties, I tested two fixed orders of the existing archive file names, lexicographically ascending and descending.
The comparison completed at 08:09:19 UTC on December 13.
This is exploratory input analysis of a previously inspected archive.
It covers all 44 saved decisions, including packets that reported coverage gaps.
There are no additional observations for the other trial dates.

Run `.venv/bin/python -B -m cash_cow.paper.news_order_study` from the checkout with the private archive present.
The program calls the original `news_context` function at each saved observation time on both views of the same bytes.
It disregards the current collector status because that file cannot establish historical health.
It compares membership by article ID and separately counts changes confined to ordering.
Citation counts use distinct IDs within each saved proposal.

| Comparison | Packets with different members | Replaced article slots | Packets with only order changes | Original cited IDs absent |
| --- | ---: | ---: | ---: | ---: |
| Saved vs ascending | 39/44 | 121/352 | 5 | 2/4 |
| Saved vs descending | 40/44 | 142/352 | 4 | 0/4 |
| Ascending vs descending | 41/44 | 199/352 | See scope below | See scope below |

The two orders reached the full 199-slot bound, or 56.5% of slots.
The last row measures set membership between replays.
Only the original packets have observed model responses, so changes in cited IDs are measured against the original proposals.
Four original proposals cited one article each.
The ascending view lost two of those articles.
Selecting the descending view simply because it happened to preserve the four citations would use hindsight.

## Limits and next step

Neither replay sent a prompt, simulated an order or calculated returns.
We cannot infer the direction of a hypothetical trade or a change in profitability.
Repeated appearances of an article or a poll group across packets are dependent.
Archive timestamps cannot prove network completion before each cutoff.
The last observed news remains December 1, and the original trial remains closed.

For the next separately registered trial, specify a deterministic within-batch rule before evaluating outcomes.
Record a completed receipt time and preserve the exact ordered inputs alongside each decision.
Require the same ordered output under permutations of file traversal before any deployment.
No frozen decision, model setting, source archive or running strategy was changed.

The combined archive manifest was `35b57a4390337d51d3c50eb08063f94f797d8c12b8f3c7a063d5639152350605`.
The frozen selector file digest was `b05867938a46ec4f06c3e026b3f3007cd5f3c4a5cf2598a5cf2e78423c7b1337`.
The program checks both the replay bound and input consistency across reads.
The synthetic controls cover eight, ten and sixteen tied articles, citation deduplication, strictly ranked publications, and a later article that must be excluded.
