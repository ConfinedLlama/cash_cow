# December 2: fixed-trial closeout protocol and service verification

## Current observation

The installed LaunchAgent still selects `paper_ai_v1`, with 519 launches, last exit code 0 and no running worker.
The launch count matches the clean-stop observation after yesterday's console fix; no additional launch is visible in these snapshots.
The durable state, event journal, subscription ledger and news-status hashes also match yesterday's final audit.
This supports a stable stopped service, not a healthy trading service or continuous historical uptime.
STOP retains its November 23, 18:08:22.092664 UTC modification time; it was neither removed nor rewritten.

Fresh authenticated broker checks at December 2, 08:01:49 UTC passed identity and reconciliation: USD 2,000 sleeve cash, zero positions, zero open orders, zero pending intents and zero cash difference.
There are still no durable order intents, broker order acknowledgements or filled orders.
The last journal event remains stopped, approximately 23.61 hours old at the health check, and the news collector status is similarly stale.
Readiness shows the lid open but battery power, no worker-owned idle-sleep assertion and a post-exit process-manifest mismatch.
No model request, STOP removal, manual restart or funded action was made.

The independent calendar now identifies 19 elapsed sessions: 15 incomplete, four missing and none certified complete.
December 1 is the new missing session; November 24, 25 and 27 remain missing.
December 1 has no accounting close and no AI decisions, so its paper return is unavailable, not 0%, and it is not a HOLD decision.
The unchanged archive contains 44 completed HOLD decisions, 263 proposal events including 219 repeats, and three failed November 3 setup attempts.
No new quota-exhaustion evidence was found; present model availability was not tested.

The fifteen exported November accounting closes retain 0% observed compounded return, USD 0 P&L, USD 0 modeled fill cost and 0% session-close drawdown.
Every exported session remains incomplete, and missing sessions are not filled with zeros.
Complete-calendar-month compounded return, profitable months, 10%-target-hit months and worst month remain unavailable.
These partial observations cannot validate trading skill, fill quality, intraday drawdown or live deployment.

## December 1 independent-day reference

The new immutable IEX minute snapshot adds only the closed December 1 session within the registered evaluation window.
All eighteen prior reference rows reproduce unchanged.
December 1's independent-day sleeve reference is +0.2915058%, after USD 1.389884 modeled cost for two shares, with 390/390 minute bars.
This is not a paper fill or a realized strategy return.
The reference resets USD 2,000 per day, buys whole shares using USD 1,899, and charges max(USD 0.40, USD 0.0035/share) plus 2 bp per side.
Do not compound independent-day reference values into a portfolio return.
The combined reference has 7,228/7,230 minutes; the November 11 and 16 interior gaps remain visible without interpolation.

| Evidence | SHA-256 |
| --- | --- |
| New immutable reference | `35bbbafc4d1b42221ae0d383b6a3c5aac60e01dec0c26c0488ff2cee91b68e9d` |
| Fresh full-trial calendar | `ad556354044a33f5273781afcc97a9ee7b56c860120bb6ec370a1d4b5fab04fe` |
| Unchanged accounting state | `1b0f1c922af1cf265ac37de76998d20f3051add4274f4373f10a11ccd70a2506` |

## Final-session boundary

The independently fetched original twenty-session calendar ends on the December 2 New York session, opening at 14:30 UTC and closing at 21:00 UTC.
In Singapore this is December 2 at 22:30 through December 3 at 05:00.
The scorecard's existing fifteen-minute post-close rule makes the final reference eligible at December 3, 05:15 Singapore, if data and calendar validation succeed.
At this pre-open observation the twentieth session is scheduled, not complete or missing.

The frozen research window and runtime end date are distinct.
`scorecard.START`/`END` limit reference acquisition to November 4 through December 2, while `configs/paper_ai_v1.json` retains `end_date` December 31.
The runner checks STOP or a New York date after that configured end date; reaching twenty scheduled sessions does not itself stop execution.
This is a documented boundary, not a reason to change the frozen runtime configuration during maintenance.
The current persistent STOP already keeps the service stopped.

At the first maintenance after the final session closes:

1. Recheck the actual service, broker positions/orders and unchanged state ownership before interpreting any new record.
2. Fetch to a new ignored immutable reference snapshot using the existing bounded scorecard; retain all earlier snapshots.
3. Evaluate the original twenty calendar dates, including every missing and incomplete session, without rolling the window forward.
4. Preserve publication/receipt times and late accounting closes; do not fabricate a December 1 or December 2 return if no authentic close exists.
5. Report the complete fixed denominator, unique decisions, executions, operational gaps and declared costs separately from any observed partial returns.
6. Keep the research conclusion limited to the evidence; zero complete sessions and zero fills cannot support a strategy-performance or funded-deployment claim.

No new trial start, model budget, strategy parameter or extension is registered here.
Any next candidate needs its own frozen dates, version, evaluation criteria, costs and operational readiness before activation.
The daily engineering automation remains authorized through December 31; closing this evaluation window does not extend trading permission or end that separate maintenance schedule.
Historical 2025+ holdout prices and original losing trials remain untouched.

## Validation

Ninety-two focused tests passed in 0.97 seconds across console/report failure handling, attendance, scorecard and daily reporting.
The actual authenticated calendar fetch returned the original twenty sessions, and the actual scorecard command preserved missing accounting closes and all eighteen prior references.
The final-session Singapore conversion and fifteen-minute eligibility boundary were checked explicitly.
These checks establish reporting and lifecycle behavior, not model availability, executed returns or a profitable strategy.
No production source changed today and yesterday's full-suite result is not presented as a new run.
