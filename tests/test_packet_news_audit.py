"""Synthetic local news and packets only."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import subprocess
import sys

import pytest

from cash_cow.paper import packet_news_audit as module
from cash_cow.paper.news_audit import audit_news

NOW = datetime(2024, 5, 6, 14, tzinfo=timezone.utc)


def story(root, key, minutes=0, age=120, text='private headline'):
    first = (NOW - timedelta(minutes=minutes)).isoformat()
    published = (NOW - timedelta(minutes=age)).isoformat()
    meta = dict(id=key, headline=text, source='private outlet', created_at=published,
                updated_at=first)
    digest = sha256(json.dumps(meta, sort_keys=True).encode()).hexdigest()
    path = root/'news'/f'{digest}.json'
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(dict(metadata=meta, sha256=digest, first_observed_at=first)))
    return dict(id=str(key), headline=text[:350], source=meta['source'], published_at=published,
                updated_at=first, first_observed_at=first)


def packet(root, rows):
    path = root/'ai_decisions'/'fixture.json'
    path.parent.mkdir(exist_ok=True)
    context = dict(as_of=NOW.isoformat(), news=rows,
                   news_health={'fresh': True, 'coverage_gap': True, 'truncated': False})
    path.write_text(json.dumps(dict(context=context)))


def cli(root, expected):
    result = subprocess.run([sys.executable, '-m', 'cash_cow.paper.packet_news_audit',
                             '--directory', str(root)], capture_output=True, text=True, timeout=15)
    assert result.returncode == expected and not result.stderr
    assert 'private' not in result.stdout and str(root) not in result.stdout
    return json.loads(result.stdout)


def test_reconstructs_projection_and_excludes_later_corrections(tmp_path):
    old = story(tmp_path, 42, minutes=2, age=240, text='x'*400)
    story(tmp_path, 42, minutes=-1, age=240, text='future correction')
    story(tmp_path, 43, age=241)
    packet(tmp_path, [story(tmp_path, 44), old])
    report = cli(tmp_path, 0)
    assert report['counts']['matched_items'] == report['distinct_matched_articles'] == 2
    assert report['counts']['packets_flagging_coverage_gaps'] == 1


@pytest.mark.parametrize('case,issue', [
    ('prior', 'latest_observed_revision_mismatch'),
    ('text', 'latest_observed_revision_mismatch'),
    ('missing', 'wrong_packet_size'),
    ('duplicate', 'duplicate_article_in_packet'),
    ('order', 'outside_newest_eight_or_out_of_order'),
    ('future', 'no_eligible_article'),
])
def test_rejects_unreconstructable_items(tmp_path, case, issue):
    old = story(tmp_path, 7, minutes=3)
    recent = story(tmp_path, 7, minutes=2, text='corrected')
    other = story(tmp_path, 8)
    rows = [other, recent]
    if case == 'prior':
        rows[1] = old
    elif case == 'text':
        rows[1]['headline'] = 'private fiction'
    elif case == 'missing':
        rows.pop()
    elif case == 'duplicate':
        rows[1] = other
    elif case == 'order':
        rows.reverse()
    elif case == 'future':
        rows[1] = story(tmp_path, 9, minutes=-1)
    packet(tmp_path, rows)
    # Swapping two different timestamps puts both positions out of order.
    assert cli(tmp_path, 2)['errors'][issue] == (2 if case == 'order' else 1)


@pytest.mark.parametrize('newer,tied,replaceable', [(3, 7, 2), (0, 16, 8), (2, 6, 0)])
def test_cutoff_ties_bound_distinct_replacements(tmp_path, newer, tied, replaceable):
    top = [story(tmp_path, i) for i in range(newer)]
    pool = [story(tmp_path, 100+i, minutes=1) for i in range(tied)]
    packet(tmp_path, top + list(reversed(pool))[:8-newer])
    counts = cli(tmp_path, 0)['counts']
    assert counts['replaceable_slots'] == replaceable
    assert counts['fully_replaceable_packets'] == int(replaceable == 8)
    assert counts['packets_with_boundary_ties'] == int(replaceable > 0)
    if newer:
        packet(tmp_path, pool[:8])
        assert cli(tmp_path, 2)['errors']['outside_newest_eight_or_out_of_order'] > 0


def test_archive_digest_and_concurrent_membership_are_checked(tmp_path, monkeypatch):
    packet(tmp_path, [story(tmp_path, 1)])
    original = module.inspect_packet

    def add_story(*args):
        original(*args)
        story(tmp_path, 2)

    monkeypatch.setattr(module, 'inspect_packet', add_story)
    with pytest.raises(ValueError, match='changed_evidence'):
        module.audit(tmp_path)
    next((tmp_path/'news').glob('*.json')).write_text('private corrupt data')
    assert cli(tmp_path, 2)['errors'] == {'invalid_or_changed_evidence': 1}


@pytest.mark.parametrize('case', ['observed', 'nested', 'packet', 'symlink', 'oversize', 'nan'])
def test_ambiguous_or_unsafe_records_cannot_pass_an_offline_audit(tmp_path, case):
    packet(tmp_path, [story(tmp_path, 1)])
    folder = tmp_path/'news'
    path = next(folder.glob('*.json'))
    if case == 'packet':
        path = tmp_path/'ai_decisions'/'fixture.json'
        path.write_text('{"context": {},' + path.read_text()[1:])
    elif case == 'nested':
        path.write_text(path.read_text().replace('{"id":', '{"id": "private", "id":'))
    elif case == 'observed':
        path.write_text('{"first_observed_at":"2099-01-01T00:00:00Z",' + path.read_text()[1:])
    elif case == 'symlink':
        external = tmp_path/'external'
        path.rename(external)
        path.symlink_to(external)
    elif case == 'oversize':
        path.write_text(path.read_text()+' '*1_000_000)
    else:
        path.write_text('{"extra":NaN,' + path.read_text()[1:])
    before = path.read_bytes()
    assert cli(tmp_path, 2)['errors'] == {'invalid_or_changed_evidence': 1}
    if case != 'packet':
        summary = audit_news(folder, NOW)
        assert summary['errors']['unreadable_or_invalid_record'] == 1
        assert summary['valid_revisions'] == 0 and 'private' not in json.dumps(summary)
    assert path.read_bytes() == before


@pytest.mark.parametrize('identity', [True, [], '   '])
def test_ambiguous_article_identifiers_are_rejected_by_both_readers(tmp_path, identity):
    packet(tmp_path, [story(tmp_path, identity)])
    assert cli(tmp_path, 2)['errors'] == {'invalid_or_changed_evidence': 1}
    assert audit_news(tmp_path/'news', NOW)['errors']['missing_article_id'] == 1


@pytest.mark.parametrize('case', ['future_update', 'reversed', 'inexact_local', 'too_precise', 'ok'])
def test_provider_nanoseconds_checked_before_projecting_the_saved_news(tmp_path, case):
    row = story(tmp_path, 17)
    folder = tmp_path/'news'
    path = next(folder.glob('*.json'))
    record = json.loads(path.read_bytes())
    meta = record['metadata']
    if case == 'future_update':
        meta['updated_at'] = '2024-05-06T14:00:00.000000001Z'
    elif case == 'inexact_local':
        record['first_observed_at'] = '2024-05-06T14:00:00.000000001Z'
    elif case == 'too_precise':
        meta['created_at'] = '2024-05-06T12:00:00.0000000001Z'
    else:
        meta['created_at'] = '2024-05-06T08:00:00.000000002-04:00'
        meta['updated_at'] = '2024-05-06T12:00:00.000000001Z' if case == 'reversed' else (
            '2024-05-06T12:00:00.000000003Z')
        row['updated_at'] = row['published_at']
    digest = sha256(json.dumps(meta, sort_keys=True).encode()).hexdigest()
    record['sha256'] = digest
    path.unlink()
    (folder/f'{digest}.json').write_text(json.dumps(record))
    packet(tmp_path, [row])
    summary = audit_news(folder, NOW)
    if case == 'ok':
        assert cli(tmp_path, 0)['counts']['matched_items'] == 1
        assert summary['max_revision_observation_delay_seconds'] == 7200 - 3e-9
    else:
        assert cli(tmp_path, 2)['errors'] == {'invalid_or_changed_evidence': 1}
        assert summary['valid_revisions'] == 0


def test_packet_time_must_be_exactly_representable(tmp_path):
    packet(tmp_path, [story(tmp_path, 1)])
    path = tmp_path/'ai_decisions'/'fixture.json'
    record = json.loads(path.read_bytes())
    record['context']['as_of'] = '2024-05-06T14:00:00.000000001Z'
    path.write_text(json.dumps(record))
    assert cli(tmp_path, 2)['errors'] == {'invalid_or_changed_evidence': 1}


@pytest.mark.parametrize('field,bad', [
    ('fresh', False), ('fresh', 1), ('fresh', 'omit'),
    ('coverage_gap', 'true'), ('coverage_gap', 1), ('coverage_gap', None), ('coverage_gap', 'omit'),
    ('truncated', 'false'), ('truncated', 1), ('truncated', 'omit'),
])
def test_packet_must_pass_original_freshness_gate_with_explicit_flags(tmp_path, field, bad):
    packet(tmp_path, [story(tmp_path, 1)])
    path = tmp_path/'ai_decisions'/'fixture.json'
    record = json.loads(path.read_bytes())
    health = record['context']['news_health']
    if bad == 'omit':
        del health[field]
    else:
        health[field] = bad
    path.write_text(json.dumps(record))
    before = path.read_bytes()
    report = cli(tmp_path, 2)
    assert report['status'] == 'review_required' and 'counts' not in report
    assert path.read_bytes() == before


def test_recent_poll_can_still_report_gaps_and_truncation_independently(tmp_path):
    packet(tmp_path, [story(tmp_path, 1)])
    path = tmp_path/'ai_decisions'/'fixture.json'
    record = json.loads(path.read_bytes())
    for index, (gap, truncated) in enumerate([(True, True), (False, True), (False, True), (False, False)]):
        record['context']['news_health'].update(coverage_gap=gap, truncated=truncated)
        path.with_name(f'other{index}.json').write_text(json.dumps(record))
    report = cli(tmp_path, 0)
    assert report['packets'] == report['counts']['matched_items'] == 5
    assert report['counts']['packets_flagging_coverage_gaps'] == 2
    assert report['counts']['packets_flagging_truncation'] == 3


def test_selection_compares_visible_article_sets_without_counting_revisions_twice(tmp_path):
    # Ten eligible identities, one replaced revision, a late correction and two ineligible articles.
    pool = [story(tmp_path, 1000000+i, minutes=5, age=240) for i in range(10)]
    latest = story(tmp_path, 1000000, minutes=2, age=240, text='private update')
    story(tmp_path, 1000000, minutes=-1, age=240, text='private late revision')
    story(tmp_path, 2000000, minutes=-1)
    story(tmp_path, 3000000, minutes=5, age=241)
    packet(tmp_path, [latest, *pool[1:8]])
    path = tmp_path/'ai_decisions'/'fixture.json'
    other = json.loads(path.read_bytes())
    other['context']['news_health']['coverage_gap'] = False
    other['context']['news'] = [latest, *pool[2:9]]
    path.with_name('other.json').write_text(json.dumps(other))
    result = cli(tmp_path, 0)
    totals = result['selection']['all']
    assert totals == dict(packets=2, packets_over_capacity=2, eligible_pairs=20, selected_pairs=16,
                          selected_fraction=0.8, distinct_eligible=10, distinct_selected=9,
                          distinct_never_selected=1)
    for key in ['gap_flagged', 'no_gap_flag']:
        assert result['selection'][key]['distinct_never_selected'] == 2
    assert '1000000' not in json.dumps(result['selection'])
    packet(tmp_path, pool[:8])
    assert 'selection' not in cli(tmp_path, 2)


@pytest.mark.parametrize('size', [0, 3, 8])
def test_selection_empty_or_unsaturated_pool(tmp_path, size):
    story(tmp_path, 999, age=241)
    packet(tmp_path, [story(tmp_path, i) for i in range(size)])
    result = cli(tmp_path, 0)['selection']
    totals = result['all']
    assert totals['selected_pairs'] == totals['eligible_pairs'] == size
    assert totals['packets_over_capacity'] == totals['distinct_never_selected'] == 0
    assert totals['selected_fraction'] == (1 if size else None)
    assert result['no_gap_flag']['selected_fraction'] is None
