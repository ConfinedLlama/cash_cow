"""Synthetic local receipts; no release collection or observed trading results."""
from copy import deepcopy
from datetime import timedelta
import hashlib
import json
import subprocess
import sys

import pytest

from cash_cow.packet_research.release_plan import build_plan
from cash_cow.packet_research.release_availability import evaluate
from cash_cow.paper.client import timestamp
from test_release_plan import roster_fixture

AS_OF = '2026-04-01T00:00:00Z'


def fixture(folder):
    roster = roster_fixture()
    plan = build_plan(roster, AS_OF)
    return roster, {'schema':'release_receipts_v1', 'roster_sha256':plan['roster_sha256'],
                    'records':[], 'schedule_changes':[]}


def receipt(folder, roster, key, body=b'Synthetic release, not a real BLS page', delay=1):
    plan = build_plan(roster, AS_OF)
    attempt = next(a for a in plan['attempts'] if a['attempt_id']==key)
    unit = next(u for u in roster['units'] if f'{u["family"]}_{u["reference_month"]}'==attempt['unit_id'])
    sha = hashlib.sha256(body).hexdigest()
    (folder/'bodies').mkdir(exist_ok=True)
    (folder/'bodies'/f'{sha}.bin').write_bytes(body)
    started = timestamp(attempt['scheduled_at'])
    completed=started+timedelta(seconds=delay)
    return {'attempt_id':key, 'started_at':started.isoformat(), 'completed_at':completed.isoformat(),
            'monotonic_seconds':delay, 'outcome':'response', 'http_status':200,
            'received_url':attempt['url'], 'body_size':len(body), 'body_sha256':sha,
            'identity_review':{'family':unit['family'],'reference_month':unit['reference_month'],
                               'scheduled_at':unit['scheduled_at'],
                               'reviewed_at':(completed+timedelta(seconds=600)).isoformat()}}


def cli(folder, roster, receipts, as_of=AS_OF, mutation=None, *, raw_duration=None):
    (folder/'roster.json').write_text(json.dumps(roster))
    payload = json.dumps(receipts)
    if raw_duration is not None:
        # Insert the original JSON number without first rounding it to float.
        assert payload.count('"DURATION"') == 1
        payload = payload.replace('"DURATION"', raw_duration)
    (folder/'receipts.json').write_text(payload)
    script = """import socket,sys
from pathlib import Path
from cash_cow.packet_research import release_availability as m
def forbidden(*a,**k): raise AssertionError('network forbidden')
socket.socket.connect=forbidden
socket.create_connection=forbidden
"""
    if mutation:
        script += """original=m.evaluate
def changed(*a,**k):
    result=original(*a,**k)
    Path(sys.argv[2]).write_text('{}')
    return result
m.evaluate=changed
"""
    script += 'raise SystemExit(m.main())'
    return subprocess.run([sys.executable,'-c',script,'--roster',str(folder/'roster.json'),
                           '--receipts',str(folder/'receipts.json'),'--as-of',as_of],
                          capture_output=True,text=True,timeout=20)


def test_cli_missing_attempts_remain_in_fixed_denominator(tmp_path):
    roster, receipts=fixture(tmp_path)
    result=cli(tmp_path,roster,receipts)
    assert result.returncode==0, result.stderr
    report=json.loads(result.stdout)
    assert report['planned_attempts']==128
    for route in report['routes'].values():
        assert route['outcomes']=={'missing':64} and route['attempted']==0
        assert all(v=={'available':0,'denominator':8} for v in route['availability_by_deadline_seconds'].values())
    assert all(u['archive']['first_matching_delay_seconds'] is None for u in report['units'])


def test_cli_distinguishes_restrictions_from_transport_and_unknown_slots(tmp_path):
    roster, receipts = fixture(tmp_path)
    early = receipt(tmp_path, roster, 'cpi_2026-01:archive:0')
    early['started_at'] = (timestamp(early['started_at'])-timedelta(seconds=1)).isoformat()
    skipped = receipt(tmp_path, roster, 'cpi_2026-01:archive:60')
    timeout = receipt(tmp_path, roster, 'cpi_2026-01:archive:300')
    for row in (early, skipped, timeout):
        row.update(outcome='timeout' if row is timeout else 'access_restricted',
                   http_status=None, received_url=None, body_size=0, body_sha256=None, identity_review=None)
    limited = receipt(tmp_path, roster, 'cpi_2026-01:archive:900')
    limited.update(http_status=429, identity_review=None)
    receipts['records'] = [early, skipped, timeout, limited]
    result = cli(tmp_path, roster, receipts)
    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary['schema'] == 'release_availability_v1.1'
    route = summary['routes']['archive']
    assert route['recorded_slots'] == 4
    assert route['attempted'] == route['restricted_skips'] == 2
    assert route['unrecorded_slots'] == 60
    assert route['outcomes'] == {'missing': 60, 'missed_slot_started_early_or_late': 1,
                                 'access_restricted': 1, 'timeout': 1, 'http_error': 1}
    assert summary['routes']['rolling']['restricted_skips'] == 0
    for r in summary['routes'].values():
        assert r['attempted']+r['restricted_skips']+r['unrecorded_slots'] == r['planned']
        assert all(v == {'available': 0, 'denominator': 8}
                   for v in r['availability_by_deadline_seconds'].values())


