"""Synthetic fixed calendars and private packet fixtures, never market prices."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import subprocess
import sys

import pytest

from cash_cow.paper.decision_coverage import REGIONS, partition
from cash_cow.paper.client import timestamp
from test_scorecard_cli import write_fixture
from test_decision_audit import fixture as decision_fixture


def fixture(root, with_decision=True):
    write_fixture(root)
    cfg_path = root / "configs/paper_ai_v1.json"
    cfg = json.loads(cfg_path.read_bytes())
    cfg.update(mode="paper", entry_cutoff_minutes_before_close=60, flatten_minutes_before_close=10)
    cfg_path.write_text(json.dumps(cfg))
    directory = root / "data/telemetry/paper_ai_v1"
    if with_decision:
        (directory / "ai_decisions").rmdir()
        decision_fixture(directory)
        with (directory / "events.jsonl").open("a") as stream:
            stream.write(
                "\n" + json.dumps({"at": "2026-11-05T16:01:00Z", "kind": "flat", "reason": "monitoring_gap"})
            )
    # Remove price fixtures to prove the diagnostic needs neither of these.
    (root / "reference.json").unlink()
    (directory / "sessions.json").unlink()


CLI = """
import socket,sys
from pathlib import Path
from datetime import datetime,timezone
from cash_cow.paper import decision_coverage as m
root,race=Path(sys.argv[1]),sys.argv[2]
m.ROOT=root
class Clock(datetime):
    @classmethod
    def now(cls,tz=None):
        value=datetime(2026,12,14,8,tzinfo=timezone.utc)
        return value.astimezone(tz) if tz else value.replace(tzinfo=None)
m.datetime=Clock
def forbidden(*a,**k):raise AssertionError('network forbidden')
socket.socket.connect=forbidden
socket.create_connection=forbidden
original=m.partition
def partition(*args):
    result=original(*args)
    if race=='events':
        path=root/'data/telemetry/paper_ai_v1/events.jsonl'
        path.write_bytes(path.read_bytes()+b'\\n')
    elif race=='decision_inventory':
        (root/'data/telemetry/paper_ai_v1/ai_decisions/new.json').write_text('{}')
    return result
