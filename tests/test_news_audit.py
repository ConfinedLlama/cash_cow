from datetime import datetime, timedelta, timezone
import hashlib
import json
import sys

import pytest

from cash_cow.paper import news_audit
from cash_cow.paper.news_audit import audit_news

NOW=datetime(2026,11,5,8,tzinfo=timezone.utc)


def revision(folder, observed=NOW, updated=None, headline='private headline'):
    m={'id':'private-id','headline':headline,'created_at':(NOW-timedelta(hours=1)).isoformat(),
       'updated_at':(updated or NOW).isoformat()}
    digest=hashlib.sha256(json.dumps(m,sort_keys=True).encode()).hexdigest()
    p=folder/(digest+'.json')
    p.write_text(json.dumps({'first_observed_at':observed.isoformat(),'metadata':m,'sha256':digest}))
    return p


def test_revision_cutoff_prevents_future_revision_leakage(tmp_path):
    revision(tmp_path)
    revision(tmp_path,NOW+timedelta(minutes=1),NOW+timedelta(minutes=1),'future private headline')
    old = audit_news(tmp_path, NOW)
    new = audit_news(tmp_path, NOW + timedelta(minutes=2))
    assert old['valid_revisions']==1 and old['excluded_observed_after_cutoff']==1
    assert new['valid_revisions']==2 and new['articles_with_multiple_revisions']==1
    assert 'private' not in json.dumps(new)


def test_content_tampering_is_detected_without_repair(tmp_path):
    p = revision(tmp_path)
    r = json.loads(p.read_text())
    r['metadata']['headline'] = 'changed'
    p.write_text(json.dumps(r))
    before = p.read_bytes()
    result = audit_news(tmp_path, NOW)
    assert result['errors']['revision_hash_mismatch']==1
    assert p.read_bytes()==before


def test_backdated_observation_is_rejected(tmp_path):
    revision(tmp_path,observed=NOW-timedelta(seconds=1))
    assert audit_news(tmp_path,NOW)['errors']['invalid_causal_timestamps']==1


def test_bad_json_and_missing_archive_are_not_silent_success(tmp_path):
    (tmp_path/'broken.json').write_text('{')
    assert audit_news(tmp_path,NOW)['errors']['unreadable_or_invalid_record']==1
    assert audit_news(tmp_path/'absent',NOW)['errors']['missing_archive']==1


@pytest.mark.parametrize('change', ['replace', 'add', 'delete', 'backdate_excluded', 'status'])
def test_cli_rechecks_revision_snapshot(tmp_path, monkeypatch, capsys, change):
    folder = tmp_path / 'data/telemetry/paper_ai_v1/news'
    folder.mkdir(parents=True)
    target = revision(folder)
    if change == 'backdate_excluded':
        target = revision(folder, observed=NOW + timedelta(seconds=1), headline='later private')
    original_read = news_audit.read
    mutated = False

    def concurrent_read(path):
        nonlocal mutated
        raw = original_read(path)
        if path == target and not mutated:
            mutated = True
            if change == 'delete':
                path.unlink()
            elif change == 'add':
                revision(folder, headline='another private')
            elif change == 'status':
                (folder / 'status.json').write_text('private collector status')
            else:
                # The first observation is outside the metadata digest.
                record = json.loads(raw)
                when = NOW if change == 'backdate_excluded' else NOW + timedelta(seconds=1)
                record['first_observed_at'] = when.isoformat()
                path.write_text(json.dumps(record))
        return raw

    monkeypatch.setattr(news_audit, '__file__', str(tmp_path / 'cash_cow/paper/news_audit.py'))
    monkeypatch.setattr(news_audit, 'read', concurrent_read)
    monkeypatch.setattr(sys, 'argv', ['news_audit', '--as-of', NOW.isoformat()])
    with pytest.raises(SystemExit) as exit_info:
        news_audit.main()
    output = capsys.readouterr()
    assert mutated and not output.err
    assert 'private' not in output.out and str(tmp_path) not in output.out
    report = json.loads(output.out)
    if change == 'status':
        assert exit_info.value.code == 0
        assert report['status'] == 'integrity_checks_passed'
        assert report['manifest_sha256'] == audit_news(folder, NOW)['manifest_sha256']
    else:
        assert exit_info.value.code == 2
        assert report['status'] == 'review_required'
        assert report['errors'] == {'changed_or_unreadable_archive': 1}
        assert report['manifest_sha256'] is None


@pytest.mark.parametrize('failure', ['permission', 'late_addition'])
def test_verification_pass_must_finish_on_the_same_revision_set(tmp_path, monkeypatch, failure):
    revision(tmp_path)
    original_read = news_audit.read
    reads = 0

    def verify(path):
        nonlocal reads
        reads += 1
        if reads == 2:
            if failure == 'permission':
                raise PermissionError('private path')
            revision(tmp_path, headline='late arrival')
        return original_read(path)

    monkeypatch.setattr(news_audit, 'read', verify)
    report = audit_news(tmp_path, NOW)
    assert report['errors'] == {'changed_or_unreadable_archive': 1}
    assert report['manifest_sha256'] is None
    assert 'private' not in json.dumps(report)
