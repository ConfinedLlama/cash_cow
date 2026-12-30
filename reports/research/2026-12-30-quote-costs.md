# What two whole shares would cost at the saved quotes

All 44 saved flat decisions could fit two SPY shares within the trial's sizing budget if account cash were sufficient.
At the buffered price ceiling, two shares would have used a median 74.09% of the USD 2,000 sleeve.
Whole shares left about a quarter of capital unused even with a 95% allocation cap.
The model proposed HOLD every time and the paper ledger has no trades.

## Two prices for the same hypothetical round trip

Each calculation uses the bid and ask at one decision time and assumes immediate liquidation at that same bid.
The second scenario prices the purchase at the highest limit allowed by the sizing rule.
The comparison isolates the cost of using the available price buffer without assuming any subsequent market movement.

| Measure across 44 packets | Minimum | Median | Maximum |
| --- | ---: | ---: | ---: |
| Allocation at the ceiling, % of initial capital | 72.2280 | 74.0925 | 75.7530 |
| Quoted spread alone, bp | 0.3000 | 0.6500 | 7.2000 |
| Modeled charges on ask and bid, bp | 6.8884 | 6.9630 | 7.0288 |
| Ask to bid including charges, bp | 7.3202 | 7.5836 | 14.1904 |
| Ceiling to bid including charges, bp | 8.8205 | 9.0839 | 15.6907 |

A basis point here equals USD 0.20 of initial capital.
The two median total costs were **USD 1.52** and **USD 1.82**.
Each row summarizes its own distribution, so adding the median spread to the median charges need not give the median total.
At this size the two USD 0.40 minimum charges account for four basis points by themselves.
Checking only the spread would miss this cost even at a zero spread.

## Reproduction and limits

The local plan was recorded on December 30 at 01:35:39 UTC against `81d3e2a`, after the HOLD count and coverage gaps were known.
Run `python -m cash_cow.paper.feature_audit --calendar PATH_TO_RETAINED_CALENDAR --quote-costs` with the original trial archive.
The diagnostic requires stable evidence and matches each packet to the first bar snapshot and the preceding journal observation including stressed NAV.
It includes one observation per completed flat decision across the five represented dates between November 4 and December 2.
It does not weight by time, repeat cached reads or impute the other 15 dates.

Multiply the ask by 1.0002 and round upward to a cent.
Reserve USD 1 from 95% of the lesser of stressed NAV and USD 2,000, then divide by the ceiling and round down to whole shares.
Only positive sizes enter the cost distributions.
For each side, add the greater of USD 0.40 or USD 0.0035 per share, plus two basis points of that side's notional.
The calculation uses the [v1 sizing and stress rules](../../cash_cow/paper/runner.py) with exact decimal inputs.
A separate decimal calculation using the runner's budget arithmetic reproduced the size counts and all 15 summary values.

These are illustrations of the model's cost assumptions.
The analysis bypasses trading gates and cannot establish available depth, future quotes, latency, actual fees, execution probability or profitability.
The two-basis-point stress allowance could overlap spread costs if it were interpreted as an all-in slippage estimate.
No new signals, executions or returns were generated.
