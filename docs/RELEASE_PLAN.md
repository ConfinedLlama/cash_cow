# Offline release roster planner

The proposed [release capture protocol](RELEASE_CAPTURE_PROTOCOL_V1.md) has no assigned start or active collector.
This offline planner checks a supplied roster and enumerates its fixed retrieval slots before any separately controlled activation.
It makes no network, model or broker request and writes no schedule or telemetry.

```sh
.venv/bin/python -m cash_cow.packet_research.release_plan \
  --roster .local/research/release-roster.json \
  --as-of 2026-12-12T08:00:00Z
```

The path and observation time above are examples, not a frozen live roster.
Keep actual acquisition records and schedule captures private.
The JSON input has exactly `schema: release_roster_v1`, `protocol_id: release_capture_protocol_v1`, `protocol_sha256`, `code_sha256`, `frozen_at`, `prospective_start`, `schedule_sources` and `units`.
Digest fields contain 64 lowercase hexadecimal characters.

Each schedule source has `month` in YYYY-MM form, the exact `https://www.bls.gov/schedule/YYYY/MM_sched_list.htm` URL, `sha256`, `received_at` and `reviewed_at`.
One or two schedule months are allowed, and every source must be used by the roster.
Receipt must precede or equal review, which must precede or equal the freeze time.

Each of eight units has `family`, `reference_month`, `scheduled_at`, `eastern_at`, `archive_url`, `rolling_url` and `schedule_sha256`.
Each family (`empsit`, `cpi`, `ppi`, `realer`) contributes two unique consecutive reference months in publication order.
Reference periods must be completed before publication.
`scheduled_at` is explicitly UTC; `eastern_at` must represent the same instant with the correct New York offset, including daylight-saving transitions.
The archive path uses that local publication date; the rolling route and host must match the protocol exactly.
The source hash must match the publication month's listed schedule source.

## Precision of release clocks

The planner, schedule checker, journal and availability evaluator use the same clock parser.
Supply an ISO calendar date, a `T` or space, hours and minutes, optional seconds and an explicit `Z` or numeric offset such as `-05:00` or `-0500`.
Offsets use whole minutes.
Fractions of a second must be exactly representable in microseconds.
For example, `08:30:00.123456000-05:00` is exact, while `08:30:00.123456001-05:00` would lose one nanosecond and fails validation.
An observation just beyond a freeze, start allowance or completion deadline must never move back onto that boundary through truncation.
An invalid clock after a journal claim leaves it interrupted and ineligible for retry.
The original input stays unchanged, and this check cannot establish clock synchronization.

## Order and output

The freeze precedes both the prospective start and the first pre-release slot.
The start cannot come after any planned pre-release slot.
The observation cutoff cannot precede the freeze or lie in the future.
These checks reject an internally inconsistent roster; they do not prove when it was actually frozen.

Successful output lists all 128 attempt IDs, exact URLs and intended times, with eight slots per route per unit.
It also includes release-time cluster sizes, schedule-recheck counts, canonical roster digest and the input-file digest.
CPI and real earnings sharing a release time remain separate units in the denominator but appear in the same cluster.
Exit 2 returns a fixed error label without echoing invalid input or private exception text.
Duplicate JSON keys, oversized input, symlink input and an observed file change fail closed.

Manual review must still establish source authorship, saved schedule bytes, the next two official editions, accurate reference periods and the identities of the protocol/code hashes.
The planner validates declared metadata and does not authenticate those assertions or approve activation.
Sequential hash checks cannot detect every concurrent or reverted change.
The synthetic tests include a daylight-saving transition, exact slot counts, mismatched routes, late freezes and malformed schedules; they are not observed release-availability results.
