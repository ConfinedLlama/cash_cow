# Offline release availability accounting

The [roster planner](RELEASE_PLAN.md) checks the fixed denominator before a separately controlled pilot.
This evaluator accounts for saved receipts after that roster's last +48-hour slot, retaining missing observations and changed schedules.
It does not collect documents, schedule requests, parse economic values, invoke a model or modify a trading strategy.
The [pilot protocol](RELEASE_CAPTURE_PROTOCOL_V1.md) remains inactive with no assigned prospective start.

```sh
.venv/bin/python -m cash_cow.packet_research.release_availability \
  --roster .local/research/release-roster.json \
  --receipts .local/research/release-receipts.json \
  --as-of 2026-12-12T08:00:00Z
```

These are example paths and times, not observed pilot evidence.
The cutoff must be at least twenty seconds after the last slot, allowing ten seconds to start and ten seconds to finish, and cannot lie in the future.
It is a final-window report, not a partial-session monitor.

## Receipt contract

The receipt file has exactly `schema: release_receipts_v1`, `roster_sha256`, `records` and `schedule_changes`.
The roster digest is the planner's canonical JSON digest, not its separate file-byte digest.
There can be at most one record for each of the 128 planned attempt IDs; missing records stay missing.
Retries or alternate attempt IDs cannot increase the denominator or replace a failed slot.

Each record contains exactly these fields:

| Field | Meaning |
| --- | --- |
| `attempt_id` | Exact ID emitted by the planner |
| `started_at`, `completed_at` | Timezone-aware wall-clock observations; completion follows decoding |
| `monotonic_seconds` | Finite nonnegative elapsed duration, independently measured |
| `outcome` | `response`, `network_error`, `timeout`, `access_restricted` or `oversized_body` |
| `http_status`, `received_url` | Response status and actual route, or null for nonresponse outcomes |
| `body_size`, `body_sha256` | Decoded byte count and digest, or zero/null when no body exists; oversized failures may record a positive count without retaining the body |
| `identity_review` | Null, or the reviewed `family`, `reference_month`, `scheduled_at` and `reviewed_at` |

Bodies are read from `bodies/SHA256.bin` relative to the receipt file, with a five-megabyte bound.
The hash and byte count must match; symlink bodies or a symlink bodies directory fail verification.
The evaluator rechecks bodies and input-file hashes before returning, without repairing or overwriting evidence.
The [release clock checks](RELEASE_PLAN.md#precision-of-release-clocks) reject timestamps that would lose precision in a comparison, including a response a fraction of a microsecond beyond an availability deadline.
Conflicting identity assertions for identical bytes are rejected; the same edition's bytes can appear through both routes.

Identity review must occur at or after document completion and no later than the evaluation cutoff.
It is a supplied local review assertion, not automatic parsing or authentication of BLS authorship.
The reviewed family, reference month and publication time must match the expected unit before it counts.
An old edition, unreviewed page, missing body or matching document observed before scheduled publication remains unavailable.
The original matching pre-release observation stays recorded as an anomaly.

Starts before their slot or more than ten seconds late miss that slot.
Negative wall duration, a wall/monotonic difference greater than one second, or a duration above ten seconds makes timing unverified.
HTTP redirects, non-200 responses and unexpected routes remain separate outcomes and are never followed or substituted by this tool.
When multiple failures overlap, the outcome breakdown uses the first failed check: slot, timing, acquisition outcome, route, HTTP status, identity and premature publication.
Raw receipt records remain the source for a fuller overlapping-failure analysis.

Each optional schedule-change annotation contains `unit_id`, `observed_at` and `kind` (`rescheduled` or `cancelled`).
Its observation must follow the freeze and precede the evaluation cutoff.
Each unit may have one such annotation; a more detailed change history needs a new schema rather than silent overwrites.
Annotations preserve the original slots and denominator and do not authorize replacement requests.

## What the result means

Each route has 64 planned attempts and an eight-unit availability denominator at +60, +300, +900, +3600, +86400 and +172800 seconds.
Output schema `release_availability_v1.1` calls the previous record count `recorded_slots`.
The corrected `attempted` counts records that indicate a transport attempt, including timeouts and HTTP 429 responses.
An `access_restricted` skip is recorded without calling the transport, even when bad timing wins the outcome classification.
For each route, `attempted + restricted_skips + unrecorded_slots = 64`.
An unrecorded slot may include an interrupted request, so the report cannot prove how many requests reached the server.
The original receipt schema and availability denominators remain unchanged.
A response finishing at +61 seconds misses the +60-second endpoint and can qualify at +300 seconds.
Completion is never replaced with the request start or planned slot time.
The report includes every unit, correlated release-time clusters, route disagreements and schedule-change annotations.
Never-observed units have null discovery delay, not zero delay.

This is retrospective document availability after identity review, not proof that a numeric value was extracted or an investment decision was possible by that deadline.
First matching receipt delay is a polling-dependent local upper bound; it is not the publisher's actual delay.
`distinct_matching_bodies` counts unique matching byte sequences, while `candidate_body_changes` counts adjacent chronological hash transitions, including a return to an earlier body.
Neither establishes an economic revision; `confirmed_value_revisions` stays null pending a separate value review.

`availability_accounted` means the supplied records were accounted for consistently, even if every attempt is missing.
It does not mean collection succeeded, the service was online or a trading strategy works.
Invalid evidence returns exit 2 with a fixed label and no raw text or exception content.
Sequential rechecks are not an atomic snapshot and cannot establish truthful timestamps or detect all reverted changes.
The synthetic CLI tests cover late completions, clock discontinuities, redirects, wrong editions, missing attempts, changed schedules, conflicting identities and source races.
No real roster, receipts, source bodies, trading results or collector activation are included in Git.
