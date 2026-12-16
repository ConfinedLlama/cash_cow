# Manual economic-release evidence

The offline release selector checks metric, unit, vintage and first-observed
timing. A plausible URL and hash alone cannot establish which saved document
was reviewed. The additional read-only provenance audit joins each record to
actual saved bytes and a review of that exact record hash.

```sh
.venv/bin/python -m cash_cow.packet_research.release_evidence \
  --records .local/research/releases.json \
  --manifest .local/research/evidence.json \
  --as-of 2026-11-11T09:00:00Z
```

Those paths are examples. Store real source captures and records locally, not
in Git. The manifest has exactly `schema: release_evidence_v1`, `sources` and
`reviews`. Each source contains `sha256`, `url`, a plain local basename `file`,
`method` and `received_at`. Method is `http_response_body` or `web_tool_rendering`;
do not call a browser/tool rendering original HTTP bytes. Each review contains
the exact `record_sha256` (the selector's canonical JSON digest) and `reviewed_at`.

Publication, revision vintage, source receipt, review and the structured record's first observation must occur in that order.
Equal instants are allowed, including across time zones.
If a page was saved before a correction, reviewing that page later cannot substantiate the corrected figure.
Preserve the original page and supply the later capture with its own receipt and review.
Conflicting, unreviewed, unreferenced or changed sources and records fail.
Sources cannot be symlinks or directory traversals, and each is bounded to five megabytes.
The audit rechecks source hashes after reviewing all records and writes nothing.

The command prints aggregate provenance and availability counts, not article
text. Exit 2 means invalid evidence. Exit 0 may contain zero eligible values:
later observations or releases older than the fixed seven-day limit remain
excluded. All exclusions and source captures must be retained.

Passing means consistency of supplied local evidence. It does not authenticate
an official author, verify a numeric extraction against prose, certify review
identity or guarantee truthful timestamps. Manually inspect the official dated
document, metric, period, units and adjustment basis. A monthly percentage
change is not an annual rate or a surprise relative to an unobserved consensus.

This audit does not alter `packet_context_v2`, invoke a model, write an active
news packet or enable trading. A new receipt-aware strategy comparison still
requires a separate frozen protocol and prospective evaluation.

## December 16 offline packet correction

The v2 and v3 release arms now use `release_projection_v1`.
Only the selected observations, availability and fixed limitations enter the decision packet.
The separate `release_audit` records the projection version and counts of stale and later observations.
Only `result["packet"]` is the prospective model input.
Archive digests and audit counts describe the full supplied evidence and must remain outside that input.

Previously a future observation changed the earlier packet hash even though its value was excluded.
Ten later observations could push a 20,000-byte packet over budget by adding a digit to the count.
The replay commands preserve the aggregate counts and verify the supplied records even when those records arrive after the cutoff.
A malformed archive can still invalidate a replay.
Previously generated release-arm hashes and sizes use the old representation and must remain separate.
No past result, candidate configuration, model or service was changed.
