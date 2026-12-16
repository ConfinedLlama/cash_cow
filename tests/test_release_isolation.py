"""Future observations can change audit evidence, never the earlier model input."""

import json
import subprocess
import sys

import pytest

from cash_cow.packet_research import packet, packet_v3
from cash_cow.packet_research.history import digest
from test_packet_history import inputs
from test_packet_releases import release
from test_packet_replay_v3 import archive
from test_release_evidence import fixture


def replay(root, *, supplied):
    cmd = [sys.executable, "-m", "cash_cow.packet_research.replay_v3",
           "--directory", str(root), "--captures", str(root / "captures")]
    if supplied:
        cmd += ["--releases", str(root / "records.json"), "--evidence", str(root / "manifest.json")]
    result = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=20)
    return json.loads(result.stdout)


def test_future_observation_cannot_change_replay_packet_hashes(tmp_path):
    archive(tmp_path)
    original = replay(tmp_path, supplied=False)
    rows, manifest = fixture(tmp_path)
    rows[0]["first_observed_at"] = "2026-11-12T15:06:00Z"
    manifest["reviews"][0]["record_sha256"] = digest(rows[0])
    (tmp_path / "records.json").write_text(json.dumps(rows))
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    extended = replay(tmp_path, supplied=True)
    assert extended["release_availability"]["excluded_not_yet_observed"] == 1
    assert original["input_hashes_sha256"] != extended["input_hashes_sha256"]
    assert original["packet_manifest_sha256"] == extended["packet_manifest_sha256"]


@pytest.mark.parametrize("version", [2, 3])
def test_future_release_cannot_push_earlier_packet_over_byte_limit(tmp_path, version):
    if version == 2:
        snapshot, context = inputs()
        build = packet.build_packet
        rows, kwargs = [release()], {}
    else:
        snapshot, context = archive(tmp_path)
        build = packet_v3.build_packet
        rows, manifest = fixture(tmp_path)
        rows[0]["first_observed_at"] = "2026-11-12T15:06:00Z"
        manifest["reviews"][0]["record_sha256"] = digest(rows[0])
        kwargs = dict(evidence=manifest, evidence_directory=tmp_path)

    # Crossing from zero to ten excluded rows once added a byte to the packet.
    rows = [dict(rows[0], period=f"2026-{month:02d}") for month in range(1, 11)]
    if version == 3:
        manifest["reviews"] = [dict(manifest["reviews"][0], record_sha256=digest(row)) for row in rows]
    context["news"] = ""
    arm = "history_and_releases"
    context["news"] = "x" * (20000 - build(context, snapshot, [], arm)["packet_bytes"])
    original = build(context, snapshot, [], arm)
    extended = build(context, snapshot, rows, arm, **kwargs)
    assert original["packet_bytes"] == extended["packet_bytes"] == 20000
    assert original["packet"] == extended["packet"]
    assert original["packet_sha256"] == extended["packet_sha256"]
    assert original["source_sha256"] != extended["source_sha256"]
    assert extended["release_audit"]["excluded_not_yet_observed"] == 10
    assert "excluded_not_yet_observed" not in extended["packet"]["official_releases"]