@pytest.mark.parametrize('wall,monotonic,expected', [
    (2.22, 1.22, 'valid_matching'),
    (1.22, 2.22, 'valid_matching'),
    (2, 0.9999999999999999, 'timing_unverified'),
    (10, 9, 'valid_matching'),
    (9, 10, 'valid_matching'),
    (10.000001, 10, 'timing_unverified'),
    (10, 10.000001, 'timing_unverified'),
])
def test_cli_both_clocks_must_fit_request_timeout(tmp_path, wall, monotonic, expected):
    roster, receipts = fixture(tmp_path)
    record = receipt(tmp_path, roster, 'cpi_2026-01:archive:0', delay=wall)
    record['monotonic_seconds'] = monotonic
    receipts['records'] = [record]
    result = cli(tmp_path, roster, receipts)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    archive = report['routes']['archive']
    assert archive['outcomes'] == {expected: 1, 'missing': 63}
    available = int(expected == 'valid_matching')
    assert all(row == {'available': available, 'denominator': 8}
               for row in archive['availability_by_deadline_seconds'].values())
    unit = next(row for row in report['units'] if row['unit_id'] == 'cpi_2026-01')
    assert unit['archive']['first_matching_delay_seconds'] == (wall if available else None)


@pytest.mark.parametrize('wall,token,expected', [
    (10, '10.00000000000000000000000000000000001', 'timing_unverified'),
    (1, '2.00000000000000000000000000000000001', 'timing_unverified'),
    (2, '0.99999999999999999999999999999999999', 'timing_unverified'),
    (10, '1.00000000000000000000000000000000000e1', 'valid_matching'),
    (0, '-1e-400', 'review_required'),
    (0, '1e99999999999999999999999999', 'review_required'),
])
def test_cli_preserves_original_clock_digits(tmp_path, wall, token, expected):
    roster, receipts = fixture(tmp_path)
    record = receipt(tmp_path, roster, 'cpi_2026-01:archive:0', delay=wall)
    record['monotonic_seconds'] = 'DURATION'
    receipts['records'] = [record]
    result = cli(tmp_path, roster, receipts, raw_duration=token)
    assert not result.stderr and token not in result.stdout
    report = json.loads(result.stdout)
    if expected == 'review_required':
        assert result.returncode == 2
        assert report == {'status': expected, 'issues': ['invalid_release_availability_evidence']}
        return
    assert result.returncode == 0
    route = report['routes']['archive']
    assert route['outcomes'] == {'missing': 63, expected: 1}
    assert all(r == {'available': int(expected == 'valid_matching'), 'denominator': 8}
               for r in route['availability_by_deadline_seconds'].values())


def test_cli_uses_completion_deadlines_and_preserves_changes_and_clusters(tmp_path):
    roster, receipts=fixture(tmp_path)
    receipts['records']=[receipt(tmp_path,roster,'cpi_2026-01:archive:60'),
                         receipt(tmp_path,roster,'cpi_2026-01:archive:300',body=b'changed synthetic document'),
                         receipt(tmp_path,roster,'cpi_2026-01:rolling:0')]
    receipts['schedule_changes']=[{'unit_id':'cpi_2026-01','observed_at':'2026-02-01T00:00:00Z','kind':'rescheduled'}]
    result=cli(tmp_path,roster,receipts)
    assert result.returncode==0,result.stderr
    report=json.loads(result.stdout)
    archive=report['routes']['archive']
    assert archive['availability_by_deadline_seconds']['60']=={'available':0,'denominator':8}
    assert archive['availability_by_deadline_seconds']['300']=={'available':1,'denominator':8}
    row=next(u for u in report['units'] if u['unit_id']=='cpi_2026-01')
    assert row['archive']['first_matching_delay_seconds']==61
    assert row['archive']['candidate_body_changes']==1
    assert row['archive']['confirmed_value_revisions'] is None
    assert row['route_disagreement_by_deadline_seconds']==[60]
    assert row['schedule_change']['kind']=='rescheduled' and report['schedule_changed_units']==1
    assert len(report['release_time_clusters'])==6


