# Rehearsing one economic release attempt

The [inactive protocol](RELEASE_CAPTURE_PROTOCOL_V1.md) gives each release and route exactly eight opportunities.
A process interrupted between the request and its response cannot know whether a request went out.
Repeating it would give that slot a second opportunity and distort the availability measurement.

Run `.venv/bin/python -m pytest -q tests/test_release_journal.py` for a synthetic rehearsal.
There is no network client, default transport, command-line scheduler or automatic collection.
The tests use temporary directories and synthetic data exclusively.

## Writing a single slot

`release_journal.capture` takes a trusted, private local root, a [validated roster](RELEASE_PLAN.md), an attempt ID, two clocks and a test transport.
The wall clock returns an offset-aware ISO timestamp and the monotonic clock returns seconds.
The journal rederives the intended slot and exact URL from the roster.
Each roster digest has a separate directory under the supplied root.
The root must already exist and permit access only by its owner.
Use an ignored location outside any telemetry tree.

An early invocation fails before reserving anything.
A writer publishes a private claim for the exact planned attempt before calling the transport.
It checks the clock again after writing the claim, so storage delays can also cause a missed slot.
If the start is outside the allowed ten seconds, the writer records the observed miss without calling the transport.
A caller that already knows access is restricted must supply `restricted=True`.
This records the restriction without sending a request.
The availability evaluator counts these slots as recorded restrictions and excludes them from attempted requests.
An HTTP 429 returned by a transport still counts as an attempted request.

The injected transport must enforce a ten-second total timeout, a 5,000,000-byte decoded limit and no redirect following or retries.
It returns a status, original request URL and decoded bytes.
The journal checks these assertions where possible but cannot enforce how the transport obtains its bytes or how long it blocks.
A 3xx or 429 response remains a separate HTTP observation without any follow-up request.
A changed URL fails the contract and leaves an interrupted claim.
Access policies across slots and routes remain outside this component.

Files are flushed and synced before the journal links each file into place without replacement and syncs its directory.
This requires a local filesystem with hard links and directory sync support.
Identical complete bodies may share a digest only if the existing private file matches byte for byte.
A corrupt body is never repaired by a later attempt.
An existing claim prevents a repeated call even after a crash, storage error or timeout.
An interrupted write can leave an orphaned file, so preserve the journal for review.
These checks assume trusted directory ownership and cannot prevent malicious changes or guarantee persistence across every hardware failure.

## Reading the evidence

Once writers have stopped, `snapshot(root, roster, as_of)` returns a private `release_receipts_v1` manifest and separate lists of interrupted and missed IDs.
A snapshot uses sequential reads and makes no claim of atomicity.
Pass the roster digest directory under the private root to the [availability evaluator](RELEASE_AVAILABILITY.md) for its independent body verification and full 128-slot accounting.
Unclaimed slots, interrupted writes and late skips stay missing.
A missing claim cannot establish whether a process slept or a scheduler failed.

The manifest starts with no schedule-change annotations and every identity review unset.
Keep original records intact and put any later human reviews and schedule changes in a separately versioned copy.
A saved body alone earns no availability credit.
Numeric verification and trading decisions have their own clocks.
The [schedule evidence check](RELEASE_SCHEDULE.md), controlled activation, real transport tests and independent assessment of access restrictions remain outstanding for any prospective collection.
No protocol start date or trading change is introduced here.
