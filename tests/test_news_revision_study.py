"""Synthetic delayed observations and exact vendor update boundaries."""
from datetime import timedelta
import hashlib
import json
import sys

import pytest

from cash_cow.paper import news_revision_study as study
from test_packet_news_audit import NOW, packet, story


def setup_packet(root, cited=None):
    packet(root, [story(root, 7, minutes=1)])
    path = root / 'ai_decisions/fixture.json'
    record = json.loads(path.read_bytes())
    record['proposal'] = {'news_ids': ['7'] if cited is None else cited}
    path.write_text(json.dumps(record))
    return path


def later(root, text, provider_time):
    meta = dict(id=7, headline=text, source='private outlet',
                created_at=(NOW - timedelta(minutes=120)).isoformat(), updated_at=provider_time)
    digest = hashlib.sha256(json.dumps(meta, sort_keys=True).encode()).hexdigest()
    path = root / 'news' / f'{digest}.json'
    path.write_text(json.dumps(dict(metadata=meta, sha256=digest,
                                    first_observed_at=(NOW + timedelta(minutes=1)).isoformat())))
    return path


def run(root, monkeypatch, capsys, expected=0):
    monkeypatch.setattr(sys, 'argv', ['news_revision_study', '--directory', str(root)])
    assert study.main() == expected
    out = capsys.readouterr()
    assert not out.err and 'private' not in out.out and str(root) not in out.out
    return json.loads(out.out)


@pytest.mark.parametrize('updated,after', [
    ('2024-05-06T13:59:59Z', 0), ('2024-05-06T14:00:00Z', 0),
    ('2024-05-06T14:00:00.000000001Z', 1),
])
def test_provider_clock_is_independent_of_later_observation(tmp_path, monkeypatch, capsys, updated, after):
    path = setup_packet(tmp_path)
    (path.parent / 'second.json').write_bytes(path.read_bytes())
    later(tmp_path, 'private change', updated)
    counts = run(tmp_path, monkeypatch, capsys)['counts']
    assert counts['appearances'] == counts['later_appearances'] == counts['later_cited'] == 2
    assert counts['articles'] == counts['later_articles'] == counts['multi_revision_articles'] == 1
    assert counts['later_packets'] == counts['later_in_gap_packets'] == counts['changed_headline'] == 2
    assert counts['changed_source'] == counts['changed_published_at'] == counts['latest_ties'] == 0
    assert counts['provider_update_after_cutoff'] == 2 * after


def test_no_tiebreak_and_no_change_to_existing_packets(tmp_path):
    setup_packet(tmp_path, [])
    assert study.compare(tmp_path)['counts']['later_appearances'] == 0
    later(tmp_path, 'private change', NOW.isoformat())
    later(tmp_path, 'private alternative', NOW.isoformat())
    before = {p: p.read_bytes() for p in tmp_path.rglob('*.json')}
    counts = study.compare(tmp_path)['counts']
    assert counts['latest_ties'] == counts['later_appearances'] == 1
    assert counts['later_cited'] == counts['changed_headline'] == counts['changed_first_observed_at'] == 0
    assert before == {p: p.read_bytes() for p in tmp_path.rglob('*.json')}


@pytest.mark.parametrize('defect', ['unknown_citation', 'invalid_packet', 'changed_during_join', 'late_change'])
def test_cli_returns_no_counts_for_unverifiable_inputs(tmp_path, monkeypatch, capsys, defect):
    path = setup_packet(tmp_path, ['private'] if defect == 'unknown_citation' else [])
    if defect == 'invalid_packet':
        path.write_text(path.read_text().replace('private headline', 'changed'))
    if defect == 'changed_during_join':
        original = study.read
        monkeypatch.setattr(study, 'read', lambda p: original(p) + b' ')
    if defect == 'late_change':
        measure = study._measure

        def change(*args):
            result = measure(*args)
            path.write_bytes(path.read_bytes() + b' ')
            return result

        monkeypatch.setattr(study, '_measure', change)
    assert run(tmp_path, monkeypatch, capsys, 2) == {'status': 'unverifiable_revision_comparison'}
