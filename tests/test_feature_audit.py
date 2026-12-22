"""Synthetic SPY inputs for the read-only feature replay CLI."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import socket
import sys

import pytest

from cash_cow.paper.strategy import signal
from test_decision_coverage import fixture


def save(path, obj):
    path.write_text(json.dumps(obj))


def setup(root):
    fixture(root)
    cfg = root / "configs/paper_ai_v1.json"
    save(cfg, {**json.loads(cfg.read_bytes()), "max_bar_age_seconds": 120, "feed": "iex"})
    d = root / "data/telemetry/paper_ai_v1"
    (d / "bars").mkdir()
    start = datetime(2026, 11, 5, 14, 30, tzinfo=timezone.utc)
    bars = [{"t": (start + timedelta(minutes=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "o": 5, "h": 6, "l": 4, "c": 5, "v": 10} for i in range(85)]
    at = start + timedelta(minutes=85, seconds=1)
    snap = d / "bars/20261105T155501Z.json"
    save(snap, {"observed_at": at.isoformat(), "feed": "iex", "bars": bars})
    decision = next((d / "ai_decisions").iterdir())
    record = json.loads(decision.read_bytes())
    features = signal(bars, start, at)
    record["context"].update(features=features, feed="iex")
    save(decision, record)
    events = d / "events.jsonl"
    obs = {"kind": "observation", "signal": features, "qty": 0, "at": at.isoformat()}
    events.write_text(json.dumps(obs) + "\n" + events.read_text())
    return snap, decision, events


def run(root, monkeypatch, capsys, code):
    from cash_cow.paper import feature_audit

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 22, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(feature_audit, "datetime", Clock)
    monkeypatch.setattr(feature_audit, "ROOT", root)
    monkeypatch.setattr(socket.socket, "connect", lambda *_: pytest.fail("unexpected network activity"))
    monkeypatch.setattr(sys, "argv", ["feature_audit", "--calendar", str(root / "calendar.json")])
    assert feature_audit.main() == code
    output = capsys.readouterr()
    assert not output.err
    for private in ("private", str(root), "20261105T155501Z", "vwap_proxy", "15:54:00"):
        assert private not in output.out
    return json.loads(output.out)


def test_replay_checks_both_sources_once_per_packet(tmp_path, monkeypatch, capsys):
    snap, _, _ = setup(tmp_path)
    other = json.loads(snap.read_bytes())
    other.update(observed_at="2026-11-05T15:50:01Z", bars=other["bars"][:-5])
    save(snap.with_name("20261105T155001Z.json"), other)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    result = run(tmp_path, monkeypatch, capsys, 0)
    assert result["packets"] == result["matched_both"] == 1
    assert result["snapshots"] == 2 and result["unlinked_snapshots"] == 1
    assert result["journal_matches"] == result["snapshot_matches"] == 1
    assert before == {p: p.read_bytes() for p in before}


@pytest.mark.parametrize("change", [
    "missing", "future", "tamper", "boolean", "wrong_feed", "missing_minute",
    "precision", "snapshot_duplicate", "latest_mismatch", "journal_late",
    "journal_quantity", "journal_absent", "symlink", "bad_filename",
])
def test_cli_never_certifies_bad_or_late_evidence(tmp_path, monkeypatch, capsys, change):
    path, packet, events = setup(tmp_path)
    snap = json.loads(path.read_bytes())
    lines = events.read_text().splitlines()
    obs = json.loads(lines[0])
    if change == "missing":
        path.unlink()
    elif change == "future":
        # A later save with the same five-minute feature cannot confirm an earlier packet.
        snap["observed_at"] = "2026-11-05T15:59:01Z"
        start = datetime(2026, 11, 5, 15, 55, tzinfo=timezone.utc)
        snap["bars"].extend([{**snap["bars"][0], "t": (start + timedelta(minutes=i)).isoformat()}
                             for i in range(4)])
        path.unlink()
        save(path.with_name("20261105T155901Z.json"), snap)
    elif change == "tamper":
        snap["bars"][0]["h"] = 7
        save(path, snap)
    elif change == "boolean":
        record = json.loads(packet.read_bytes())
        record["context"]["features"]["ready"] = 1
        save(packet, record)
    elif change == "wrong_feed":
        save(path, {**snap, "feed": "private"})
    elif change == "missing_minute":
        snap["bars"].pop(3)
        save(path, snap)
    elif change == "precision":
        snap["bars"][0]["t"] = "2026-11-05T14:30:00.000000001Z"
        save(path, snap)
    elif change == "snapshot_duplicate":
        save(path.with_name("20261105T155502Z.json"), {**snap, "observed_at": "2026-11-05T15:55:02Z"})
    elif change == "symlink":
        target = path.rename(tmp_path / "private")
        path.symlink_to(target)
    elif change == "bad_filename":
        path.rename(path.with_name("private.json"))
    else:
        if change == "latest_mismatch":
            obs["at"] = "2026-11-05T15:58:59Z"
            obs["signal"]["close"] = 6
            lines.insert(1, json.dumps(obs))
        elif change == "journal_late":
            lines[0] = json.dumps({**obs, "at": "2026-11-05T15:59:00.000001Z"})
        elif change == "journal_quantity":
            lines[0] = json.dumps({**obs, "qty": 1})
        else:
            lines.pop(0)
        events.write_text("\n".join(lines))
    issues = run(tmp_path, monkeypatch, capsys, 2)["issues"]
    specific = {
        "missing": "no_prior_snapshot", "future": "no_prior_snapshot",
        "tamper": "snapshot_feature_difference", "latest_mismatch": "journal_feature_difference",
        "journal_late": "no_prior_observation", "journal_quantity": "no_prior_observation",
        "journal_absent": "no_prior_observation",
    }
    assert issues
    if change in specific:
        assert issues == {specific[change]: 1}


def test_refuses_snapshot_swap_during_replay(tmp_path, monkeypatch, capsys):
    target, _, _ = setup(tmp_path)
    read = Path.read_bytes

    def replace(path):
        raw = read(path)
        if path == target:
            path.write_bytes(raw + b" ")
        return raw

    monkeypatch.setattr(Path, "read_bytes", replace)
    assert run(tmp_path, monkeypatch, capsys, 2)["issues"]
