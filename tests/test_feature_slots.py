"""Nominal five-minute decision slots, independent of continuous-time coverage."""

from datetime import datetime, timedelta, timezone
import json

import pytest

from cash_cow.paper import decision_coverage
from test_decision_coverage import cli, fixture


def test_cli_keeps_missing_dates_and_counts_the_bar_once(tmp_path):
    fixture(tmp_path)
    proc = cli(tmp_path)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    rows = {row["session_date"]: row["feature_slots"] for row in report["sessions"]}
    assert len(rows) == 20
    assert rows["2026-11-27"]["scheduled"] == rows["2026-11-27"]["longest_empty_run"] == 23
    assert rows["2026-11-04"]["longest_empty_run"] == 59
    day = rows["2026-11-05"]
    assert day["scheduled"] == 59 and day["completed_flat"] == 1
    # 10:55 feature, received 10:59:04, first poll at 11:00 exactly.
    assert day["received_in_slot"] == 1 and day["first_poll_in_slot"] == 0
    assert day["longest_empty_run"] == 48
    counts = report["feature_slots"]
    assert counts["scheduled"] == 1144
    assert counts["completed_flat"] == counts["received_in_slot"] == 1
    assert counts["first_poll_in_slot"] == counts["outside_window"] == counts["nonflat"] == 0
    assert counts["longest_empty_run"] == 59
    assert counts["empty_session_slots"] == 1085
    assert counts["before_first"] == 10 and counts["after_last"] == 48
    assert counts["between"] == 0


START = datetime(2026, 11, 5, 15, 5, tzinfo=timezone.utc)


def minute(n):
    return START + timedelta(minutes=n)


def test_clock_grid_excludes_outside_bars_late_polls_and_nonflat_decisions():
    completed = [
        (minute(-5), 0, minute(0), minute(0)),
        (minute(0), 0, minute(0), minute(0)),
        (minute(0), 2, minute(0), minute(1)),
        (minute(10), 0, minute(15), minute(16)),
        (minute(15), 0, minute(16), None),
        (minute(20), 0, minute(21), minute(22)),
        (minute(25), 0, minute(26), minute(26)),
    ]
    assert decision_coverage.feature_slots(START, minute(22), completed) == {
        "before_first": 0, "after_last": 0, "between": 1, "empty_session_slots": 0,
        "scheduled": 5, "completed_flat": 4, "received_in_slot": 3,
        "first_poll_in_slot": 1, "nonflat": 1, "outside_window": 2, "longest_empty_run": 1,
    }


@pytest.mark.parametrize("offset,expected", [(0, 0), (1, 1), (5, 1), (11, 3)])
def test_empty_clock_grid(offset, expected):
    result = decision_coverage.feature_slots(START, minute(offset), [])
    assert result["scheduled"] == result["longest_empty_run"] == expected
    assert result["completed_flat"] == 0


def test_duplicate_slot_cannot_inflate_denominator():
    with pytest.raises(ValueError):
        decision_coverage.feature_slots(START, minute(10), [(START, 0, START, None)] * 2)
