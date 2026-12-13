"""Synthetic local news and packets only."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import subprocess
import sys

import pytest

from cash_cow.paper import packet_news_audit as module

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
    context = dict(as_of=NOW.isoformat(), news=rows, news_health={'coverage_gap': True})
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
