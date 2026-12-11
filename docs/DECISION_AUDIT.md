# Read-only decision evidence audit

Run `.venv/bin/python -m cash_cow.paper.decision_audit --config paper_ai_v1` to inspect the saved model decisions, subscription attempt ledger and proposal polling events.
The command makes no model or broker request and never repairs the archive.
Its output contains aggregate counts, fixed issue labels and a source-manifest hash, without headlines, rationales, article IDs or broker credentials.
Exit 2 requests review; it does not authorize restarting trading or clearing a halt.

Unique saved decisions and repeated proposal polls are separate measures.
Failed and pending records remain in the evidence, and setup/diagnostic attempts remain separate from market decisions.
A completed HOLD is not an order, and an absent decision is not a HOLD.
An integrity pass does not establish complete market coverage, provider quota, current authentication or profitability.

## Subscription dates

Every market attempt must belong to the New York session date in its saved decision packet.
A matching slot hash in a different day's ledger is insufficient, including a duplicate copied alongside the correct original entry.
The audit reports `market_usage_session_mismatch` for that invalid join.
Dates later than the audit clock's New York date report `future_usage_date`, including setup and diagnostic attempts.
Both failures retain the attempts in aggregate usage counts rather than removing them to improve the denominator.
Malformed dates and missing decision records remain separate errors.
The counts are observed ledger entries, not a certified reconstruction of provider billing or remaining plan allowance.

Files are read separately, so concurrently changing evidence can require a repeat audit.
These checks do not make the reads atomic or certify every packet feature calculation.
Original failed sessions and losing results must remain preserved when investigating a discrepancy.
