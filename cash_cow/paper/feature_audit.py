"""Compare saved v1 packet features with the first bar snapshot and the journal.

Local diagnostics only. No retrieval, repair, proposal generation or orders.
"""

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from cash_cow.evidence_json import decode_object
from cash_cow.packet_research.clocks import timestamp

from . import attendance, decision_audit, scorecard
from .decision_coverage import sources, verified_bytes
from .quote_costs import quote_costs
from .strategy import signal


ROOT = Path(__file__).resolve().parents[2]
NY = ZoneInfo("America/New_York")


def inventory(root, calendar, directory):
    paths = sources(root, calendar)
    for name in ("bars", "ai_decisions"):
        folder = directory / name
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError("invalid_archive")
        # iterdir propagates directory access failures instead of hiding missing evidence.
        members = {p for p in folder.iterdir() if p.suffix == ".json"}
        if name == "ai_decisions":
            if members != {p for p in paths if p.parent == folder}:
                raise ValueError("changed_decisions")
        else:
            for path in members:
                if path.is_symlink() or not path.is_file():
                    raise ValueError("invalid_snapshot")
                paths[path] = hashlib.sha256(path.read_bytes()).hexdigest()
    return paths


def reconstruct(path, raw, sessions, config):
    item = decode_object(raw)
    observed = timestamp(item["observed_at"]).astimezone(timezone.utc)
    opened, closed = sessions[observed.astimezone(NY).date().isoformat()]
    if (path.stem != observed.strftime("%Y%m%dT%H%M%SZ") or not opened <= observed < closed
            or item["feed"] != config["feed"] or not isinstance(item["bars"], list)):
        raise ValueError("invalid_snapshot_identity")
    for row in item["bars"]:
        timestamp(row["t"])  # Reject submicrosecond labels before the runtime parser can truncate.
        if any(type(row[key]) not in (int, float) for key in ("o", "h", "l", "c", "v")):
            raise ValueError("invalid_bar_fields")
    features = signal(item["bars"], opened, observed, config["max_bar_age_seconds"])
    if not features["ready"]:
        raise ValueError("unexpected_warmup_snapshot")
    return observed, features


def same(left, right):
    # A JSON number must never stand in for a true/false feature.
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True, allow_nan=False)


def breakout_gates(records):
    """Diagnose the two baseline thresholds on completed flat packets only."""
    cells = Counter(both=0, range_only=0, vwap_only=0, neither=0)
    distances = {"opening_high": [], "vwap": []}
    for record in records:
        context = record["context"]
        if record["status"] != "completed" or context["position_qty"] != 0:
            continue
        features = context["features"]
        close = features["close"]
        high, vwap = features["range_high"], features["vwap_proxy"]
        if not all(type(x) in (float, int) and 0 < x < math.inf for x in (close, high, vwap)):
            raise ValueError("invalid_breakout_input")
        above_high, above_vwap = close > high, close > vwap
        if features["enter"] is not (above_high and above_vwap):
            raise ValueError("contradictory_breakout")
        if above_high:
            cells["both" if above_vwap else "range_only"] += 1
        else:
            cells["vwap_only" if above_vwap else "neither"] += 1
        for name, level in (("opening_high", high), ("vwap", vwap)):
            bps = (close - level) / level * 10000
            if not math.isfinite(bps) or (bps == 0 and close != level):
                raise ValueError("unrepresentable_distance")
            distances[name].append(bps)

    result = {"packets": sum(cells.values()), "strictly_above": dict(cells)}
    for name, values in distances.items():
        center = median(values) if values else None
        if center is not None and not math.isfinite(center):
            raise ValueError("unrepresentable_median")
        result[name] = {
            "at_threshold": values.count(0),
            "median_signed_bps": center,
            "smallest_positive_shortfall_bps": min((-d for d in values if d < 0), default=None),
        }
    return result


