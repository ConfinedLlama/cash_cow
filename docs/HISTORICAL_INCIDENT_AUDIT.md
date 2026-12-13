# Historical dissemination-incident context

Run `.venv/bin/python -m cash_cow.intraday.incident_audit PATH/reference.json` to join the unchanged historical cache's missing minutes to manually reviewed primary-source incident metadata.
The command reads only local files and writes sanitized JSON to stdout.
It retains every original input issue and exits 2 while the input audit remains blocked.
It does not modify the halt reference, raw prices, frozen validator or trading strategy.

A schema-version-1 reference contains an `incidents` list.
Each item declares a unique `id`, `kind`, timezone-aware `start`, nullable `end_exclusive`, and `bounds_precision`.
Kinds distinguish `reported_unavailability` from `intermittent_disruption`.
`affected_data` must explicitly include trades, optionally alongside quotes, so a quote-only notice cannot classify missing trade bars.
`symbol_scope` records `SPY`, `all_cta_symbols` or `network_context_only`.
Network context alone cannot establish reported symbol unavailability.
These fields remain manually reviewed assertions rather than automatic verification of a source's applicability.
Precision is `reported_exact` or `reported_approximate` and remains visible in output.
Its `source` records an HTTPS URL, `published_at`, `first_observed_at` and the retrieved response SHA-256.
The command validates local metadata consistency and timing without authenticating the source or fetching its URL.
The publication must follow the incident start and precede first observation, which cannot be in the future.

Known bounds receive half-open overlap comparisons against each missing minute.
A partial boundary minute never becomes a fully contained minute.
Intermittent spans remain contextual even when a whole missing minute lies within them.
An unknown end stays null and gives only context for missing minutes after the start on the same New York date.
It never supplies full containment, an inferred restoration time or coverage on subsequent days.
Reported approximate bounds are not promoted to exact outage measurements by the arithmetic.

Aggregate categories count each missing minute once, prioritizing bounded full unavailability, bounded partial unavailability, intermittent context, unknown-end context and no recorded context.
Per-incident rows can overlap and must not be summed as distinct missing minutes.
The diagnostic includes source and manifest hashes and rechecks bindings after analysis.
Sequential checks are not an atomic snapshot and cannot detect every reverted change.
Invalid evidence produces a fixed issue label without parser text or local paths.

Neither overlap nor an empty historical trade response proves a trading halt, absence of executions or the cause of a provider gap.
No minute is exempted, reconstructed or removed.
All incident metadata is retrospective research and must not enter old strategy decisions as if it had been observed then.
