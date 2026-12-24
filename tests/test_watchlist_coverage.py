"""Synthetic saved calendar context, no network, prices or articles."""

from datetime import datetime, timezone
import json
import socket
import sys

import pytest

from cash_cow.paper import decision_coverage as coverage
from test_decision_coverage import fixture


@pytest.mark.parametrize("change", [
    "stable", "no_event", "edited", "omitted", "reordered", "zone", "bad_time",
    "backwards", "duplicate", "duplicate_key", "changed_after_join", "symlink",
])
def test_cli_checks_packet_lists_and_retains_missing_event_days(tmp_path, monkeypatch, capsys, change):
    fixture(tmp_path)
    packet = next((tmp_path / "data/telemetry/paper_ai_v1/ai_decisions").glob("*.json"))
    watch = tmp_path / "configs/event_watchlist_2026.json"
    # The synthetic packet is timestamped at 10:59 New York time.
    events = [
        {"name": "PRIVATE", "date": "2026-11-04", "end_date": "2026-11-05", "time": None},
        {"name": "now", "date": "2026-11-05", "time": "10:59"},
        {"name": "later", "date": "2026-11-05", "time": "11:00"},
        {"name": "missing", "date": "2026-11-06", "time": "08:30"},
    ]
    data = {"timezone": "America/New_York", "events": events}
    if change == "zone":
        data["timezone"] = "UTC"
    elif change == "bad_time":
        events[1]["time"] = "25:00"
    elif change == "backwards":
        events[0]["end_date"] = "2026-11-03"
    elif change == "duplicate":
        events.insert(0, events[0])
    elif change == "no_event":
        data["events"] = events[-1:]
    watch.write_text(json.dumps(data))
    record = json.loads(packet.read_bytes())
    saved = record["context"]["event_watchlist"] = data["events"][:-1]
    if change == "edited":
        saved[0]["name"] = "changed"
    elif change == "omitted":
        del record["context"]["event_watchlist"]
    elif change == "reordered":
        saved.reverse()
    elif change == "duplicate_key":
        watch.write_text('{"events":[],' + watch.read_text()[1:])
    elif change == "symlink":
        target = watch.rename(watch.with_suffix(".other"))
        watch.symlink_to(target)
    elif change == "changed_after_join":
        original = coverage.watchlist_coverage

        def replace(*args):
            result = original(*args)
            watch.write_bytes(watch.read_bytes() + b" ")
            return result

        monkeypatch.setattr(coverage, "watchlist_coverage", replace)
    packet.write_text(json.dumps(record))

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 4, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(socket.socket, "connect", lambda *_: pytest.fail("unexpected network"))
    monkeypatch.setattr(coverage, "ROOT", tmp_path)
    monkeypatch.setattr(coverage, "datetime", Clock)
    monkeypatch.setattr(sys, "argv", ["coverage", "--calendar", str(tmp_path / "calendar.json"), "--watchlist"])
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    valid = change in ("stable", "no_event")
    assert coverage.main() == (0 if valid else 2)
    out = capsys.readouterr()
    assert not out.err and "PRIVATE" not in out.out and str(tmp_path) not in out.out
    result = json.loads(out.out)
    if valid:
        row = result["watchlist"]
        assert row["checked_attempts"] == 1
        assert row["completed_with_events"] + row["completed_without_events"] == 1
        if change == "stable":
            assert row["completed_with_events"] == 1
            assert row["event_appearances_at_packet_time"] == {"before": 1, "at_or_after": 1, "untimed": 1}
            assert row["completed_by_listed_session"] == {"2026-11-04": 0, "2026-11-05": 1, "2026-11-06": 0}
            assert row["listed_sessions_without_completions"] == 2
        else:
            assert row["completed_without_events"] == 1
            assert row["completed_by_listed_session"] == {"2026-11-06": 0}
    else:
        assert "watchlist" not in result and result["status"] == "review_required"
    if change != "changed_after_join":
        assert before == {p: p.read_bytes() for p in before}
