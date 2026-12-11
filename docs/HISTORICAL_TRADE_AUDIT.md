# Historical trade-probe audit

Use this offline command to verify private response snapshots from bounded historical SPY SIP trade queries:

```sh
.venv/bin/python -m cash_cow.intraday.trade_audit PATH/manifest.json
```

The manifest declares endpoint `https://data.alpaca.markets/v2/stocks/trades`, symbol `SPY`, feed `sip` and a `probes` list.
Each probe specifies `start`, `end_exclusive`, `http_status`, `observed_at`, `response_file` and `response_sha256`.
Keep responses and manifests in ignored local evidence directories; never commit raw licensed trades.
Response files must be unique basenames alongside the manifest and match their recorded SHA-256.
Requests must succeed with HTTP 200; the diagnostic does not equate an API failure with zero trading.

The audit rejects intervals outside 2016-2024 UTC or longer than one hour, unordered/out-of-range timestamps, unexpected symbols and invalid price/size values.
Trade timestamps retain nanosecond precision.
The [Alpaca endpoint](https://docs.alpaca.markets/us/reference/stocktrades-1) documents an inclusive end; the acquisition queries use one nanosecond before the diagnostic's exclusive end.
An end-boundary record is rejected rather than assigned to the preceding missing minute.

An empty complete response is labelled `no_records_returned`, not absence of trading or evidence of a halt.
A remaining pagination token produces `partial_response` and CLI exit 2; its count is a lower bound.
Missing pagination metadata is rejected rather than assumed complete.
A successful audit only establishes consistency of the supplied snapshot, not vendor accuracy, independent provenance or bar eligibility under sale-condition rules.
The manifest records the stated feed; a hash does not independently authenticate the provider.
The command performs no network calls, state changes, price reconstruction, validation exemptions or strategy evaluation.
The paper runner and frozen historical validator do not import it.

November 25 correction: a supplied observation time must not lie after the audit time.
Previously a future-dated response manifest could pass; invalid timestamp parsing could also echo private values in a CLI traceback.
Malformed, missing or future-dated evidence now returns exit 2 with a fixed sanitized issue label and no raw payload or path in the output.
The library still raises validation errors for callers to handle; the command is the sanitized reporting boundary.
Subprocess tests exercise the actual command for future times, invalid timestamp text, malformed trade rows and missing response files.
This correction does not change successful historical counts, repair inputs or alter the paper runner.

## Joint trade metadata review

Audit output version 1.1 groups returned records by tape and the full condition set.
Condition order and repeated labels within a record are normalized; records themselves are not deduplicated.
The space character is a condition value and must not be stripped.
Missing or null condition/tape fields remain unknown with explicit counts, including legacy snapshots.
Present condition lists must be nonempty and contain single printable ASCII characters; tape labels must be A, B, C or O.
This validates metadata syntax, not the meaning or eligibility of every code.
Malformed metadata produces the same sanitized CLI review failure as other invalid evidence.
Empty responses have no groups; incomplete pagination still yields only lower-bound counts.

Keep combinations together: a record carrying both F and I is not evidence of two independent eligible executions.
The [Alpaca aggregation rules](https://docs.alpaca.markets/us/docs/market-data-faq) distinguish tape and bar type and apply the strictest rule across a trade's conditions.
The diagnostic does not implement those rules, authenticate historical rule versions, identify corrections or reconstruct an official close.
Use the groups to scope the next evidence request, not to replace prices or relax the historical validator.


## Evidence consistency

Version 1.2 parses the exact manifest and response bytes whose hashes it records, then rechecks those files before returning statistics.
An observed change to either a response or the manifest produces the existing sanitized review-required result without trade counts.
These checks detect ordinary changes during analysis but are not an atomic filesystem snapshot; changes after the final check or reverted between reads may escape detection.
Matching local hashes do not independently authenticate the provider or establish trade eligibility.
