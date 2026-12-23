# Why the saved AI decisions produced no entries

Across the five dates with decisions, the AI always proposed HOLD.
The opening range rule also produced no entry on those same 44 observations.
None of the saved closes exceeded the first 30 minutes' high.

| New York date in 2026 | Completed while flat | AI HOLD | AI qualifying BUY | Opening range plus VWAP | Within spread at capture |
| --- | ---: | ---: | ---: | ---: | ---: |
| November 5 | 16 | 16 | 0 | 0 | 16 |
| November 6 | 13 | 13 | 0 | 0 | 13 |
| November 12 | 6 | 6 | 0 | 0 | 6 |
| November 18 | 8 | 8 | 0 | 0 | 8 |
| November 23 | 1 | 1 | 0 | 0 | 1 |
| Total | 44 | 44 | 0 | 0 | 44 |

## What stopped an entry?

The [paper runner](../../cash_cow/paper/runner.py) uses the AI decision in place of the opening range entry flag.
A BUY with confidence at least 0.60 would pass that decision check.
There were no BUY proposals at any confidence, so lowering the confidence threshold alone could not have turned a saved response into a BUY.
The runner returns before the spread test for a flat account with HOLD.
All captured quotes had spreads no greater than 10 basis points of the midpoint.
The later quotes at the time the runner read a proposal could differ.

The [comparison rule](../../cash_cow/paper/strategy.py) requires the close to exceed both the opening high and the cumulative volume-weighted typical price.
A follow-up count at 01:34:34 UTC found that 19 closes cleared only the volume-weighted price and 25 cleared neither level.
This breakdown was exploratory, after learning that the joint count was zero.
The signals share price inputs, so agreement supplies no independent evidence about trading skill.

## Reproduction and limits

The retrospective comparison was specified locally at 01:30:15 UTC on December 23 against `1822e2c`, with the 44 HOLD decisions already known.
The scope was the original November 4 to December 2 trial and its existing parameter values.
No new prices, trades, cost estimates or returns enter this comparison.

```sh
.venv/bin/python -B -m cash_cow.paper.feature_audit --calendar .local/daily/2026-12-03-evidence/calendar.json --compare-entries
```

The command checks saved fields against the first archived bar snapshot and the matching prior journal observation.
It withholds the comparison on failed checks, separates unfinished and nonflat records and counts each saved decision once.
An independent decimal calculation checked the two price comparisons, spread inequality and qualifying BUY totals by date.
The 263 logged reads include 219 repeats.
The [coverage review](2026-12-22-feature-slots.md) identifies 1,144 scheduled five-minute intervals, of which only 44 had a completed flat decision.
The other 1,100 remain unknown.
These observations cannot reconstruct what a full session under either strategy would have earned.
The original closeout provenance warning remains open.
