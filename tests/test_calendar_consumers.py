"""Invalid clock evidence must fail identically across both offline CLIs."""

import json
import sys
from datetime import datetime, timezone

import pytest

from cash_cow import daily_report
from test_daily_trial_calendar import fixture as report_fixture
from test_decision_coverage import cli, fixture as decision_fixture


@pytest.mark.parametrize("consumer", ["report", "coverage"])
@pytest.mark.parametrize("old,new", [
    ('"close":', '"close":"private-clock","close":'),
    ('"sessions":', '"sessions":[],"sessions":'),
    ('"source":', '"private-clock":1e999,"source":'),
])
def test_cli_rejects_ambiguous_calendar(tmp_path, monkeypatch, capsys, consumer, old, new):
    if consumer == "report":
        report_fixture(tmp_path)
    else:
        decision_fixture(tmp_path)
    calendar = tmp_path / "calendar.json"
    raw = calendar.read_text()
    assert old in raw
    calendar.write_text(raw.replace(old, new, 1))
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    if consumer == "report":
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 12, 22, tzinfo=timezone.utc).astimezone(tz)

        monkeypatch.setattr(daily_report, "datetime", Clock)
        monkeypatch.setattr(daily_report, "ROOT", tmp_path)
        monkeypatch.setattr(daily_report, "git", lambda *_: "")
        monkeypatch.setattr(sys, "argv", [
            "daily_report", "--observations", str(tmp_path / "sessions.json"),
            "--coverage-state", str(tmp_path / "state.json"), "--trial-calendar", str(calendar)
        ])
        with pytest.raises(SystemExit) as error:
            daily_report.main()
        assert error.value.code == 2
        output = capsys.readouterr()
        assert "Invalid or unreadable performance evidence" in output.err
        assert "private-clock" not in output.err and not output.out
    else:
        result = cli(tmp_path)
        assert result.returncode == 2 and not result.stderr
        assert json.loads(result.stdout)["issues"] == ["invalid_or_changed_partition_evidence"]
        assert "private-clock" not in result.stdout
    assert before == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}


def test_coverage_rejects_ambiguous_cutoff(tmp_path):
    decision_fixture(tmp_path)
    path = tmp_path / "configs/paper_ai_v1.json"
    key = '"entry_cutoff_minutes_before_close":'
    path.write_text(path.read_text().replace(key, key + "30," + key))
    result = cli(tmp_path)
    assert result.returncode == 2 and not result.stderr
    assert json.loads(result.stdout)["issues"] == ["invalid_or_changed_partition_evidence"]


@pytest.mark.parametrize("source", ["calendar.json", "configs/paper_ai_v1.json"])
def test_coverage_rejects_temporary_clock_change(tmp_path, monkeypatch, capsys, source):
    from pathlib import Path

    from cash_cow.paper import decision_coverage

    decision_fixture(tmp_path)
    target = tmp_path / source
    read = Path.read_bytes
    reads = 0

    def temporary_swap(path):
        nonlocal reads
        raw = read(path)
        if path == target:
            reads += 1
            if reads == 2:
                data = json.loads(raw)
                if "sessions" in data:
                    data["sessions"][-1]["close"] = "13:00"
                else:
                    data["entry_cutoff_minutes_before_close"] = 30
                return json.dumps(data).encode()
        return raw

    monkeypatch.setattr(Path, "read_bytes", temporary_swap)
    monkeypatch.setattr(decision_coverage, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["decision_coverage", "--calendar", str(tmp_path / "calendar.json")])
    status = decision_coverage.main()
    assert reads >= 2
    assert status == 2
    assert json.loads(capsys.readouterr().out)["issues"] == ["invalid_or_changed_partition_evidence"]


@pytest.mark.parametrize("change", ["calendar.json", "events.jsonl", "state.json", "sessions.json", None])
def test_report_checks_sources_after_rendering(tmp_path, monkeypatch, capsys, change):
    report_fixture(tmp_path)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 22, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(daily_report, "datetime", Clock)
    monkeypatch.setattr(daily_report, "ROOT", tmp_path)
    monkeypatch.setattr(daily_report, "git", lambda *_: "")
    monkeypatch.setattr(sys, "argv", [
        "daily_report", "--observations", str(tmp_path / "sessions.json"),
        "--coverage-state", str(tmp_path / "state.json"),
        "--trial-calendar", str(tmp_path / "calendar.json"),
    ])
    original = daily_report.render_report

    def render(*args):
        text = original(*args)
        if change:
            path = tmp_path / change
            path.write_bytes(path.read_bytes() + b" ")
        return text

    monkeypatch.setattr(daily_report, "render_report", render)
    if change:
        with pytest.raises(SystemExit) as error:
            daily_report.main()
        assert error.value.code == 2
        output = capsys.readouterr()
        assert "No report was written" in output.err
        assert not output.out and str(tmp_path) not in output.err
        assert not (tmp_path / "reports/daily").exists()
    else:
        daily_report.main()
        assert "incomplete" in (tmp_path / "reports/daily/2026-12-22.md").read_text()
