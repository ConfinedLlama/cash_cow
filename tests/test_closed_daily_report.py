"""Synthetic closed-trial report generated through the public CLI."""

import subprocess
import sys

import pytest

from cash_cow.paper import closeout_audit
from test_closeout_audit import make_fixture


def setup_trial(root):
    pin = make_fixture(root)
    for src, target in (
        ("reference.json", closeout_audit.REFERENCE),
        ("closeout.json", closeout_audit.CLOSEOUT),
    ):
        destination = root / target
        destination.parent.mkdir(exist_ok=True, parents=True)
        (root / src).rename(destination)
    return pin


COMMAND = """
import socket, sys
from datetime import datetime, timezone
from pathlib import Path
from cash_cow import daily_report as report
from cash_cow.paper import closeout_audit
root, pin, race = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 12, 14, 16, 30, tzinfo=timezone.utc).astimezone(tz)
def no_network(*args, **kwargs):
    raise AssertionError("No network access")
socket.socket.connect = no_network
report.datetime = Clock
report.ROOT = root
report.git = lambda root, *args: "" if args[0] == "log" else "a"*40
closeout_audit.CLOSEOUT_SHA256 = pin
original = closeout_audit.audit
def check(*args, **kwargs):
    if race and race != "during-render":
        path = root/race
        path.write_bytes(path.read_bytes()+b' ')
    return original(*args, **kwargs)
closeout_audit.audit = check
render = report.render_report
def change_reference(*args):
    body = render(*args)
    if race == "during-render":
        path = root / closeout_audit.REFERENCE
        path.write_bytes(path.read_bytes()+b" ")
    return body
report.render_report = change_reference
sys.argv = ["daily_report", "--closed-trial-calendar", str(root/"calendar.json"), *sys.argv[4:]]
report.main()
"""


def run(root, pin, *extra, race=""):
    return subprocess.run(
        [sys.executable, "-B", "-c", COMMAND, str(root), pin, race, *extra],
        text=True,
        capture_output=True,
        timeout=20,
    )


def test_complete_report_join_retains_losses_nulls_and_reference_gaps(tmp_path):
    pin = setup_trial(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    result = run(tmp_path, pin)
    assert result.returncode == 0, result.stderr
    output = tmp_path / "reports/daily/2026-12-15.md"
    body = output.read_text()
    table = [line for line in body.splitlines() if line.startswith("| 2026-")]
    assert len(table) == 20
    assert table[0] == "| 2026-11-04 | incomplete | present | 0 | -1.000% | 0.000% | 0.824% |"
    assert table[-1] == "| 2026-12-02 | missing | unavailable | 0 | unavailable | 0.000% | unavailable |"
    assert "0 completed decisions" in body and "0 filled orders" in body
    assert "opening_nav" not in body
    assert all(path.read_bytes() == raw for path, raw in before.items())
    assert run(tmp_path, pin).returncode != 0
    assert body == output.read_text()


@pytest.mark.parametrize(
    "change",
    [
        "during-render",
        closeout_audit.REFERENCE,
        closeout_audit.CLOSEOUT,
        "calendar.json",
        "data/telemetry/paper_ai_v1/sessions.json",
        "data/telemetry/paper_ai_v1/state.json",
        "data/telemetry/paper_ai_v1/ai_subscription_usage.json",
    ],
)
def test_changed_bytes_between_load_and_audit_prevent_publication(tmp_path, change):
    result = run(tmp_path, setup_trial(tmp_path), race=change)
    assert result.returncode == 2
    assert "Closed trial verification failed" in result.stderr and not result.stdout
    assert not (tmp_path / "reports/daily").exists()


@pytest.mark.parametrize(
    "extra",
    [
        ["--date", "2026-12-14"],
        ["--observations", "alternative.json"],
        ["--trial-calendar", "alternative.json"],
        ["--coverage-state", "state.json"],
    ],
)
def test_closed_mode_rejects_backdating_and_alternate_sources(tmp_path, extra):
    result = run(tmp_path, setup_trial(tmp_path), *extra)
    assert result.returncode == 2
    assert not (tmp_path / "reports/daily").exists()


def test_invalid_source_text_does_not_leak_into_report_or_stderr(tmp_path):
    pin = setup_trial(tmp_path)
    (tmp_path / "calendar.json").write_text("PRIVATE_MARKER")
    result = run(tmp_path, pin)
    assert result.returncode == 2 and not result.stdout
    assert "PRIVATE_MARKER" not in result.stderr and "Traceback" not in result.stderr
    assert not (tmp_path / "reports/daily").exists()
