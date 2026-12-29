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


def test_citation_bounds_match_every_small_feasible_tie_ordering():
    from itertools import combinations

    for pool in range(1, 12):
        for slots in range(1, min(8, pool) + 1):
            for cited in range(slots + 1):
                other = 8 - slots
                chosen = set(range(cited))
                kept = [chosen.intersection(ids) for ids in combinations(range(pool), slots)]
                expected = (len(set.intersection(*kept)), min(map(len, kept)), max(map(len, kept)))
                assert study.retention_bounds(other, cited, pool, slots) == tuple(other + v for v in expected)
    with pytest.raises(ValueError):
        study.retention_bounds(1, 3, 2, 1)


@pytest.mark.parametrize('pool,lower,fixed', [(6, 4, 4), (7, 3, 1), (12, 1, 1)])
def test_cli_measures_tie_bounds_per_distinct_cited_article(tmp_path, monkeypatch, capsys, pool, lower, fixed):
    recent = [story(tmp_path, key, minutes=1) for key in (1, 2)]
    tied = [story(tmp_path, key, minutes=2) for key in range(3, 3 + pool)]
    story(tmp_path, 55, minutes=2, age=241)  # Outside the publication window.
    story(tmp_path, 56, minutes=-1)  # Later observation.
    story(tmp_path, 1, minutes=2)  # Superseded ID cannot pad the tie.
    packet(tmp_path, recent + tied[:6])
    path = tmp_path / 'ai_decisions/fixture.json'
    data = json.loads(path.read_bytes())
    data['proposal'] = {'news_ids': ['1', '1', '3', '4', '5']}
    path.write_text(json.dumps(data))
    result = run(tmp_path, monkeypatch, capsys)['citation_bounds']
    stats = result['all_packets']
    assert stats == result['gap_packets']
    assert stats['individually_guaranteed'] == fixed
    assert stats['individually_replaceable'] == 4 - fixed
    assert stats['minimum_retained'] == lower
    assert stats['maximum_retained'] == stats['saved'] == 4
    assert stats['packets_losing_some'] == int(lower < 4)
    assert stats['packets_losing_all'] == 0


def test_citation_can_be_lost_only_at_a_contested_boundary(tmp_path, monkeypatch, capsys):
    rows = [story(tmp_path, i) for i in range(9)]
    packet(tmp_path, rows[:8])
    path = tmp_path / 'ai_decisions/fixture.json'
    data = json.loads(path.read_bytes())
    data['proposal'] = {'news_ids': ['1']}
    data['context']['news_health']['coverage_gap'] = False
    path.write_text(json.dumps(data))
    bounds = run(tmp_path, monkeypatch, capsys)['citation_bounds']
    assert bounds['all_packets']['packets_losing_all'] == 1
    assert bounds['all_packets']['minimum_retained'] == 0
    assert not any(bounds['gap_packets'].values())


def test_cli_reuse_distinguishes_revision_changes_from_id_changes(tmp_path, monkeypatch, capsys):
    old = story(tmp_path, 1, minutes=2)
    revised = story(tmp_path, 1, minutes=-1, text='private revision')
    others = [story(tmp_path, key, minutes=-2) for key in range(2, 10)]
    latest = story(tmp_path, 1, minutes=-3, text='private second revision')
    for i, items in enumerate(([old], [revised], others, [latest] + others[:7])):
        packet(tmp_path, items)
        path = tmp_path / 'ai_decisions/fixture.json'
        record = json.loads(path.read_bytes())
        record['context']['as_of'] = (NOW + timedelta(minutes=i)).isoformat()
        record['context']['news_health']['coverage_gap'] = i == 3
        record['proposal'] = {'news_ids': ['1', '1'] if i != 2 else []}
        path.with_name(f'{4-i}.json').write_text(json.dumps(record))
        path.unlink()
    result = run(tmp_path, monkeypatch, capsys)['reuse']
    assert result['status'] == 'measured'
    all_rows, gap = result['all_packets'], result['gap_packets']
    assert all_rows['packets'] == 4 and gap['packets'] == 1
    assert all_rows['first_packets'] == all_rows['identical_sets'] == all_rows['disjoint_sets'] == 1
    assert all_rows['partial_overlap'] == gap['partial_overlap'] == 1
    assert all_rows['appearances'] == dict(first=9, immediate_same=7, immediate_changed=1,
                                           return_same=0, return_changed=1)
    assert all_rows['cited'] == dict(first=1, immediate_same=0, immediate_changed=1,
                                     return_same=0, return_changed=1)
    assert gap['cited']['return_changed'] == gap['appearances']['return_changed'] == 1
    assert gap['appearances']['immediate_same'] == 7


