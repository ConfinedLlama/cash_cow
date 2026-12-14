# Reproducible news selection v1

This December 14 protocol freezes an offline input diagnostic before its first archive replay.
Yesterday's [file-order study](../reports/research/2026-12-13-news-selection.md) already showed that 41 packets admitted different article sets when timestamps tied.
This is a known development sample.
The question is whether a fixed tie rule produces the same ordered evidence under every tested traversal and how sensitive those selections are to delayed receipt.

## Inputs and rule

Use all 44 archived decisions from the November 4 to December 2 pilot with no replacement dates.
The combined manifest of the private news and decision files must equal `35b57a4390337d51d3c50eb08063f94f797d8c12b8f3c7a063d5639152350605`.
Use the [packet audit](PACKET_NEWS_AUDIT.md) to verify every saved item before comparisons.
The SHA-256 of `cash_cow/packet_research/news_selection.py` is `5ed7ded32ad525309b3bb4c95e04bbbe9cb28c59d5ae5028f29bd94a7c55d91f`.

Each input requires a nonblank normalized string article ID, a revision digest and aware publication, update and receipt timestamps in chronological order.
Use the four-hour publication window through the cutoff, inclusive, and discard revisions whose receipt would be later than the cutoff.
Select the most recently received revision of each ID, using the later source update if receipt times tie.
Conflicts still tied for the latest eligible version invalidate that comparison, even if the article might end up outside the first eight.
Identical duplicates collapse to one.

Rank by descending receipt instant, then ascending SHA-256 of the UTF-8 article ID, then ascending ID.
Take at most eight.
This fixed tie rule avoids relying on directory order, alphabetical headline order or increasing vendor IDs.
It is arbitrary and gives no guarantee of relevance, fairness or representativeness.
It may systematically favor the same article when a tied batch appears in several decisions.

## Fixed replay checks

For genuine future observations, the receipt clock must describe completed delivery.
The frozen archive lacks that clock.
For this diagnostic only, assign the same delay to every poll start in a scenario.
Test 0, 1, 5, 15, 30, 60, 120 and 300 seconds without estimating their probabilities.
Zero represents the optimistic proxy, and 300 seconds represents the nominal collection cadence.
These scenarios neither reconstruct actual latency nor bound all possible page-specific delays.

At each delay and cutoff, compare ascending and descending archive filenames plus eight permutations of the eligible publication window using Python `random.Random` seeds 0 through 7.
Require identical ordered pairs of article ID and revision digest across all ten traversals.
Any mismatch or unverifiable source fails the check, without discarding the packet or revising the rule.
Report comparisons made and retain collector-gap packets in the denominator.

At zero delay, compare ID membership and order with the original saved packets.
For each delay compare with the zero-delay selector, counting changed ordered packets, lost ID appearances, changed revisions for retained IDs, and unfilled slots.
Count each article once per packet and retain repeat appearances across packets.
A lost ID may be replaced by another article or leave an empty slot.
Also report the distribution of elapsed time from the newest selected poll start to the decision cutoff for nonempty zero-delay packets.

Do not use model actions, confidence, citations, later news or prices to choose among rules.
No strategy, return, order, model request, benchmark trade or new market data enters the analysis.
Trading costs and drawdown are inapplicable.
Preserve the original strategy, prompts, closed window and historical holdout.
This diagnostic grants no approval for deployment.
