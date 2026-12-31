"""Offline time partition of the closed pilot's logged decision evidence.

Intervals describe event spacing and recorded actions, never trading eligibility,
actual downtime, lost profitable trades or inferred HOLD decisions.
"""

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from statistics import median

from cash_cow.evidence_json import decode_object
from cash_cow.packet_research.clocks import provider_timestamp

from . import attendance, decision_audit, health, scorecard
from .client import timestamp

ROOT = Path(__file__).resolve().parents[2]
REGIONS = ("after_monitoring_gap_action", "pre_action_event_silence", "pre_action_short_event_intervals")
OUTSIDE = "outside_entry_check_window"
WARMUP_SECONDS, SILENCE_SECONDS = 35 * 60, 120


def sources(root, calendar):
    directory = root / "data/telemetry/paper_ai_v1"
    paths = [calendar, root / "configs/paper_ai_v1.json"]
    paths.extend(
        directory / name
        for name in ("state.json", "events.jsonl", "ai_subscription_usage.json", "news/status.json")
    )
    paths.extend(sorted((directory / "ai_decisions").glob("*.json")))
    hashes = {}
    for path in paths:
        if path.is_symlink():
            raise ValueError("symlink_evidence")
        hashes[path] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def verified_bytes(path, manifest):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest[path]:
        raise ValueError("changed_evidence")
    return raw


def partition(opened, closed, events, cutoff_minutes, flatten_minutes):
    """Disjoint spans clipped to flat-account clock gates, with no price input."""
    start = min(closed, opened + timedelta(seconds=WARMUP_SECONDS))
    end = max(start, closed - timedelta(minutes=max(cutoff_minutes, flatten_minutes)))
    times = sorted({at for at, _ in events if opened <= at <= closed})
    markers = [
        at
        for at, event in events
        if opened <= at < closed and health.diagnostic_labels(event)[0] == "monitoring_gap"
    ]
    marker = min(markers, default=None)
    quiet = [
        (a, b)
        for a, b in zip([opened] + times, times + [closed])
        if (b - a).total_seconds() > SILENCE_SECONDS
    ]
    edges = {start, end}
    if marker is not None and start < marker < end:
        edges.add(marker)
    for a, b in quiet:
        edges.update(point for point in (a, b) if start < point < end)
    ordered = sorted(edges)
    spans = []
    for a, b in zip(ordered, ordered[1:]):
        if marker is not None and a >= marker:
            label = REGIONS[0]
        elif any(left <= a and b <= right for left, right in quiet):
            label = REGIONS[1]
        else:
            label = REGIONS[2]
        if spans and spans[-1][2] == label:
            spans[-1] = (spans[-1][0], b, label)
        else:
            spans.append((a, b, label))
    return start, end, marker, spans


def region_at(at, start, end, spans):
    if not start <= at < end:
        return OUTSIDE
    # A boundary observation belongs to the following half-open span, even when
    # that span is a long interval. This is not a claim the observation was absent.
    return next(label for a, b, label in spans if a <= at < b)


def feature_slots(start, end, completions):
    """Count nominal flat-position bar closes, independent of eligibility and poll frequency."""
    step = timedelta(minutes=5)
    slots = {}
    at = start
    while at < end:
        slots[at] = False
        at += step
    nonflat = outside = received_here = polled_here = 0
    for at, quantity, received, first in completions:
        if quantity != 0:
            nonflat += 1
        elif at not in slots:
            outside += 1
        else:
            if slots[at] or received < at or (first is not None and first < received):
                raise ValueError("invalid_slot_evidence")
            slots[at] = True
            boundary = min(end, at + step)
            received_here += received < boundary
            polled_here += first is not None and first < boundary
    longest = run = 0
    filled = []
    for index, present in enumerate(slots.values()):
        if present:
            filled.append(index)
        run = 0 if present else run + 1
        longest = max(longest, run)
    return {
        "scheduled": len(slots),
        "completed_flat": len(filled),
        "empty_session_slots": 0 if filled else len(slots),
        "before_first": filled[0] if filled else 0,
        "after_last": len(slots) - filled[-1] - 1 if filled else 0,
        "between": filled[-1] - filled[0] + 1 - len(filled) if filled else 0,
        "received_in_slot": received_here,
        "first_poll_in_slot": polled_here,
        "nonflat": nonflat,
        "outside_window": outside,
        "longest_empty_run": longest,
    }