def test_cli_does_not_order_equal_instants_by_filename(tmp_path, monkeypatch, capsys):
    path = setup_packet(tmp_path)
    second = json.loads(path.read_bytes())
    second['context']['as_of'] = '2024-05-06T10:00:00-04:00'
    path.with_name('other.json').write_text(json.dumps(second))
    result = run(tmp_path, monkeypatch, capsys)
    assert result['reuse'] == {'status': 'unavailable_tied_cutoffs'}
    assert result['counts']['appearances'] == 2


def test_reuse_resets_on_new_york_midnight_and_keeps_empty_packets():
    def row(at, *keys):
        return dict(context=dict(as_of=at, news=[dict(id=k) for k in keys],
                                 news_health=dict(coverage_gap=False)), proposal=dict(news_ids=[]))

    result = study._reuse([
        row('2024-05-06T23:58:00Z', '7'), row('2024-05-07T00:00:00Z'),
        row('2024-05-07T03:59:59Z', '7'), row('2024-05-07T04:00:00Z', '7'),
    ])['all_packets']
    assert result['first_packets'] == result['empty_pairs'] == 2
    assert result['appearances']['first'] == 2
    assert result['appearances']['return_same'] == 1
    assert result['disjoint_sets'] == result['identical_sets'] == 0


@pytest.mark.parametrize('newer,tied,lower,upper', [
    (8, 0, 0, 0),    # The eight newest publications were observed in a previous poll.
    (0, 8, 0, 8),    # Sixteen equal publication clocks.
    (2, 3, 3, 6),    # Six slots, only three tied alternatives outside the saved set.
    (0, 0, 8, 8),
])
def test_publication_overlap_cli(tmp_path, monkeypatch, capsys, newer, tied, lower, upper):
    saved = [story(tmp_path, i, minutes=1, age=240) for i in range(8)]
    for i in range(newer + tied):
        story(tmp_path, i+10, minutes=5, age=30 if i < newer else 240)
    story(tmp_path, 50, minutes=-1, age=10)  # Excluded by observation time.
    story(tmp_path, 51, minutes=5, age=241)
    packet(tmp_path, saved)
    path = tmp_path / 'ai_decisions/fixture.json'
    record = json.loads(path.read_bytes())
    record['proposal'] = {'news_ids': []}
    path.write_text(json.dumps(record))
    result = run(tmp_path, monkeypatch, capsys)['publication_overlap']
    assert result['all_packets'] == result['gap_packets'] == dict(
        packets=1, ambiguous_packets=0, measured_slots=8, minimum_overlap=lower, maximum_overlap=upper,
        always_disjoint=int(upper == 0), possibly_disjoint=int(lower == 0), overlap_depends_on_tie=int(lower != upper))
    assert result['no_gap_flag']['packets'] == 0


def test_publication_precision_and_ambiguous_latest_revisions():
    # Publication differs by one nanosecond at the cutoff for eighth place.
    published = NOW - timedelta(minutes=5)
    older = NOW - timedelta(minutes=2)
    base = (older, None, {}, (published, 0))
    archive = {i: [base] for i in range(9)}
    archive[8] = [(older, None, {}, (published, 1))]
    selected = set(range(8))
    assert study._publication_bounds(archive, NOW, selected) == (7, 7)
    archive[8].append(base)
    record = {'context': {'news': [{'id': i} for i in selected], 'as_of': NOW.isoformat(),
                          'news_health': {'coverage_gap': False}}}
    group = study.publication_overlap(archive, [record])['no_gap_flag']
    assert group['ambiguous_packets'] == 1 and group['measured_slots'] == 0
    assert group['always_disjoint'] == group['possibly_disjoint'] == 0
    archive[8].append((NOW, None, {}, (published - timedelta(seconds=1), 0)))
    assert study._publication_bounds(archive, NOW, selected) == (8, 8)
