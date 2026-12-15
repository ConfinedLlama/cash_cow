"""Exercise the manual command using only synthetic data and temporary output."""
from datetime import datetime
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
