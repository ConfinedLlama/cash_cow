# Which market days did the paper decisions cover?

The 44 completed AI decisions fell on five of the original 20 dates.
The SPY reference was negative on four of those five dates.
It was positive on all five dates with missing accounting.
A comparison restricted to dates with decisions would give a very different picture of the market from the full calendar.

## Grouping by observed decisions

The table uses the original [December 3 closeout rows](paper_ai_v1_closeout_2026-12-03.json).
Each date counts once, whether the model completed one decision or sixteen.
The last column divides the sum of absolute daily reference returns in a group by that sum over all dates.
It describes the size of the reference movements on those dates, with no adjustment for how much of each day the runner observed.

| Record on the date | Dates | Positive | Negative | Median absolute reference return in bp | Share of total absolute returns |
| --- | ---: | ---: | ---: | ---: | ---: |
| Incomplete with decisions | 5 | 1 | 4 | 25.28 | 27.95% |
| Incomplete without decisions | 10 | 4 | 6 | 66.09 | 57.82% |
| Missing | 5 | 5 | 0 | 29.15 | 14.23% |
| Full window | 20 | 10 | 10 | 29.69 | 100.00% |

The incomplete dates without a single completed decision account for over half of the total absolute reference returns.
One observation also dominates the five dates with decisions.
In a follow-up concentration check, November 5 alone accounted for 328.10 of the group's 416.84 absolute basis points (78.71%).
That full-day movement could have occurred outside the periods with a decision.

## Sensitivity to missing reference minutes

November 11 and 16 each lack one interior minute in the retained SPY data.
Both fall in the incomplete group without decisions.
Excluding them for this check leaves 18 dates with nine positive and nine negative reference returns.
The share for dates with decisions rises to 30.56%, while dates with incomplete accounting coverage and no decision still account for 53.88%.
The five missing dates contribute 15.56%.
The main comparison retains all 20 dates and leaves the five missing paper returns unavailable.

## Reproduction and limits

The plan was recorded locally on December 29 at 01:20:36 UTC against `68a9694` after the daily reference results were already recorded in the repository.
For each row, group by `coverage` and whether `ai_decisions.record_statuses.completed` exceeds zero.
Use the sign of `spy_reference.return` for the counts and its absolute value times 10,000 for basis points.
Repeat on rows with `spy_reference.missing_minute_count` equal to zero.
Decimal arithmetic on the pinned file and an independent grouped calculation on recomputed scorecard rows agreed at the displayed precision.

The [original comparison](2026-12-03-paper-ai-v1-closeout.md) resets USD 2,000 daily and permits up to USD 1,899 in whole shares.
Each side includes the greater of USD 0.40 or USD 0.0035 per share plus two basis points of notional.
The returns include cash left uninvested and modeled costs.
Summing absolute values measures neither portfolio growth nor foregone profit.
The sample cannot establish why the service missed certain dates or what the model would have done.
The unresolved state checksum limits verification of the paper records.
This retrospective study uses no new prices or model inputs and changes no evaluation dates.
