# Daily closes within observed minute ranges

Run `.venv/bin/python -m cash_cow.intraday.close_range_audit` against the retained pre-2025 cache.
The command performs no networking, strategy experiment or source modification.
It preserves original input issues and exits 2 while validation remains blocked.

The diagnostic compares each original daily close and its independent reference against observed regular-session minute high-low ranges.
Membership means `low <= comparison_price <= high` with inclusive boundaries and no tolerance.
It reports the number of containing bars, whether the comparison lies outside the entire observed regular-session envelope, and the latest containing bar's end relative to the scheduled close.
A zero-minute offset means the final regular minute ends at the scheduled close.
That offset is not a timestamp of an execution or proof that a close is stale.
An interval between recorded low and high need not contain a transaction at every possible price.

Exact final regular-session and closing-boundary bars are assessed separately, using the exchange calendar for early closes and daylight-saving changes.
The closing-boundary bar starts at the scheduled close and can mix auction or post-session trades.
Its range does not establish an official auction price or trade eligibility.
Missing exact bars remain null and are never replaced by a nearby bar.
Missing regular minutes remain in each session's coverage count.
If no regular observations exist, range membership and the observed envelope remain unavailable.

Every session participates in either the original greater-than-10-bp discrepancy group or the within-threshold control group.
The original comparison remains `(reference / daily - 1) * 10000`.
The output provides aggregate counts for both groups and individual diagnostic rows for the original discrepancies.
Control observations are descriptive comparisons from the same previously inspected history, not fresh validation or a new holdout.
Raw prices and licensed bars are not emitted.

The input audit verifies retained source and manifest hashes.
The range diagnostic parses bytes matching those hashes and rechecks all bindings before returning results.
It rejects malformed ranges, duplicate or unordered timestamps, missing daily dates, nonfinite comparisons and reserved historical dates.
Parser and filesystem failures yield a fixed sanitized issue label.
Sequential checks cannot guarantee an atomic filesystem snapshot or independently authenticate a vendor.

No endpoint, range or apparent timing advantage selects a replacement close.
Official market identity, auction or fallback status, sale-condition eligibility and correction vintage still require independent evidence.
The frozen validator, historical costs, original results and running-strategy configuration remain unchanged.
