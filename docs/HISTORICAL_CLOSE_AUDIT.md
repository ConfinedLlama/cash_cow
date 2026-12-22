# Historical close-definition diagnostic

Run `.venv/bin/python -m cash_cow.intraday.close_audit` to compare the existing 2016-2024 SPY cache without fetching or modifying prices.
The command verifies the original input manifests and reads the exact bytes matching each verified file hash.
It rechecks all three data files and all three manifests after comparison and includes both sets of hashes.
A file swapped before the comparison cannot contribute prices by reverting to the original bytes during the calculation.
These sequential checks cannot detect every change between reads.
It retains every original input issue and exits 2 while validation remains blocked.

For every scheduled NYSE session it compares the reference daily close against four separately labelled observations:

- The original Alpaca daily close.
- The exact final regular-session minute's close, using the exchange calendar including shortened sessions and daylight-saving changes.
- The close of the minute beginning at the scheduled closing time, which may contain auction or post-session trades.
- The close of the last observed minute on that New York date, which is not necessarily an official closing price.

Differences use `(reference / comparison - 1) * 10000` and are basis-point price discrepancies, not investment returns.
Output includes availability, missing boundaries, counts above the unchanged 10 bp threshold, maxima and detailed comparisons for the original discrepant dates.
No nearby minute replaces a missing exact boundary, and a favorable comparison does not erase the original mismatch.
The command publishes derived differences only, never raw price series.
Invalid evidence produces a fixed sanitized issue label.

[Alpaca's aggregation documentation](https://docs.alpaca.markets/us/docs/market-data-faq) distinguishes minute and daily trade-condition eligibility.
A minute bar at the closing boundary is not itself an official auction record.
The [SEC's closing-price explanation](https://www.investor.gov/introduction-investing/investing-basics/glossary/closing-price) explains why different quotation services may report different closing prices.
These definitions motivate the diagnostic but do not establish the cause of any particular historical discrepancy.
A documented independent source and versioned evaluation decision are still required before changing the frozen validator's price basis.
The module is not imported by the paper runner or historical strategy pipeline and grants no backtest approval.


## Input provenance guard

The shared `cash_cow.intraday.input_audit` verifies both Alpaca downloads against their sidecar manifests and the comparison SPY file against `data/manifest.json` before computing diagnostics.
It rejects duplicate JSON keys at every depth, including repeated digests.
The fixed Alpaca inputs require the original SIP provider, raw adjustment, distinct one-minute and daily roles, and the UTC extraction interval from January 1, 2016 through the start of January 1, 2025 exclusive.
The original sidecars identify SPY through the file path and SIP through the provider label.
If a sidecar supplies an additional symbol or feed, it must agree.
Every bar timestamp must fit those UTC bounds, even if a post-cutoff bar would still fall on the previous New York calendar date.
The validator checks hour, minute and second ranges in each original timestamp before parsing the column.
For example, a later row stamped `23:59:60` can otherwise become the following day's midnight and falsely match a reference session.
The original exchange-local boundary diagnostic continues to flag rows inside the UTC request but outside the local date range.
The Yahoo reference has its own declared start of January 1, 2006 and the same exclusive end date.
The checker verifies that its unfiltered SPY dates fit this interval and match the recorded first and last dates before aligning to the shorter bar history.
All three sources require positive integer row counts matching the parsed records.
It parses the exact verified bytes, records separate source and manifest hashes, and rechecks those files after analysis.
Missing or malformed manifests, mismatched hashes and observed changes produce a review failure without price-discrepancy results.
The input CLI emits a fixed sanitized issue instead of exposing parser or filesystem details.
Preserve original manifests and investigate revisions separately instead of rewriting provenance to fit a changed file.
These local checks bind the report to recorded evidence but do not authenticate the vendor, establish official-close provenance or make all filesystem reads atomic.
They do not independently verify the original requests, retrieval timestamps, pagination completeness or vendor coverage.
Changes after the final check or changes reverted between reads may remain undetected.
The frozen validation thresholds and historical holdout are unchanged.