m.partition=partition
sys.argv=['decision_coverage','--calendar',str(root/'calendar.json')]
raise SystemExit(m.main())
"""


def cli(root, race="none"):
    return subprocess.run(
        [sys.executable, "-B", "-c", CLI, str(root), race], capture_output=True, text=True, timeout=20
    )


def test_real_cli_partitions_time_without_overlapping_gaps_or_imputed_decisions(tmp_path):
    fixture(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    result = cli(tmp_path)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["scheduled_sessions"] == len(report["sessions"]) == 20
    assert report["window_seconds"] == 343200
    assert sum(report["seconds_by_region"].values()) == report["window_seconds"]
    row = next(row for row in report["sessions"] if row["session_date"] == "2026-11-05")
    # Missing state cannot erase separately verified decisions or imply attendance.
    assert row["attendance"] == "missing"
    assert row["seconds_by_region"] == dict(zip(REGIONS, (14340, 3300, 60)))
    # Three polls of one packet can only contribute one interval.
    life = report["proposal_lifetime"]
    assert life["from_receipt"]["seconds_by_region"] == dict(zip(REGIONS, (0, 56, 60)))
    assert life["from_first_poll"]["seconds_by_region"] == dict(zip(REGIONS, (0, 0, 60)))
    assert life["from_receipt"]["seconds"] == 116
    assert life["from_first_poll"]["seconds"] == 60
    assert row["proposal_poll_events_by_region"][REGIONS[2]] == 3
    assert row["first_consumption_events_by_region"][REGIONS[2]] == 1
    assert row["repeated_proposal_polls_by_region"][REGIONS[2]] == 2
    # A receipt can exist between distant journal events; silence is not downtime.
    assert row["unique_completed_decisions_by_receipt_region"][REGIONS[1]] == 1
    short = next(row for row in report["sessions"] if row["session_date"] == "2026-11-27")
    assert short["shortened_session"] and short["window_seconds"] == 6900
    assert short["seconds_by_region"][REGIONS[1]] == 6900
    assert sum(short["unique_completed_decisions_by_receipt_region"].values()) == 0
    assert "private-" not in result.stdout
    assert before == {p: p.read_bytes() for p in before}


def test_cli_all_missing_proposals_remain_zero_counts_not_hold(tmp_path):
    fixture(tmp_path, with_decision=False)
    result = cli(tmp_path)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert sum(report["unique_completed_decisions_by_receipt_region"].values()) == 0
    assert sum(report["proposal_poll_events_by_region"].values()) == 0
    assert report["seconds_by_region"][REGIONS[1]] == report["window_seconds"]
    assert report["attendance"] == {"incomplete": 1, "missing": 19}


def test_cli_exact_entry_cutoff_excludes_polls_but_retains_earlier_receipt(tmp_path):
    fixture(tmp_path)
    directory = tmp_path / "data/telemetry/paper_ai_v1"
    old = next((directory / "ai_decisions").glob("*.json"))
    record = json.loads(old.read_bytes())
    for item, key in (
        (record, "received_at"),
        (record["context"], "as_of"),
        (record["context"]["quote"], "t"),
        (record["context"]["features"], "bar"),
    ):
        item[key] = (timestamp(item[key]) + timedelta(hours=4)).isoformat()
    context = record["context"]
    slot = hashlib.sha256(f"paper_ai_v1:{context['features']['bar']}:0.0".encode()).hexdigest()[:24]
    usage = json.loads((directory / "ai_subscription_usage.json").read_bytes())
    usage["2026-11-05"][slot] = usage["2026-11-05"].pop(old.stem)
    (directory / "ai_subscription_usage.json").write_text(json.dumps(usage))
    old.unlink()
    (directory / "ai_decisions" / f"{slot}.json").write_text(json.dumps(record))
    events = [json.loads(line) for line in (directory / "events.jsonl").read_text().splitlines()]
    for event in events:
        event["at"] = (timestamp(event["at"]) + timedelta(hours=4)).isoformat()
        if event["kind"] == "ai_proposal":
            event.update(decision_id=slot, as_of=context["as_of"])
    (directory / "events.jsonl").write_text("\n".join(json.dumps(event) for event in events))
    result = cli(tmp_path)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["proposal_poll_events_by_region"]["outside_entry_check_window"] == 3
    assert report["repeated_proposal_polls_by_region"]["outside_entry_check_window"] == 2
    assert report["unique_completed_decisions_by_receipt_region"][REGIONS[1]] == 1
    assert report["seconds_by_region"][REGIONS[0]] == 0


def test_cli_first_consumption_before_open_is_not_counted_twice(tmp_path):
    fixture(tmp_path)
    directory = tmp_path / "data/telemetry/paper_ai_v1"
    old = next((directory / "ai_decisions").glob("*.json"))
    record = json.loads(old.read_bytes())
    context = record["context"]
    for item, key in (
        (record, "received_at"),
        (context, "as_of"),
        (context["quote"], "t"),
        (context["features"], "bar"),
    ):
        item[key] = (timestamp(item[key]) - timedelta(minutes=90)).isoformat()
    context["news"] = []
    slot = hashlib.sha256(f"paper_ai_v1:{context['features']['bar']}:0.0".encode()).hexdigest()[:24]
    usage = json.loads((directory / "ai_subscription_usage.json").read_bytes())
    usage["2026-11-05"][slot] = usage["2026-11-05"].pop(old.stem)
    (directory / "ai_subscription_usage.json").write_text(json.dumps(usage))
    old.unlink()
    (directory / "ai_decisions" / f"{slot}.json").write_text(json.dumps(record))
    base = {"kind": "ai_proposal", "decision_id": slot, "as_of": context["as_of"], **record["proposal"]}
    events = [dict(base, at=f"2026-11-05T{time}Z") for time in ("14:29:10", "14:30:00", "14:30:00")]
    (directory / "events.jsonl").write_text("\n".join(json.dumps(event) for event in events))
    result = cli(tmp_path)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["proposal_polls_outside_regular_sessions"] == 1
    assert report["first_consumptions_outside_regular_sessions"] == 1
    assert report["repeated_polls_outside_regular_sessions"] == 0
    assert sum(report["first_consumption_events_by_region"].values()) == 0
    assert sum(report["repeated_proposal_polls_by_region"].values()) == 2


@pytest.mark.parametrize("case", ["corrupt_event", "unmatched_proposal", "future_calendar", "bad_clock_gate"])
def test_cli_invalid_evidence_fails_closed_without_private_text(tmp_path, case):
    fixture(tmp_path)
    directory = tmp_path / "data/telemetry/paper_ai_v1"
    if case == "corrupt_event":
        (directory / "events.jsonl").write_text("PRIVATE_MARKER")
    elif case == "unmatched_proposal":
        next((directory / "ai_decisions").glob("*.json")).unlink()
    elif case == "future_calendar":
        path = tmp_path / "calendar.json"
        value = json.loads(path.read_bytes())
        value["fetched_at"] = "2030-01-01T00:00:00Z"
        path.write_text(json.dumps(value))
    else:
        path = tmp_path / "configs/paper_ai_v1.json"
        value = json.loads(path.read_bytes())
        value["flatten_minutes_before_close"] = True
        path.write_text(json.dumps(value))
    result = cli(tmp_path)
    assert result.returncode == 2 and not result.stderr
    assert json.loads(result.stdout)["issues"] == ["invalid_or_changed_partition_evidence"]
    assert "PRIVATE_MARKER" not in result.stdout


@pytest.mark.parametrize("race", ["events", "decision_inventory"])
def test_cli_detects_source_or_inventory_change_after_auditing(tmp_path, race):
    fixture(tmp_path)
    result = cli(tmp_path, race)
    assert result.returncode == 2 and not result.stderr
    assert json.loads(result.stdout)["issues"] == ["invalid_or_changed_partition_evidence"]


def test_partition_respects_boundaries_threshold_and_nonpersistent_filters():
    opened = datetime(2026, 11, 4, 14, 30, tzinfo=timezone.utc)
    closed = opened + timedelta(minutes=120)
    start = opened + timedelta(minutes=35)
    end = closed - timedelta(minutes=60)
    events = [(start + timedelta(seconds=120 * k), {"kind": "warmup"}) for k in range(13)]
    events.append((end, {"kind": "entry_blocked", "reason": "spread_limit"}))
    a, b, marker, spans = partition(opened, closed, events, 60, 10)
    assert (a, b, marker) == (start, end, None)
    assert spans == [(start, end, REGIONS[2])]
    events[1] = (events[1][0] + timedelta(seconds=1), events[1][1])
    _, _, _, spans = partition(opened, closed, events, 60, 10)
    assert sum((b - a).total_seconds() for a, b, label in spans if label == REGIONS[1]) == 121


def test_flatten_gate_before_entry_cutoff_and_empty_window_are_retained():
    opened = datetime(2026, 11, 4, 14, 30, tzinfo=timezone.utc)
    closed = opened + timedelta(minutes=210)
    start, end, _, _ = partition(opened, closed, [], 60, 80)
    assert (end - start).total_seconds() == 95 * 60
    start, end, _, spans = partition(opened, closed, [], 200, 10)
    assert start == end and spans == []


def test_first_poll_latency_excludes_reuse_and_starts_expiry_at_packet_time(tmp_path):
    fixture(tmp_path)
    path = tmp_path / "data/telemetry/paper_ai_v1/events.jsonl"
    events = [json.loads(line) for line in path.read_text().splitlines()]
    events[0]["at"] = "2026-11-05T15:59:08.250000Z"
    path.write_text("\n".join(map(json.dumps, events)))
    result = cli(tmp_path)
    assert result.returncode == 0, result.stderr
    timing = json.loads(result.stdout)["first_use_timing"]
    assert timing["completed"] == timing["used"] == 1
    assert timing["completed_without_poll"] == 0
    for key, seconds in (
        ("packet_to_receipt_seconds", 4),
        ("receipt_to_first_poll_seconds", 4.25),
        ("packet_to_first_poll_seconds", 8.25),
        ("ttl_remaining_at_first_poll_seconds", 111.75),
    ):
        assert timing[key] == {"count": 1, "min": seconds, "median": seconds, "p95": seconds, "max": seconds}
    assert "private-" not in result.stdout


@pytest.mark.parametrize("with_decision", [False, True])
def test_no_poll_leaves_first_use_unavailable_even_with_receipt(tmp_path, with_decision):
    fixture(tmp_path, with_decision)
    if with_decision:
        path = tmp_path / "data/telemetry/paper_ai_v1/events.jsonl"
        path.write_text(path.read_text().splitlines()[-1])
    result = cli(tmp_path)
    assert result.returncode == 0, result.stderr
    ages = json.loads(result.stdout)["packet_quote_age"]["stages"]
    assert ages["receipt"]["count"] == int(with_decision)
    assert ages["first_poll"]["median"] is None and ages["last_poll"]["count"] == 0
    life = json.loads(result.stdout)["proposal_lifetime"]
    assert life["from_receipt"]["seconds"] == (116 if with_decision else 0)
    assert life["from_first_poll"]["seconds"] == 0
    timing = json.loads(result.stdout)["first_use_timing"]
    assert timing["completed"] == timing["completed_without_poll"] == int(with_decision)
    assert timing["used"] == 0
    assert timing["packet_to_receipt_seconds"]["count"] == int(with_decision)
    unavailable = {"count": 0, "min": None, "median": None, "p95": None, "max": None}
    assert timing["packet_to_first_poll_seconds"] == timing["receipt_to_first_poll_seconds"] == unavailable
    assert timing["ttl_remaining_at_first_poll_seconds"] == unavailable


def test_first_use_nearest_rank_and_inclusive_expiry():
    from cash_cow.paper.decision_coverage import first_use_timing

    start = timestamp("2026-11-05T15:59:00Z")
    completions = {i: (start, start + timedelta(seconds=1)) for i in range(1, 21)}
    polls = {i: {"at": (start + timedelta(seconds=i)).isoformat()} for i in reversed(completions)}
    result = first_use_timing(completions, polls, 20)
    assert result["packet_to_first_poll_seconds"] == {
        "count": 20,
        "min": 1,
        "median": 10.5,
        "p95": 19,
        "max": 20,
    }
    assert result["ttl_remaining_at_first_poll_seconds"]["min"] == 0
    assert result["receipt_to_first_poll_seconds"]["min"] == 0
    for invalid in (19, True, 20.0):
        with pytest.raises(ValueError):
            first_use_timing(completions, polls, invalid)
    with pytest.raises(ValueError):
        first_use_timing({}, polls, 20)
    polls[1]["at"] = start.isoformat()
    with pytest.raises(ValueError):
        first_use_timing(completions, polls, 20)


def test_clipped_union_across_regions_handles_nesting_repeats_and_touching_intervals():
    from cash_cow.paper.decision_coverage import lifetime_coverage

    def at(seconds):
        return timestamp("2026-11-05T15:59:00Z") + timedelta(seconds=seconds)

    spans = [(at(0), at(10), REGIONS[2]), (at(10), at(20), REGIONS[1]), (at(20), at(30), REGIONS[0])]
    intervals = [(at(-2), at(4)), (at(4), at(15)), (at(10), at(12)), (at(9), at(15)),
                 (at(17), at(17)), (at(19.999999), at(42)), (at(30), at(31))]
    result = lifetime_coverage(reversed(intervals + intervals), spans)
    assert result["seconds_by_region"] == dict(zip(REGIONS, (10, 5.000001, 10)))
    assert result["seconds"] == 25.000001
    assert lifetime_coverage(intervals, [])["seconds"] == 0
    assert lifetime_coverage([(at(-10), at(0)), (at(30), at(45))], spans)["seconds"] == 0
    with pytest.raises(ValueError):
        lifetime_coverage([(at(2), at(1))], spans)


@pytest.mark.parametrize("clock,expired", [
    ("15:58:59.999999999", 1), ("15:59:00", 0), ("15:59:00.000000001", 0),
])
def test_cli_original_quote_ages_across_repeated_polls(tmp_path, clock, expired):
    fixture(tmp_path)
    folder = tmp_path / "data/telemetry/paper_ai_v1"
    packet = next((folder / "ai_decisions").glob("*.json"))
    record = json.loads(packet.read_bytes())
    record["context"]["quote"]["t"] = "2026-11-05T" + clock + "Z"
    packet.write_text(json.dumps(record))
    path = folder / "events.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    rows[2]["at"] = "2026-11-05T16:00:01Z"
    path.write_text("\n".join(map(json.dumps, rows)))
    result = cli(tmp_path)
    assert result.returncode == 0
    report = json.loads(result.stdout)["packet_quote_age"]
    stages = report["stages"]
    assert report["limit_seconds"] == 60
    assert stages["packet"]["over_limit"] == stages["receipt"]["over_limit"] == 0
    assert stages["first_poll"]["over_limit"] == expired
    assert stages["last_poll"]["over_limit"] == 1
    assert stages["all_polls"]["over_limit"] == 1 + 2 * expired
    assert stages["all_polls"]["count"] == 3 and stages["last_poll"]["count"] == 1
    assert report["decisions_crossing_after_first_poll"] == 1 - expired


def test_cli_first_use_includes_wait_between_bar_close_and_packet(tmp_path):
    fixture(tmp_path)
    path = tmp_path / "data/telemetry/paper_ai_v1/events.jsonl"
    events = [json.loads(line) for line in path.read_text().splitlines()]
    events[0]["at"] = "2026-11-05T15:59:08.250000Z"
    path.write_text("\n".join(map(json.dumps, events)))
    before = path.read_bytes()
    result = cli(tmp_path)
    assert result.returncode == 0 and path.read_bytes() == before
    assert "private-" not in result.stdout
    timing = json.loads(result.stdout)["feature_to_first_poll"]
    assert timing["completed"] == timing["used"] == 1
    assert timing["without_poll"] == 0
    assert timing["over_30_seconds"] == timing["over_60_seconds"] == 1
    phases = {"close_to_packet": 240, "packet_to_receipt": 4, "receipt_to_poll": 4.25}
    assert timing["stage_share"] == pytest.approx({k: v / 248.25 for k, v in phases.items()})
    for name, value in {**phases, "close_to_poll": 248.25}.items():
        assert timing["seconds"][name] == dict(count=1, min=value, median=value, p95=value, max=value)


def test_feature_delay_thresholds_and_mixed_denominators():
    from cash_cow.paper.decision_coverage import feature_to_first_poll

    start = timestamp("2026-11-05T15:55:00Z")
    closes = dict.fromkeys(range(5), start)
    completions = {k: (start, start + timedelta(seconds=1)) for k in closes}
    completions[4] = (start, start + timedelta(seconds=100))  # Never polled.
    polls = {i: {"at": (start + timedelta(microseconds=us)).isoformat()}
             for i, us in enumerate([30_000_000, 30_000_001, 60_000_000, 60_000_001])}
    timing = feature_to_first_poll(closes, completions, polls)
    assert (timing["used"], timing["without_poll"]) == (4, 1)
    assert (timing["over_30_seconds"], timing["over_60_seconds"]) == (3, 1)
    assert timing["seconds"]["close_to_poll"]["median"] == pytest.approx(45.0000005)
    assert timing["seconds"]["packet_to_receipt"]["max"] == 1
    assert timing["stage_share"]["packet_to_receipt"] == pytest.approx(4 / 180.000002)
    assert sum(timing["stage_share"].values()) == pytest.approx(1)
    unused = feature_to_first_poll(closes, completions, {})
    assert unused["without_poll"] == 5 and unused["seconds"]["close_to_poll"]["median"] is None
    assert set(unused["stage_share"].values()) == {None}


def test_feature_delay_rejects_crossed_clocks_and_preserves_zero_time():
    from cash_cow.paper.decision_coverage import feature_to_first_poll

    at = timestamp("2026-11-05T15:55:00Z")
    later = at + timedelta(microseconds=1)
    poll = {1: {"at": at.isoformat()}}
    zero = feature_to_first_poll({1: at}, {1: (at, at)}, poll)
    assert set(zero["stage_share"].values()) == {None}
    assert zero["seconds"]["close_to_poll"]["min"] == 0
    for closes, completion in [({}, (at, at)), ({1: later}, (at, at)),
                               ({1: at}, (later, at)), ({1: at}, (at, later))]:
        with pytest.raises(ValueError):
            feature_to_first_poll(closes, {1: completion}, poll)
