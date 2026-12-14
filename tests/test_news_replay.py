"""Offline replay under a test-specific manifest, with synthetic timestamps."""
from dataclasses import replace
from datetime import timedelta
import json

import pytest

from cash_cow.packet_research import news_replay as replay
from test_news_selection import item, NOW
from test_packet_news_audit import story, packet


def test_exact_delay_boundaries_and_revision_fallback():
    rows = [item(1, 5), item(2, 1), item(3, 0)]
    earlier = replace(rows[0], digest='c'*64, received_at=NOW-timedelta(seconds=60))
    report = replay.compare(rows+[earlier], [(NOW, ['1', '2', '3'])])
    assert report['saved_vs_zero'] == {'membership_changes': 0, 'order_only_changes': 1, 'lost_ids': 0}
    data = report['delay_seconds_vs_zero']
    assert all(counts['ordered_comparisons'] == 9 for counts in data.values())
    assert data['0']['ordered_packet_changes'] == 0
    assert data['1']['lost_ids'] == 1 and data['1']['unfilled_slots'] == 6
    assert data['5']['lost_ids'] == 2 and data['5']['changed_revisions'] == 0
    assert data['15']['changed_revisions'] == data['60']['changed_revisions'] == 1
    assert data['120']['lost_ids'] == 3 and data['120']['unfilled_slots'] == 8
    assert data['300']['changed_revisions'] == 0


def test_empty_cutoffs_stay_in_denominator_and_have_no_poll_age():
    report = replay.compare([item(1, 0)], [(NOW-timedelta(seconds=1), [])])
    assert report['newest_poll_age_seconds'] == {'observations': 0}
    assert report['delay_seconds_vs_zero']['0']['unfilled_slots'] == 8


def test_invalid_permutation_result_stops_study(monkeypatch):
    monkeypatch.setattr(replay, '_alternatives', lambda rows: [[]])
    with pytest.raises(ValueError, match='not_reproducible'):
        replay.compare([item(1)], [(NOW, ['1'])])


def test_synthetic_archive_and_drift_are_sanitized(tmp_path, monkeypatch, capsys):
    packet(tmp_path, [story(tmp_path, i) for i in range(8)])
    folder = tmp_path/'ai_decisions'
    raw = (folder/'fixture.json').read_bytes()
    for i in range(43):
        (folder/f'{i}.json').write_bytes(raw)
    monkeypatch.setattr(replay, 'DIRECTORY', tmp_path)
    assert replay.main() == 2
    assert json.loads(capsys.readouterr().out)['status'] == 'review_required'
    monkeypatch.setattr(replay, 'MANIFEST', replay.archive.audit(tmp_path)['manifest_sha256'])
    assert replay.main() == 0
    output = capsys.readouterr().out
    assert 'private' not in output and str(tmp_path) not in output
    report = json.loads(output)
    assert report['collector_gap_packets'] == report['packets'] == 44
    assert report['delay_seconds_vs_zero']['0']['ordered_comparisons'] == 396
    assert report['newest_poll_age_seconds']['median'] == 0
    original = replay.compare
    def mutate(*args):
        result = original(*args)
        (folder/'1.json').write_bytes(raw+b' ')
        return result
    monkeypatch.setattr(replay, 'compare', mutate)
    assert replay.main() == 2
    assert json.loads(capsys.readouterr().out)['status'] == 'review_required'
