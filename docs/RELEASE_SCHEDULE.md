# Offline monthly schedule evidence

The [release planner](RELEASE_PLAN.md) checks declared roster metadata but cannot establish that those declarations match a publisher's schedule.
This separate checker compares optional private saved BLS list-page bytes with the roster before any controlled activation of the [inactive capture protocol](RELEASE_CAPTURE_PROTOCOL_V1.md).
It does not fetch pages, assign a start, create a roster, collect telemetry or change the planner or trading service.

## Interface

```sh
.venv/bin/python -m cash_cow.packet_research.release_schedule \
  --roster /private/path/roster.json \
  --as-of 'UTC_REVIEW_CUTOFF' \
  --schedule 'YYYY-MM=/private/path/first-schedule.html' \
  --schedule 'YYYY-MM=/private/path/second-schedule.html'
```

All paths, months and the cutoff above are placeholders, not an assigned pilot.
Use one `--schedule` argument per distinct roster source month, with one or two pages under the existing protocol.
The roster format is unchanged from `release_roster_v1`.
The Python API is `validate_schedule_evidence(roster, pages, as_of)`, where `pages` maps `YYYY-MM` to captured bytes.
An omitted or empty page mapping returns no approval and raises the fixed `missing_schedule_evidence` error.

The CLI emits `schedule_evidence_checks_passed` only after validating the original roster and all source bytes.
Its JSON contains counts, covered months, source hashes and roster digests, without raw HTML or private paths.
Invalid or ambiguous evidence exits 2 with `review_required` and `invalid_release_schedule_evidence`.
Missing evidence exits 2 with `review_required` and `missing_schedule_evidence`.
Exceptions and source content are not echoed.
The command writes no files.

## Evidence and coverage checks

Every supplied page must match the SHA-256 and exact publication-month source declared in the roster.
The month sources must cover every New York calendar month from the prospective start through the last rostered publication, without gaps or extra supplied pages.
The existing planner also requires each source month to be used by a rostered unit.
Consequently, a roster that starts in an earlier unused month cannot pass by omitting that month or appending an unused source.
A separately reviewed start or revised protocol is required rather than assuming no earlier edition existed.

Each supported row is identified by its full release-family title, reference month, weekday, publication date and clock time.
Times use the page's explicit Eastern Time declaration and `America/New_York`, never the machine timezone.
The existing roster validation independently checks the matching UTC instant and correct Eastern offset.
Ambiguous and nonexistent daylight-saving clock times are rejected.

For each of `empsit`, `cpi`, `ppi` and `realer`, the roster must equal the first two rows scheduled at or after the prospective start across the covered pages.
An eligible earlier row cannot be discarded to obtain a more convenient pair.
A row within the first pre-release minute still counts as eligible, so an infeasible start cannot hide the missed initial slot.
Rows before the start are retained while parsing but do not enter that selection.
Duplicate family/reference-month rows, even if identical, require review instead of silent deduplication or revision selection.

## Supported markup and remaining limits

The parser supports a static UTF-8 BLS-style list page with one matching month `h1`, one table headed `Date`, `Time`, `Release`, and three unmerged cells per data row.
Full English weekday/month names, AM/PM clocks, nested links or spans, entities, whitespace, unrelated release rows and holidays with blank times are covered by synthetic fixtures.
The page must explicitly state that all calendar times are Eastern Time.
Conflicting timezone declarations, duplicate schedule tables, malformed supported release titles, merged cells, malformed dates and truncated tables fail closed.
Script, style, head, template and noscript contents are ignored rather than treated as schedule evidence.
Subtrees marked with the HTML `hidden` attribute are also excluded, including `hidden="false"` and `hidden="until-found"`, so hidden rows, headings, clocks and timezone declarations cannot validate a roster.
The HTML attribute is enumerated, with `until-found` as a distinct state and invalid values such as `false` defaulting to the hidden state.
This static checker conservatively excludes all present `hidden` attributes, without inferring whether a browser later reveals the element.
Void elements such as `input` do not hide following siblings.
Explicit hidden alternatives are ignored while the required visible evidence must still pass every check.
The parser does not run JavaScript, compute CSS visibility, repair unsupported HTML, infer rows from search snippets or interpret a calendar-grid layout.
Stylesheets, script-driven visibility and changes after a find operation require separate rendered-page review.

Each local input is limited to five megabytes and must be a regular file rather than a direct symlink, device or pipe.
Duplicate JSON keys, observed file changes and malformed UTF-8 fail closed.
Sequential rereads cannot detect every concurrent change or a reverted change.
Parent-directory symlinks and filesystem metadata do not establish provenance or actual historical receipt times.

Saved-byte consistency cannot authenticate the website, prove that a snapshot was complete when captured or establish truthful receipt, review and freeze timestamps.
Protocol/code hash identities and source authenticity still need independent review.
A direct manual request for the current official BLS list-page HTML on December 14, 2026 returned HTTP 403, with no retry or access workaround.
Compatibility is demonstrated with realistic synthetic list pages rather than newly captured official HTML.
Rendered research-tool text does not substitute for the saved raw bytes required by this checker.
A real saved-page review is still required before controlled activation, without replacing this strict parser with a silent fallback.
No raw publisher page, real roster, prospective start or release-availability result is committed by this change.
