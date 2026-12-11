# Official-release capture protocol v1

Status: proposed, inactive, documentation only.
Protocol identifier: `release_capture_protocol_v1`.
Prospective start: **unassigned, pending controlled activation**.
No collection, schedule, implementation, model comparison or trading activation is authorized by this file.
This proposal does not extend the daily maintenance schedule beyond December 31 or reopen `paper_ai_v1`.

## Concrete gap and scope

[Receipt capture](RECEIPT_CAPTURE.md) records current-session SPY response timing, not official economic documents.
[Release evidence](RELEASE_EVIDENCE.md) verifies supplied manual records against saved sources and review times, but does not measure when a source first becomes retrievable or count failed scheduled retrievals.
[Packet context v3](PACKET_CONTEXT_V3.md) evaluates packet construction and leaves prospective acquisition separately controlled.
This protocol adds an acquisition denominator and fixed observation deadlines, without changing those formats, consumers or strategies.
The December 11 research review found an inaccessible dated real-earnings archive despite an available rolling summary; that is an access-path difference to measure, not permission to pretend the sources are identical.

Question: how often can the specified official release be retrieved, identified and retained by each fixed post-release deadline through each of two official access paths?
The outcome is information availability, not accuracy of a forecast, BUY count, returns or trading latency.

## Frozen source universe and roster

Include exactly four BLS release families: Employment Situation (`empsit`), Consumer Price Index (`cpi`), Producer Price Index (`ppi`) and Real Earnings (`realer`).
For each family, observe exactly its next two scheduled monthly editions after the separately assigned start, yielding eight family-edition units.
CPI and real earnings issued at the same time remain separate document units and are also reported as one correlated release-time cluster.
Do not treat eight documents as eight statistically independent market events.
No news vendor, search result, central-bank, issuer, trade-policy or geopolitical source enters this fixed pilot.

The official schedule source is `https://www.bls.gov/schedule/YYYY/MM_sched_list.htm` for the calendar month containing each edition.
Before activation, save and review the schedule pages needed for the eight units, with a maximum of two monthly pages.
If two monthly pages cannot supply the full roster, require a new protocol version before activation rather than extending the universe opportunistically.
Freeze a dated roster with family, reference month, Eastern scheduled time, UTC scheduled time, both exact URLs, schedule source hashes and the protocol/code hash before the first pre-release slot.

Each unit has exactly two independently measured routes:

- Dated archive: `https://www.bls.gov/news.release/archives/FAMILY_MMDDYYYY.htm`, using the frozen scheduled publication date.
- Rolling summary: `https://www.bls.gov/news.release/FAMILY.nr0.htm`.

Replace every placeholder with a roster value before activation.
Only HTTPS requests to `www.bls.gov` and those exact paths are in scope.
Do not follow redirects automatically, add search fallbacks or relabel a rolling page as a dated archive.
HTTP redirects are recorded as an outcome requiring review.

## Attempts, timing and cutoff rules

For each route, schedule one attempt at offsets -60, 0, +60, +300, +900, +3600, +86400 and +172800 seconds from the frozen release time.
These produce 128 planned release-route attempts across eight units.
Use a total ten-second request timeout, a five-megabyte decoded-body bound, and no automatic retry within a slot.
Any applicable access restriction or rate-limit response must be respected; skip the affected attempt and retain its denominator entry rather than bypassing it.
At the earliest rostered publication time and again at the last rostered edition's +48-hour slot, recheck each of the at most two monthly schedule pages once, adding at most four schedule requests after the initial roster capture.
No paid feed, API key, model request or brokerage endpoint is needed or selected.

Record attempt ID, roster ID, route, intended slot, request start, response completion after decoding, monotonic duration, HTTP status or fixed error category, received URL, body size and body SHA-256.
Also record UTC wall-clock measurements and their difference from monotonic duration; disagreement greater than one second makes timing unverified.
A request that begins more than ten seconds after its slot is a missed slot and must not be silently replaced with a later request.
Preserve the cause when known, including offline process, network failure, server response, oversized body or parsing failure.
No output contains credentials, raw response bodies or exception text.

Raw receipt time is conservative local availability of the decoded document, not publisher availability or numeric-review completion.
Before a document qualifies, verify its family, reference month and dated release header against the frozen roster.
A successful HTTP response containing the previous month's release, an error page or an unrelated document is unavailable for the expected edition.
A matching document observed before its scheduled publication is retained as an anomaly and excluded from the availability numerator pending review; do not treat it as an early trading opportunity.

A deadline is met only when a valid matching response completed no later than the deadline.
The +60-second slot may therefore supply the +300-second endpoint but not the +60-second endpoint if its response arrives later.
Never backdate a response to its request start or scheduled slot.
Numeric extraction, if reviewed later, has its own review and first-observed times and does not inherit the document receipt time.
The existing release selector does not accept real-earnings metrics; this protocol does not expand its allowlist or feed any candidate packet.

## Missing, revised and rescheduled evidence

Store complete content-addressed bodies privately with restricted file permissions and no overwrite; keep every attempt record even when no body was received.
Different body hashes for the same edition are candidate document changes, not automatically economic revisions.
Review relevant release text separately to distinguish a value/correction change from navigation or formatting changes, retaining both body hashes and review times.
Do not substitute a later revision into an earlier deadline's result.
A later rolling page showing the next edition is not a revision of the target edition.

If BLS changes or cancels a scheduled release after the roster freeze, preserve its original slots, report the schedule change and classify that unit as schedule-changed.
Show availability both against the original roster and a separate schedule-change annotation; do not replace the unit with a convenient later release.
No extra requests or extended window are permitted by the annotation.
A failed archived route and a successful rolling route remain separate outcomes.
Missing observations, clock failures and unreviewed document identities stay unavailable, not assumed successful or zero-latency.

## Evaluation and activation gate

After the last rostered edition's +48-hour slot, report all eight units and all 128 planned release-route attempts.
For each route, report attempted, missed, HTTP-error, identity-rejected, timing-unverified and valid-matching counts.
Report cumulative availability by +60 seconds, +5 minutes, +15 minutes, +1 hour, +24 hours and +48 hours using the fixed eight-unit denominator, with unavailable units retained.
Report the two-document cluster breakdown and archive-versus-rolling disagreement explicitly.
First-matching receipt delay is a polling-dependent upper bound on local discovery latency, not the publisher's actual release delay.
Do not assign a finite latency to a never-observed unit or report a median without its eligible count and missing denominator.
Report body-change counts separately from manually confirmed value revisions, along with exact source/protocol/code hashes and observed schedule changes.

There is no return metric, strategy-selection rule or automatic promotion threshold.
Before separately approved activation, implement and test the adapter on synthetic old-edition pages, redirects, timeouts, late receipts, clock discontinuities, changed bodies and rescheduled releases.
Verify durable failure recording and that receipt, review and decision cutoffs cannot be conflated.
Assign the prospective start and freeze the complete roster only after those checks and a controlled activation decision.
If the acquisition contract changes, create a new protocol version; do not retune this denominator after seeing its results.