@pytest.mark.parametrize('case,expected', [
    ('old_edition','identity_rejected'), ('unreviewed','identity_unreviewed'),
    ('clock_jump','timing_unverified'), ('timeout_duration','timing_unverified'),
    ('early','missed_slot_started_early_or_late'), ('late','missed_slot_started_early_or_late'),
    ('premature','premature_matching_document'), ('redirect','redirect'),
    ('rate_limit','http_error'), ('timeout','timeout'), ('changed_url','unexpected_route'),
])
def test_cli_exclusions_never_become_available(tmp_path,case,expected):
    roster, receipts=fixture(tmp_path)
    key='cpi_2026-01:archive:-60' if case=='premature' else 'cpi_2026-01:archive:0'
    record=receipt(tmp_path,roster,key)
    if case=='old_edition':
        record['identity_review']['reference_month']='2025-12'
    elif case=='unreviewed':
        record['identity_review']=None
    elif case=='clock_jump':
        record['monotonic_seconds']=5
    elif case=='timeout_duration':
        record=receipt(tmp_path,roster,key,delay=11)
    elif case in ('early','late'):
        shift=-1 if case=='early' else 11
        for k in ('started_at','completed_at'):
            record[k]=(timestamp(record[k])+timedelta(seconds=shift)).isoformat()
    elif case=='redirect':
        record['http_status']=302
    elif case=='rate_limit':
        record['http_status']=429
    elif case=='timeout':
        record.update(outcome='timeout',http_status=None,received_url=None,body_size=0,body_sha256=None,identity_review=None)
    elif case=='changed_url':
        record['received_url']='https://example.invalid/PRIVATE_TEXT'
    receipts['records']=[record]
    result=cli(tmp_path,roster,receipts)
    assert result.returncode==0,result.stderr
    report=json.loads(result.stdout)
    assert report['routes']['archive']['outcomes']=={expected:1,'missing':63}
    assert report['routes']['archive']['availability_by_deadline_seconds']['172800']['available']==0
    assert 'PRIVATE_TEXT' not in result.stdout


@pytest.mark.parametrize('case', ['duplicate','body_change','unbound_roster','future_receipt','bad_review','incomplete_window','duplicate_change','manifest_race','nonfinite','missing_body'])
def test_cli_invalid_evidence_is_sanitized(tmp_path,case):
    roster,receipts=fixture(tmp_path)
    r=receipt(tmp_path,roster,'cpi_2026-01:archive:0')
    receipts['records']=[r]
    cutoff=AS_OF
    if case=='duplicate':
        receipts['records'].append(deepcopy(r))
    elif case=='body_change':
        (tmp_path/'bodies'/f'{r["body_sha256"]}.bin').write_bytes(b'PRIVATE_TEXT')
    elif case=='unbound_roster':
        receipts['roster_sha256']='f'*64
    elif case=='future_receipt':
        r['completed_at']='2027-01-01T00:00:00Z'
    elif case=='bad_review':
        r['identity_review']['reviewed_at']=r['started_at']
    elif case=='incomplete_window':
        cutoff='2026-03-14T12:30:19Z'
    elif case=='duplicate_change':
        c={'unit_id':'cpi_2026-01','observed_at':'2026-02-01T00:00:00Z','kind':'cancelled'}
        receipts['schedule_changes']=[c,c]
    elif case=='nonfinite':
        r['monotonic_seconds']=float('inf')
    elif case=='missing_body':
        (tmp_path/'bodies'/f'{r["body_sha256"]}.bin').unlink()
    result=cli(tmp_path,roster,receipts,cutoff,mutation=case=='manifest_race')
    assert result.returncode==2 and not result.stderr
    assert json.loads(result.stdout)=={'status':'review_required','issues':['invalid_release_availability_evidence']}
    assert 'PRIVATE_TEXT' not in result.stdout


def test_body_change_during_audit_is_rejected_and_sources_not_repaired(tmp_path,monkeypatch):
    import cash_cow.packet_research.release_availability as module
    roster,receipts=fixture(tmp_path)
    r=receipt(tmp_path,roster,'cpi_2026-01:archive:0')
    receipts['records']=[r]
    original=module.body_digest
    def change_after_first_read(path):
        result=original(path)
        path.write_bytes(b'changed source')
        return result
    monkeypatch.setattr(module,'body_digest',change_after_first_read)
    with pytest.raises(ValueError):
        evaluate(roster,receipts,tmp_path,AS_OF)


def test_cli_same_body_cannot_claim_two_release_identities(tmp_path):
    roster,receipts=fixture(tmp_path)
    receipts['records']=[receipt(tmp_path,roster,'cpi_2026-01:archive:0'),
                        receipt(tmp_path,roster,'cpi_2026-02:archive:0')]
    result=cli(tmp_path,roster,receipts)
    assert result.returncode==2 and not result.stderr
    assert json.loads(result.stdout)['issues']==['invalid_release_availability_evidence']


def test_cli_return_to_old_body_counts_second_observed_change(tmp_path):
    roster,receipts=fixture(tmp_path)
    receipts['records']=[receipt(tmp_path,roster,'cpi_2026-01:archive:0',body=b'A'),
                        receipt(tmp_path,roster,'cpi_2026-01:archive:60',body=b'B'),
                        receipt(tmp_path,roster,'cpi_2026-01:archive:300',body=b'A')]
    result=cli(tmp_path,roster,receipts)
    assert result.returncode==0,result.stderr
    row=next(u for u in json.loads(result.stdout)['units'] if u['unit_id']=='cpi_2026-01')
    assert row['archive']['candidate_body_changes']==2
    assert row['archive']['distinct_matching_bodies']==2
