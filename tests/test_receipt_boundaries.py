"""Exercise the manual command using only synthetic data and temporary output."""
from datetime import datetime, timedelta
import json
import sys

import pytest

from cash_cow.packet_research import capture
from cash_cow.packet_research.receipts import receipt_history
from test_receipt_capture import Client, NOW
from test_receipt_history import fixture, rehash


class Clock(datetime):
    @classmethod
    def now(cls, tz):
        return NOW.astimezone(tz)


def run_command(client, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(capture, "__file__", str(tmp_path / "a/b/capture.py"))
    monkeypatch.setattr(capture, "PaperClient", lambda: client)
    monkeypatch.setattr(capture, "datetime", Clock)
    monkeypatch.setattr(sys, "argv", ["cash_cow.packet_research.capture"])
    code = capture.main()
    output = capsys.readouterr()
    assert not output.err
    return code, json.loads(output.out), list(tmp_path.rglob("*.json"))


@pytest.mark.parametrize("field,value", [
    ("open", "09:00"), ("open", "09:31"), ("open", "09:30:01"),
    ("close", "15:59:59"), ("close", "16:00:00.0000001"), ("close", "16:01"),
])
def test_bad_schedule_never_requests_bars(field, value, tmp_path, monkeypatch, capsys):
    client = Client(close="15:30")
    client.calendar_payload[0][field] = value
    assert run_command(client, tmp_path, monkeypatch, capsys) == (
        2, {"status": "capture_failed", "execution_enabled": False}, []
    )
    assert client.calls == ["clock", ("calendar", "2026-11-10")]


@pytest.mark.parametrize("field,value", [
    ("bars", {"SPY": False}), ("bars", {"SPY": None}), ("bars", {"SPY": {}}),
    ("next_page_token", False), ("next_page_token", ""), ("next_page_token", 0),
])
def test_malformed_response_is_not_sparse_or_complete(field, value, tmp_path, monkeypatch, capsys):
    client = Client()
    client.bars_payload[field] = value
    assert run_command(client, tmp_path, monkeypatch, capsys) == (
        2, {"status": "capture_failed", "execution_enabled": False}, []
    )
    assert len(client.calls) == 3


@pytest.mark.parametrize("mapping", [{}, {"SPY": []}])
def test_sparse_data_remains_visible(mapping, tmp_path, monkeypatch, capsys):
    client = Client(close="13:00:00")
    client.bars_payload = {"bars": mapping}
    code, result, paths = run_command(client, tmp_path, monkeypatch, capsys)
    assert code == 0 and result["status"] == "incomplete_bars"
    assert len(paths) == 1 and json.loads(paths[0].read_bytes())["bar_count"] == 0


@pytest.mark.parametrize("part", ["calendar", "bars"])
def test_replay_rejects_same_ambiguities_even_with_valid_hash(part):
    record, context = fixture()
    if part == "calendar":
        record[part]["payload"][0]["close"] = "15:59:59"
    else:
        record[part]["payload"]["next_page_token"] = 0
    rehash(record, part)
    with pytest.raises(ValueError):
        receipt_history(record, context)


@pytest.mark.parametrize("wall_us,elapsed,valid", [
    (0, 0, True),
    (60_000_000, 60, True),
    (60_000_001, 60, False),
    (60_000_000, 60.00000000000001, False),
    (2_220_000, 1.22, True),
    (1_220_000, 2.22, True),
    (2_220_001, 1.22, False),
    (1_219_999, 2.22, False),
    (2_000_000, 0.9999999999999999, False),
    (1_000_000, True, False),
])
def test_capture_and_replay_agree_on_read_timing(
    wall_us, elapsed, valid, tmp_path, monkeypatch, capsys
):
    delta = timedelta(microseconds=wall_us)
    client = Client()
    wall = iter([NOW - delta] + [NOW] * 6)
    ticks = iter([0] + [elapsed] * 5)
    original = capture.capture
    monkeypatch.setattr(capture, "capture", lambda c: original(c, wall.__next__, ticks.__next__))
    code, result, paths = run_command(client, tmp_path, monkeypatch, capsys)
    if valid:
        assert code == 0 and result["status"] == "captured" and len(paths) == 1
    else:
        assert code == 2 and result["status"] == "capture_failed" and not paths
        assert client.calls == ["clock"]

    # Replay an independently built receipt even when capture rejected the read.
    record, context = fixture()
    clock = record["clock"]
    end = datetime.fromisoformat(clock["received_at"])
    clock.update(request_started_at=(end - delta).isoformat(), elapsed_seconds=elapsed)
    if valid:
        assert receipt_history(record, context)["receipt_timing"] == "recorded_response_received_before_cutoff"
    else:
        with pytest.raises(ValueError, match="invalid_receipt_timing"):
            receipt_history(record, context)


def test_boolean_monotonic_start_cannot_be_subtracted_as_zero():
    ticks = iter([False, 0])
    with pytest.raises(ValueError):
        capture.timed_read(lambda: {}, lambda: NOW, ticks.__next__)
