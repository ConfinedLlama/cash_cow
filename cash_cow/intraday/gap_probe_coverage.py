"""Measure which missing SPY minutes are covered by retained trade queries."""

import argparse
from collections import Counter
import json
from pathlib import Path

import pandas as pd

from cash_cow.data import ROOT, sha256
from .halt_audit import _intervals
from .input_audit import audit_cache
from .trade_audit import _interval, audit_snapshot

MINUTE = pd.Timedelta(minutes=1)
CATEGORIES = (
    "no_query", "incomplete_pagination", "records_in_overlapping_query",
    "partial_empty_coverage", "full_empty_coverage",
)


def _classify(start, windows):
    """Do not locate trades within a query from aggregate record counts."""
    end = start + MINUTE
    hits = [(left, right, row) for left, right, row in windows if left < end and start < right]
    if not hits:
        return "no_query", 0
    if any(not row["pagination_complete"] for _, _, row in hits):
        return "incomplete_pagination", len(hits)
    if any(row["returned_records"] for _, _, row in hits):
        return "records_in_overlapping_query", len(hits)
    # Empty, fully paginated responses only. A one-nanosecond hole still matters.
    frontier = start
    for left, right, _ in hits:
        if left > frontier:
            break
        frontier = max(frontier, right)
    return ("full_empty_coverage" if frontier >= end else "partial_empty_coverage"), len(hits)


def coverage(gaps, probes):
    """Join half-open windows in UTC, retaining controls outside all missing minutes."""
    intervals = _intervals(gaps, minute_grid=True)
    windows = sorted(
        [(*_interval(row["start"], row["end_exclusive"]), row) for row in probes],
        key=lambda window: window[0],
    )
    counts = dict.fromkeys(CATEGORIES, 0)
    multiple = 0
    rows = []
    for source, (left, right) in zip(gaps, intervals):
        local = Counter()
        for start in pd.date_range(left, right, freq="min", inclusive="left"):
            label, hits = _classify(start, windows)
            counts[label] += 1
            local[label] += 1
            multiple += int(hits > 1)
        rows.append({**source, "categories": dict(local)})
    outside = sum(
        not any(left < end and start < right for start, end in intervals)
        for left, right, _ in windows
    )
    return {
        "minutes": sum(counts.values()), "categories": counts, "intervals": rows,
        "minutes_with_multiple_queries": multiple, "queries": len(windows),
        "queries_outside_gaps": outside,
        "partial_queries": sum(not row["pagination_complete"] for _, _, row in windows),
    }


def audit(manifests, root=ROOT):
    """Read validated cache and trade evidence, then recheck both after the join."""
    baseline = audit_cache(root)
    sources = set()
    snapshots = [(path, audit_snapshot(path, seen_sources=sources)) for path in manifests]
    hashes = sorted(item["manifest_sha256"] for _, item in snapshots)
    if not hashes or len(hashes) != len(set(hashes)):
        raise ValueError("Expected distinct manifests")
    probes = [probe for _, item in snapshots for probe in item["probes"]]
    result = coverage(baseline["missing_intervals"], probes)
    if result["minutes"] != baseline["missing_regular_minutes"]:
        raise ValueError("Missing-minute denominator changed")
    bindings = {**baseline["source_sha256"], **baseline["manifest_sha256"]}
    rechecked = set()
    if (any(audit_snapshot(path, seen_sources=rechecked) != item for path, item in snapshots)
            or any(sha256(root / path) != expected for path, expected in bindings.items())):
        raise ValueError("Changed gap or probe evidence")
    return {
        "audit_version": "gap_probe_coverage_v1",
        "status": "review_required" if baseline["issues"] or result["partial_queries"] else "checked",
        "unchanged_input_issues": baseline["issues"], "input_sha256": bindings,
        "probe_manifest_sha256": hashes, **result,
        "limits": "Query coverage only. Empty responses cannot prove no trading. "
                  "Overlapping requests may be from different retrieval dates. "
                  "No gap repair, execution, backtest approval or atomic snapshot.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifests", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        result = audit(args.manifests)
        rendered = json.dumps(result, indent=2, allow_nan=False)
    except (OSError, EOFError, ValueError, KeyError, TypeError, OverflowError, AttributeError, RecursionError):
        print(json.dumps({"status": "review_required", "issues": ["invalid_gap_or_probe_evidence"]}))
        return 2
    print(rendered)
    return 2 if result["status"] == "review_required" else 0


if __name__ == "__main__":
    raise SystemExit(main())