def compare_entries(records, config):
    """Compare recorded inputs, once per saved decision, before any execution checks."""
    confidence = config["ai"]["minimum_entry_confidence"]
    ceiling = config["max_spread_bps"]
    if confidence != 0.6 or ceiling != 10:
        raise ValueError("unexpected_v1_thresholds")

    by_day = defaultdict(Counter)
    for record in records:
        context = record["context"]
        day = by_day[context["session_date"]]
        if record["status"] != "completed":
            day["unfinished"] += 1
            continue
        if context["position_qty"] != 0:
            day["already_in_position"] += 1
            continue
        day["completed_flat"] += 1
        proposal = record["proposal"]
        breakout = context["features"]["enter"]
        buy = proposal["action"] == "BUY" and proposal["confidence"] >= confidence
        if breakout:
            day["both" if buy else "breakout_only"] += 1
        else:
            day["buy_only" if buy else "neither"] += 1
        quote = context["quote"]
        bid, ask = float(quote["bp"]), float(quote["ap"])
        if not math.isfinite(bid + ask):
            raise ValueError("invalid_midpoint")
        if (ask - bid) / ((ask + bid) / 2) * 10000 <= ceiling:
            day["within_spread"] += 1
            day["breakouts_within_spread"] += int(breakout)

    keys = ("unfinished", "already_in_position", "completed_flat", "both", "breakout_only",
            "buy_only", "neither", "within_spread", "breakouts_within_spread")
    totals = {key: sum(row[key] for row in by_day.values()) for key in keys}
    dates = sum(row["both"] + row["breakout_only"] > 0 for row in by_day.values())
    return {
        "totals": totals,
        "baseline_gates": breakout_gates(records),
        "by_session": {day: {k: row[k] for k in keys} for day, row in sorted(by_day.items())},
        "dates_with_breakouts": dates,
        "additional_same_day_breakouts": totals["both"] + totals["breakout_only"] - dates,
        "minimum_entry_confidence": confidence,
        "max_spread_bps": ceiling,
        "limits": "Completed flat packets only for the comparison. BUY replaces the breakout flag in v1. "
                  "Packet spreads can differ at consumption. No execution, counterfactual trades or returns.",
    }


