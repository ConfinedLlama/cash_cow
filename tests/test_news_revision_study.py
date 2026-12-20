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


def test_ages_keep_repeated_appearances_and_gap_subset_distinct(tmp_path, monkeypatch, capsys):
    path = setup_packet(tmp_path)
    later(tmp_path, 'private change', NOW.isoformat())
    second = json.loads(path.read_bytes())
    second['context']['news_health']['coverage_gap'] = False
    second['proposal']['news_ids'] = []
    (path.parent / 'second.json').write_text(json.dumps(second))
    stats = run(tmp_path, monkeypatch, capsys)['freshness']
    all_rows = dict(appearances=2, articles=1, packets=2, cited=1)
    for name in ['all', 'observed', 'updated', 'observed_older_publication', 'updated_older_publication']:
        assert stats['all_packets'][name] == all_rows
        assert stats['gap_packets'][name] == dict(appearances=1, articles=1, packets=1, cited=1)
    for name in ['published', 'observed_older_update', 'older_on_all_clocks']:
        assert not any(stats['all_packets'][name].values())


@pytest.mark.parametrize('instant,fresh', [
    ('13:44:59.999999999', 0), ('13:45:00', 1), ('13:45:00.000000001', 1),
])
def test_age_boundary_includes_exact_cutoff_minus_fifteen(tmp_path, monkeypatch, capsys, instant, fresh):
    path = setup_packet(tmp_path)
    original, = (tmp_path / 'news').glob('*.json')
    record = json.loads(original.read_bytes())
    clock = '2024-05-06T' + instant + 'Z'
    record['metadata'].update(created_at=clock, updated_at=clock)
    digest = hashlib.sha256(json.dumps(record['metadata'], sort_keys=True).encode()).hexdigest()
    record['sha256'] = digest
    renamed = original.with_name(digest + '.json')
    original.rename(renamed)
    renamed.write_text(json.dumps(record))
    row = study.revision(renamed, record, NOW)[2]
    saved = json.loads(path.read_bytes())
    saved['context']['news'] = [row]
    path.write_text(json.dumps(saved))
    stats = run(tmp_path, monkeypatch, capsys)['freshness']['all_packets']
    assert stats['published']['cited'] == stats['updated']['cited'] == fresh
    assert stats['observed_older_update']['cited'] == 1 - fresh
    assert stats['observed']['cited'] == 1


def test_poll_start_boundary_and_old_packet(tmp_path):
    packet(tmp_path, [story(tmp_path, 1, minutes=15), story(tmp_path, 2, minutes=16)])
    path = tmp_path / 'ai_decisions/fixture.json'
    saved = json.loads(path.read_bytes())
    saved['proposal'] = {'news_ids': ['2']}
    path.write_text(json.dumps(saved))
    values = study.compare(tmp_path)['freshness']['all_packets']
    assert values['observed']['appearances'] == values['older_on_all_clocks']['cited'] == 1
    assert values['all'] == dict(appearances=2, articles=2, packets=1, cited=1)


def test_refuse_two_raw_revisions_with_identical_display(tmp_path, monkeypatch, capsys):
    setup_packet(tmp_path)
    original, = (tmp_path / 'news').glob('*.json')
    record = json.loads(original.read_bytes())
    record['metadata']['created_at'] = '2024-05-06T12:00:00.000000001Z'
    digest = hashlib.sha256(json.dumps(record['metadata'], sort_keys=True).encode()).hexdigest()
    record['sha256'] = digest
    original.with_name(digest + '.json').write_text(json.dumps(record))
    assert run(tmp_path, monkeypatch, capsys, 2) == {'status': 'unverifiable_revision_comparison'}
