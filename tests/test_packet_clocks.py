"""The offline input boundary must never truncate later evidence into eligibility."""

import json
import subprocess
import sys

import pytest

from cash_cow.packet_research.capture import save_capture
from cash_cow.packet_research.history import digest
from cash_cow.packet_research.packet_v3 import build_packet
from test_receipt_capture import Client, run
from test_receipt_history import fixture, rehash
from test_release_evidence import fixture as release_fixture


def test_v3_cli_cannot_credit_a_receipt_one_nanosecond_after_cutoff(tmp_path):
    record, context = fixture()
    (tmp_path / "ai_decisions").mkdir()
    (tmp_path / "ai_decisions" / "a.json").write_text(json.dumps(
        {"status": "completed", "context": context}
    ))
    record["bars"]["received_at"] = "2026-11-12T15:05:01.000000001Z"
    record["bars"]["elapsed_seconds"] = 1
    save_capture(record, tmp_path / "captures")
    result = subprocess.run([
        sys.executable, "-m", "cash_cow.packet_research.replay_v3",
        "--directory", str(tmp_path), "--captures", str(tmp_path / "captures")
    ], text=True, capture_output=True, timeout=15)
    assert result.returncode == 2 and not result.stderr
    report = json.loads(result.stdout)
    assert report["arms"]["baseline"]["assembled"] == 1
    assert report["arms"]["history"]["assembled"] == 0
    assert report["arms"]["history_and_releases"]["assembled"] == 0


@pytest.mark.parametrize("field", ["first_observed_at", "reviewed_at", "vintage_at"])
def test_release_cannot_cross_an_observation_or_review_boundary(tmp_path, field):
    record, context = fixture()
    rows, manifest = release_fixture(tmp_path)
    if field == "first_observed_at":
        rows[0][field] = "2026-11-12T15:05:01.000000001Z"
    elif field == "reviewed_at":
        manifest["reviews"][0][field] = "2026-11-11T08:00:02.000000001Z"
    else:
        rows[0][field] = "2026-11-11T08:00:00.000000001Z"
    manifest["reviews"][0]["record_sha256"] = digest(rows[0])
    with pytest.raises(ValueError):
        build_packet(context, record, rows, "history_and_releases",
                     evidence=manifest, evidence_directory=tmp_path)


@pytest.mark.parametrize("place", ["request", "bar", "feature", "cutoff", "receipt"])
def test_price_inputs_reject_instants_that_would_be_silently_rounded(place):
    record, context = fixture()
    if place == "request":
        record["request_params"]["end"] = "2026-11-12T15:04:59.999999999Z"
    elif place == "bar":
        record["bars"]["payload"]["bars"]["SPY"][0]["t"] = "2026-11-12T14:30:00.000000001Z"
        rehash(record, "bars")
    elif place == "feature":
        context["features"]["bar"] = "2026-11-12T15:04:00.000000001Z"
    elif place == "cutoff":
        context["as_of"] = "2026-11-12T15:05:01.000000001Z"
    else:
        record["calendar"]["received_at"] = "2026-11-12T15:05:00.000000001Z"
    with pytest.raises(ValueError):
        build_packet(context, record, [], "history")


def test_exact_padding_and_offset_at_cutoff_still_pass():
    record, context = fixture()
    record["bars"]["received_at"] = "2026-11-12T10:05:01.000000000-05:00"
    record["bars"]["elapsed_seconds"] = 1
    assert build_packet(context, record, [], "history")["packet"]["price_history"]


def test_no_archiving_a_subminute_bar_as_minute_aligned():
    client = Client()
    client.bars_payload["bars"]["SPY"][0]["t"] = "2026-11-10T14:30:00.000000001Z"
    with pytest.raises(ValueError):
        run(client)


@pytest.mark.parametrize("instant,valid", [
    ("15:00:09.999999999Z", True), ("15:00:10.000000000Z", True),
    ("15:00:10.000000001Z", False), ("14:59:49.999999999Z", False),
    ("09:59:50.000000001-05:00", True),
])
def test_broker_clock_preserves_nanoseconds_at_skew_limit(instant, valid):
    client = Client()
    client.clock_payload["timestamp"] = "2026-11-10T" + instant
    if valid:
        assert run(client)["status"] == "captured"
    else:
        with pytest.raises(ValueError):
            run(client)
        assert client.calls == ["clock"]