def audit(root, calendar, now, *, compare=False, costs=False):
    directory = root / "data/telemetry/paper_ai_v1"
    before = inventory(root, calendar, directory)
    cfg = decode_object(verified_bytes(root / "configs/paper_ai_v1.json", before))
    if (cfg["version"] != "paper_ai_v1" or cfg["mode"] != "paper" or cfg["feed"] != "iex"
            or type(cfg["max_bar_age_seconds"]) is not int or cfg["max_bar_age_seconds"] <= 0):
        raise ValueError("invalid_trial")
    schedule = attendance.calendar_sessions(
        decode_object(verified_bytes(calendar, before)), str(scorecard.START), 20, now
    )
    if schedule[-1][0] != str(scorecard.END) or now < schedule[-1][2]:
        raise ValueError("invalid_window")
    sessions = {day: (opened, closed) for day, opened, closed in schedule}
    decisions = decision_audit.audit(directory, cfg, now)
    if decisions["errors"] or not set(decisions["by_session"]) <= sessions.keys():
        raise ValueError("invalid_decisions")
    scorecard.verify_decision_manifest(
        directory, decisions, {p.name: digest for p, digest in before.items() if p.parent == directory}
    )

    snapshots = {}
    for path in before:
        if path.parent == directory / "bars":
            at, features = reconstruct(path, verified_bytes(path, before), sessions, cfg)
            key = timestamp(features["bar"])
            if key in snapshots:
                raise ValueError("ambiguous_snapshot")
            snapshots[key] = (at, features)

    journal = []
    previous = None
    for line in verified_bytes(directory / "events.jsonl", before).splitlines():
        event = decode_object(line)
        at = timestamp(event["at"])
        if at > now or (previous is not None and at < previous):
            raise ValueError("invalid_journal_clock")
        previous = at
        if event["kind"] == "observation":
            qty = event["qty"]
            if type(qty) not in (float, int) or qty < 0:
                raise ValueError("invalid_quantity")
            journal.append((at, event))

    issues = Counter()
    linked = set()
    records = []
    packets = snapshot_matches = journal_matches = both = 0
    for path in before:
        if path.parent != directory / "ai_decisions":
            continue
        record = decode_object(verified_bytes(path, before))
        if compare or costs:
            records.append(record)
        context = record["context"]
        packets += 1
        at = timestamp(context["as_of"])
        expected = context["features"]
        key = timestamp(expected["bar"])
        replay_ok = observation_ok = False
        if key not in snapshots or snapshots[key][0] > at:
            issues["no_prior_snapshot"] += 1
        else:
            linked.add(key)
            replay_ok = same(snapshots[key][1], expected)
            if not replay_ok:
                issues["snapshot_feature_difference"] += 1
        # The runner journals the observation before requesting a proposal.
        # Never skip a newer, contradictory observation to find a match.
        end = bisect_right(journal, at, key=lambda row: row[0])
        latest = journal[end - 1][1] if end else None
        if latest is None or latest["qty"] != context["position_qty"]:
            issues["no_prior_observation"] += 1
        elif key in snapshots and journal[end - 1][0] < snapshots[key][0] <= at:
            # The runner saves the first snapshot before logging the observation.
            issues["observation_precedes_snapshot"] += 1
        elif not same(latest["signal"], expected):
            issues["journal_feature_difference"] += 1
        else:
            # The advisor receives stress_nav, which includes modeled costs.
            nav, stress = context.get("sleeve_nav"), latest.get("stress_nav")
            observation_ok = (all(type(v) in (int, float) and math.isfinite(v) for v in (nav, stress))
                              and nav == stress)
            if not observation_ok:
                issues["journal_nav_difference"] += 1
        snapshot_matches += replay_ok
        journal_matches += observation_ok
        both += replay_ok and observation_ok

    comparison = compare_entries(records, cfg) if compare and not issues else None
    pricing = quote_costs(records, cfg) if costs and not issues else None
    if not packets or packets != decisions["unique_records"] or before != inventory(root, calendar, directory):
        raise ValueError("missing_or_changed_evidence")
    manifest = {p.name: digest for p, digest in before.items() if p.parent == directory / "bars"}
    return {
        "status": "review_required" if issues else "consistent_features",
        "issues": dict(issues),
        **({"entry_comparison": comparison} if comparison else {}),
        **({"quote_costs": pricing} if pricing else {}),
        "as_of": now.isoformat(),
        "packets": packets,
        "matched_both": both,
        "journal_matches": journal_matches,
        "snapshot_matches": snapshot_matches,
        "snapshots": len(snapshots),
        "unlinked_snapshots": len(snapshots.keys() - linked),
        "snapshot_manifest_sha256": hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest(),
        "decision_manifest_sha256": decisions["manifest_sha256"],
        "calendar_sha256": before[calendar],
        "config_sha256": before[root / "configs/paper_ai_v1.json"],
        "limits": "First saved bars and latest observation through packet time, including quantity and stressed NAV. "
                  "Sequential checks do not prove receipt time, continuous coverage or independent feed accuracy.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calendar", type=Path, required=True)
    parser.add_argument("--compare-entries", action="store_true",
                        help="Compare the v1 opening range signal and AI proposals on verified flat packets")
    parser.add_argument("--quote-costs", action="store_true",
                        help="Measure whole-share sizing and same-quote costs on verified flat packets")
    args = parser.parse_args()
    try:
        result = audit(ROOT, args.calendar, datetime.now(timezone.utc),
                       compare=args.compare_entries, costs=args.quote_costs)
    except (OSError, ValueError, TypeError, LookupError, AttributeError, ArithmeticError, RecursionError):
        result = {"status": "review_required", "issues": {"invalid_or_changed_feature_evidence": 1}}
    print(json.dumps(result, indent=2, allow_nan=False))
    return 2 if result["issues"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