def _seconds_summary(samples):
    ordered = sorted(samples)
    n = len(ordered)
    return {
        "count": n,
        "min": ordered[0] if n else None,
        "median": median(ordered) if n else None,
        "p95": ordered[(95 * n - 1) // 100] if n else None,  # nearest rank
        "max": ordered[-1] if n else None,
    }


def first_use_timing(completions, first_events, ttl):
    """Measure observed packet age once per decision, including out-of-session polls."""
    if type(ttl) is not int or ttl <= 0 or not first_events.keys() <= completions.keys():
        raise ValueError("invalid_timing_inputs")
    lifetime = timedelta(seconds=ttl)
    responses, waits, ages, remaining = [], [], [], []
    for key, (observed, received) in completions.items():
        if not timedelta(0) <= received - observed <= lifetime:
            raise ValueError("invalid_receipt_age")
        responses.append((received - observed).total_seconds())
        if key not in first_events:
            continue
        first = timestamp(first_events[key]["at"])
        age = first - observed
        if first < received or age > lifetime:
            raise ValueError("invalid_first_poll_age")
        waits.append((first - received).total_seconds())
        ages.append(age.total_seconds())
        remaining.append((lifetime - age).total_seconds())
    return {
        "completed": len(responses),
        "used": len(ages),
        "completed_without_poll": len(responses) - len(ages),
        "packet_to_receipt_seconds": _seconds_summary(responses),
        "receipt_to_first_poll_seconds": _seconds_summary(waits),
        "packet_to_first_poll_seconds": _seconds_summary(ages),
        "ttl_remaining_at_first_poll_seconds": _seconds_summary(remaining),
    }


def feature_to_first_poll(closes, completions, first_events):
    """Measure each stage on the same matched sample, from bar close through first use."""
    if closes.keys() != completions.keys() or not first_events.keys() <= completions.keys():
        raise ValueError("unmatched_feature_timing")
    stages = {name: [] for name in ("close_to_packet", "packet_to_receipt", "receipt_to_poll")}
    totals = []
    for key, (packet, receipt) in completions.items():
        closed = closes[key]
        if not closed <= packet <= receipt:
            raise ValueError("invalid_feature_timing")
        if key not in first_events:
            continue
        first = timestamp(first_events[key]["at"])
        if first < receipt:
            raise ValueError("invalid_poll_timing")
        points = (closed, packet, receipt, first)
        for values, a, b in zip(stages.values(), points[:-1], points[1:], strict=True):
            values.append((b - a) // timedelta(microseconds=1))
        totals.append((first - closed) // timedelta(microseconds=1))

    # Sum integer durations before computing shares. A sum of marginal
    # medians would not measure the median delay of matched decisions.
    total_us = sum(totals)
    return {
        "completed": len(completions),
        "used": len(totals),
        "without_poll": len(completions) - len(totals),
        "over_30_seconds": sum(us > 30_000_000 for us in totals),
        "over_60_seconds": sum(us > 60_000_000 for us in totals),
        "seconds": {name: _seconds_summary([us / 1_000_000 for us in values])
                    for name, values in {**stages, "close_to_poll": totals}.items()},
        "stage_share": {name: sum(values) / total_us if total_us else None
                        for name, values in stages.items()},
        "limits": "Completed proposals with a recorded first poll only. Times include scheduling "
                  "and data handling. No measurement of broker fills or isolated network latency.",
    }


def packet_quote_ages(quotes, completions, events, limit):
    """Age the saved model input, distinct from the runner's per-poll quote."""
    if type(limit) is not int or limit <= 0:
        raise ValueError("invalid_quote_age_limit")
    reads = {}
    for at, event in events:
        if event["kind"] == "ai_proposal":
            reads.setdefault(event["decision_id"], []).append(at)
    if not reads.keys() <= completions.keys() or quotes.keys() != completions.keys():
        raise ValueError("unmatched_quote_evidence")

    ages = {name: [] for name in ("packet", "receipt", "first_poll", "last_poll", "all_polls")}
    crossed = 0
    threshold = limit * 1_000_000_000
    for key, (observed, received) in completions.items():
        instant, tail = provider_timestamp(quotes[key])

        def age_ns(at):
            return ((at - instant) // timedelta(microseconds=1)) * 1000 - tail

        ages["packet"].append(age_ns(observed))
        ages["receipt"].append(age_ns(received))
        # The caller has checked monotonic journal times and proposal identity.
        if key in reads:
            values = [age_ns(at) for at in reads[key]]
            ages["first_poll"].append(values[0])
            ages["last_poll"].append(values[-1])
            ages["all_polls"].extend(values)
            crossed += values[0] <= threshold < values[-1]
    return {
        "limit_seconds": limit,
        "decisions_crossing_after_first_poll": crossed,
        "stages": {name: dict(_seconds_summary([v / 1e9 for v in samples]),
                              over_limit=sum(v > threshold for v in samples))
                   for name, samples in ages.items()},
        "limits": "Age in seconds of the quote saved in the decision packet. Later polls fetch "
                  "their own quotes. Age here does not establish a trading violation or execution.",
    }


def lifetime_coverage(intervals, spans):
    """Intersect the union of half-open proposal lifetimes with disjoint clock regions."""
    merged = []
    for start, end in sorted(intervals):
        if start > end:
            raise ValueError("negative_proposal_lifetime")
        if start == end:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    totals = {name: timedelta() for name in REGIONS}
    for left, right, region in spans:
        for start, end in merged:
            if start >= right:
                break
            if end > left:
                totals[region] += min(right, end) - max(left, start)
    return {
        "seconds": sum(totals.values(), timedelta()).total_seconds(),
        "seconds_by_region": {name: value.total_seconds() for name, value in totals.items()},
    }


def watchlist_coverage(watchlist, schedule, records):
    """Compare saved date filters to a reference list, independent of actual news receipt."""
    events = watchlist["events"]
    if watchlist["timezone"] != "America/New_York" or not isinstance(events, list) or not events:
        raise ValueError("invalid_watchlist")
    expected = {day: [] for day, _, _ in schedule}
    for event in events:
        first, last = event["date"], event.get("end_date", event["date"])
        clock = event["time"]
        if not health.valid_day(first) or not health.valid_day(last) or last < first:
            raise ValueError("invalid_event_dates")
        if clock is not None:
            # A meeting range with no release time must stay untimed.
            if first != last or datetime.strptime(clock, "%H:%M").strftime("%H:%M") != clock:
                raise ValueError("invalid_event_time")
        for day, rows in expected.items():
            if first <= day <= last:
                if event in rows:
                    raise ValueError("duplicate_event")
                rows.append(event)

    counts = {day: 0 for day, rows in expected.items() if rows}
    timing = Counter(before=0, at_or_after=0, untimed=0)
    completed = 0
    for record in records:
        context = record["context"]
        day = context["session_date"]
        if context["event_watchlist"] != expected[day]:
            raise ValueError("watchlist_disagreement")
        if record["status"] != "completed":
            continue
        completed += 1
        if not expected[day]:
            continue
        counts[day] += 1
        observed = timestamp(context["as_of"]).astimezone(health.NY)
        for event in expected[day]:
            if event["time"] is None:
                timing["untimed"] += 1
            else:
                timing["before" if observed.strftime("%H:%M") < event["time"] else "at_or_after"] += 1
    return {
        "checked_attempts": len(records),
        "completed_with_events": sum(counts.values()),
        "completed_without_events": completed - sum(counts.values()),
        "completed_by_listed_session": counts,
        "listed_sessions_without_completions": sum(n == 0 for n in counts.values()),
        "event_appearances_at_packet_time": dict(timing),
        "limits": "Comparison to the file checked now. A listed time cannot establish publication, "
                  "receipt of results or influence on a proposal. One packet can contain several events.",
    }


def audit(root, calendar_path, now=None, *, watchlist=False):
    root, calendar_path = Path(root), Path(calendar_path)
    now = now or datetime.now(timezone.utc)
    directory = root / "data/telemetry/paper_ai_v1"
    before = sources(root, calendar_path)
    watch_path = root / "configs/event_watchlist_2026.json"
    if watchlist:
        if watch_path.is_symlink():
            raise ValueError("invalid_watchlist_source")
        watch_raw = watch_path.read_bytes()
        watch_records = []
    calendar = decode_object(verified_bytes(calendar_path, before))
    cfg = decode_object(verified_bytes(root / "configs/paper_ai_v1.json", before))
    gates = [cfg["entry_cutoff_minutes_before_close"], cfg["flatten_minutes_before_close"]]
    if (
        cfg["version"] != "paper_ai_v1"
        or cfg["mode"] != "paper"
        or any(type(value) is not int or not 0 <= value <= 390 for value in gates)
    ):
        raise ValueError("invalid_clock_gates")
    schedule = attendance.calendar_sessions(calendar, str(scorecard.START), 20, now)
    if schedule[-1][0] != str(scorecard.END) or now < schedule[-1][2]:
        raise ValueError("original_window_not_closed")
    operating = health.audit(directory, now=now)
    covered = attendance.audit(directory, calendar, str(scorecard.START), now=now)
    decisions = decision_audit.audit(directory, cfg, now=now)
    if (
        decisions["errors"]
        or decisions["status"] != "integrity_checks_passed"
        or any(issue != "elapsed_sessions_require_review" for issue in covered["issues"])
        or any(
            operating["source_sha256"].get(name) != before[directory / name]
            or covered["health_source_sha256"].get(name) != before[directory / name]
            for name in ("state.json", "events.jsonl")
        )
    ):
        raise ValueError("unverifiable_input_audits")
    scorecard.verify_decision_manifest(directory, decisions, operating["source_sha256"])
    events = []
    for line in verified_bytes(directory / "events.jsonl", before).splitlines():
        event = decode_object(line)
        events.append((timestamp(event["at"]), event))
    if any(a[0] > b[0] for a, b in zip(events, events[1:])):
        raise ValueError("nonmonotonic_events")
    first_events = {}
    for _, event in events:
        if event["kind"] == "ai_proposal":
            first_events.setdefault(event["decision_id"], event)
    completion_times = {}
    feature_closes = {}
    packet_quotes = {}
    completed_by_day = {}
    for path in sorted((directory / "ai_decisions").glob("*.json")):
        record = decode_object(verified_bytes(path, before))
        if watchlist:
            watch_records.append(record)
        if record["status"] == "completed":
            context = record["context"]
            received = timestamp(record["received_at"])
            packet_quotes[path.stem] = context["quote"]["t"]
            completion_times[path.stem] = (timestamp(context["as_of"]), received)
            first = first_events.get(path.stem)
            bar_close = timestamp(context["features"]["bar"]) + timedelta(minutes=1)
            feature_closes[path.stem] = bar_close
            completed_by_day.setdefault(context["session_date"], []).append(
                (bar_close, context["position_qty"], received, timestamp(first["at"]) if first else None)
            )
    expected_days = {day for day, _, _ in schedule}
    if not set(decisions["by_session"]) <= expected_days:
        raise ValueError("decisions_outside_original_window")
    attendance_by_day = {row["date"]: row["status"] for row in covered["sessions"]}
    rows, total_seconds, total_polls, total_first, total_repeats, total_completed = (
        [],
        Counter(),
        Counter(),
        Counter(),
        Counter(),
        Counter(),
    )
    slot_totals = Counter()
    longest = 0
    clock_spans = []
    for day, opened, closed in schedule:
        selected = [(at, event) for at, event in events if opened <= at < closed]
        start, end, marker, spans = partition(opened, closed, selected, *gates)
        clock_spans.extend(spans)
        durations = Counter({name: 0.0 for name in REGIONS})
        for a, b, label in spans:
            durations[label] += (b - a).total_seconds()
        polls, first, repeated, available = (
            Counter({name: 0 for name in (*REGIONS, OUTSIDE)}) for _ in range(4)
        )
        for at, event in selected:
            if event["kind"] != "ai_proposal":
                continue
            region = region_at(at, start, end, spans)
            polls[region] += 1
            key = event["decision_id"]
            if event is first_events[key]:
                first[region] += 1
            else:
                repeated[region] += 1
        completions = completed_by_day.get(day, ())
        slots = feature_slots(start, end, completions)
        longest = max(longest, slots["longest_empty_run"])
        slot_totals.update({k: v for k, v in slots.items() if k != "longest_empty_run"})
        for _, _, received, _ in completions:
            available[region_at(received, start, end, spans)] += 1
        rows.append(
            {
                "session_date": day,
                "feature_slots": slots,
                "attendance": attendance_by_day[day],
                "shortened_session": (closed - opened).total_seconds() != 390 * 60,
                "window_start": start.isoformat(),
                "window_end": end.isoformat(),
                "window_seconds": (end - start).total_seconds(),
                "first_monitoring_gap_action": marker.isoformat() if marker else None,
                "seconds_by_region": dict(durations),
                "proposal_poll_events_by_region": dict(polls),
                "first_consumption_events_by_region": dict(first),
                "repeated_proposal_polls_by_region": dict(repeated),
                "unique_completed_decisions_by_receipt_region": dict(available),
            }
        )
        for total, values in (
            (total_seconds, durations),
            (total_polls, polls),
            (total_first, first),
            (total_repeats, repeated),
            (total_completed, available),
        ):
            total.update(values)
    # Reconcile all decision events, including those outside regular sessions.
    session_polls = sum(total_polls.values())
    outside_regular = decisions["proposal_events"] - session_polls
    outside_first = decisions["unique_decisions_referenced"] - sum(total_first.values())
    outside_repeated = decisions["repeated_proposal_events"] - sum(total_repeats.values())
    if (
        min(outside_regular, outside_first, outside_repeated) < 0
        or outside_first + outside_repeated != outside_regular
        or sum(total_completed.values()) != decisions["decision_statuses"].get("completed", 0)
    ):
        raise ValueError("decision_denominator_mismatch")
    timing = first_use_timing(completion_times, first_events, cfg["ai"]["proposal_ttl_seconds"])
    if timing["used"] != decisions["unique_decisions_referenced"]:
        raise ValueError("first_poll_denominator_mismatch")
    ttl = timedelta(seconds=cfg["ai"]["proposal_ttl_seconds"])
    receipt_intervals = [(received, observed + ttl) for observed, received in completion_times.values()]
    poll_intervals = [(timestamp(event["at"]), completion_times[key][0] + ttl)
                      for key, event in first_events.items()]
    lifetime = {
        "from_receipt": lifetime_coverage(receipt_intervals, clock_spans),
        "from_first_poll": lifetime_coverage(poll_intervals, clock_spans),
        "limits": "Potential time until packet expiry inside clock windows. Supersession, state changes "
                  "and risk gates can shorten actual use. No inference of monitoring or execution.",
    }
    extra = {}
    if watchlist:
        if len(watch_records) != decisions["unique_records"]:
            raise ValueError("changed_watchlist_packets")
        result = watchlist_coverage(decode_object(watch_raw), schedule, watch_records)
        if watch_path.is_symlink() or watch_path.read_bytes() != watch_raw:
            raise ValueError("changed_watchlist")
        extra["watchlist"] = dict(result, sha256=hashlib.sha256(watch_raw).hexdigest())
    if sources(root, calendar_path) != before:
        raise ValueError("changed_evidence")
    return {
        **extra,
        "status": "logged_time_partition_complete",
        "as_of": now.isoformat(),
        "sessions": rows,
        "scheduled_sessions": 20,
        "attendance": covered["counts"],
        "window_seconds": sum(row["window_seconds"] for row in rows),
        "seconds_by_region": dict(total_seconds),
        "proposal_poll_events_by_region": dict(total_polls),
        "first_consumption_events_by_region": dict(total_first),
        "repeated_proposal_polls_by_region": dict(total_repeats),
        "unique_completed_decisions_by_receipt_region": dict(total_completed),
        "proposal_polls_outside_regular_sessions": outside_regular,
        "first_consumptions_outside_regular_sessions": outside_first,
        "repeated_polls_outside_regular_sessions": outside_repeated,
        "feature_slots": {**slot_totals, "longest_empty_run": longest},
        "first_use_timing": timing,
        "feature_to_first_poll": feature_to_first_poll(feature_closes, completion_times, first_events),
        "proposal_lifetime": lifetime,
        "packet_quote_age": packet_quote_ages(packet_quotes, completion_times, events, cfg["max_quote_age_seconds"]),
        "decision_manifest_sha256": decisions["manifest_sha256"],
        "state_sha256": before[directory / "state.json"],
        "events_sha256": before[directory / "events.jsonl"],
        "calendar_sha256": before[calendar_path],
        "configuration_sha256": hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest(),
        "limits": "The 35-minute warmup and configured entry/flatten cutoffs define a hypothetical flat-account clock window, not verified trading eligibility. Shortened sessions remain visible although the frozen rule blocks new entries. Event silence exceeds 120 seconds and is not measured downtime. Time after a logged monitoring-gap action is an observation-based partition, not a causal attribution. Other blockers and absent data may coexist. No absent proposal is treated as HOLD. Completed decisions are counted at saved receipt times, separately from repeated consumption events. No prices, returns, model calls or broker calls. Sequential reads are not atomic.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calendar", type=Path, required=True)
    parser.add_argument("--watchlist", action="store_true", help="Check saved event lists against the current calendar")
    args = parser.parse_args()
    try:
        result = audit(ROOT, args.calendar, watchlist=args.watchlist)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RecursionError):
        result = {"status": "review_required", "issues": ["invalid_or_changed_partition_evidence"]}
    print(json.dumps(result, indent=2, allow_nan=False))
    return 2 if result.get("issues") else 0


if __name__ == "__main__":
    raise SystemExit(main())
