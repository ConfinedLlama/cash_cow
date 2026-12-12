"""Synthetic release rosters, not verified BLS publication schedules."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import subprocess
import sys
from zoneinfo import ZoneInfo

import pytest

from cash_cow.packet_research.release_plan import build_plan


def roster_fixture():
    sources = [{'month': f'2026-{m:02}',
                'url': f'https://www.bls.gov/schedule/2026/{m:02}_sched_list.htm',
                'sha256': hashlib.sha256(str(m).encode()).hexdigest(),
                'received_at': '2026-01-01T00:00:00Z', 'reviewed_at': '2026-01-01T00:01:00Z'}
               for m in (2, 3)]
    units = []
    for m in (2, 3):
        for family in ('cpi', 'empsit', 'ppi', 'realer'):
            day = {'cpi': 10, 'empsit': 6, 'ppi': 12, 'realer': 10}[family]
            local = datetime(2026, m, day, 8, 30, tzinfo=ZoneInfo('America/New_York'))
            units.append({'family': family, 'reference_month': f'2026-{m-1:02}',
                          'scheduled_at': local.astimezone(timezone.utc).isoformat(),
                          'eastern_at': local.isoformat(),
                          'archive_url': f'https://www.bls.gov/news.release/archives/{family}_{m:02}{day:02}2026.htm',
                          'rolling_url': f'https://www.bls.gov/news.release/{family}.nr0.htm',
                          'schedule_sha256': sources[m-2]['sha256']})
    return {'schema': 'release_roster_v1', 'protocol_id': 'release_capture_protocol_v1',
            'protocol_sha256': 'a'*64, 'code_sha256': 'b'*64,
            'frozen_at': '2026-01-01T01:00:00Z', 'prospective_start': '2026-01-02T00:00:00Z',
            'schedule_sources': sources, 'units': units}


def run_cli(tmp_path, roster):
    path = tmp_path/'roster.json'; path.write_text(json.dumps(roster))
    # End-user CLI, including parsing and exit status; network is forbidden.
    script = """import socket,sys
def forbidden(*a, **k): raise AssertionError('network forbidden')
socket.socket.connect = forbidden
socket.create_connection = forbidden
from cash_cow.packet_research.release_plan import main
raise SystemExit(main())
"""
    return subprocess.run([sys.executable, '-c', script, '--roster', str(path),
                           '--as-of', '2026-04-01T00:00:00Z'], capture_output=True, text=True)


def test_offline_cli_enumerates_fixed_attempts_and_dst(tmp_path):
    roster = roster_fixture(); before = deepcopy(roster)
    result = run_cli(tmp_path, roster); assert result.returncode == 0, result.stderr
    plan = json.loads(result.stdout)
    assert plan['planned_attempts'] == len(plan['attempts']) == 128
    assert len({a['attempt_id'] for a in plan['attempts']}) == 128
    assert len(plan['release_time_clusters']) == 6
    assert list(plan['release_time_clusters'].values()).count(2) == 2
    assert plan['schedule_recheck_requests'] == 4
    assert next(a for a in plan['attempts'] if a['attempt_id']=='cpi_2026-02:archive:0')['scheduled_at']=='2026-03-10T12:30:00+00:00'
    assert roster == before


@pytest.mark.parametrize('case', ['missing', 'duplicate', 'wrong_route', 'redirect_host', 'nonconsecutive',
                                  'bad_eastern', 'late_freeze', 'future_reference', 'review_after_freeze',
                                  'source_hash', 'third_schedule', 'unused_month', 'bad_digest', 'unknown_field'])
def test_roster_cli_rejects_unfrozen_or_mismatched_inputs(tmp_path, case):
    r = roster_fixture(); u = r['units'][0]
    if case=='missing':r['units'].pop()
    elif case=='duplicate':r['units'][1] = deepcopy(u)
    elif case=='wrong_route':u['archive_url']=u['rolling_url']
    elif case=='redirect_host':u['rolling_url']='https://example.invalid/PRIVATE_MARKER'
    elif case=='nonconsecutive':r['units'][4]['reference_month']='2025-12'
    elif case=='bad_eastern':u['eastern_at']=u['eastern_at'].replace('-05:00','-04:00')
    elif case=='late_freeze':r['frozen_at']='2026-02-06T13:29:00Z'; r['prospective_start']='2026-02-06T13:29:01Z'
    elif case=='future_reference':u['reference_month']='2026-02'
    elif case=='review_after_freeze':r['schedule_sources'][0]['reviewed_at']='2026-01-01T01:00:01Z'
    elif case=='source_hash':u['schedule_sha256']='f'*64
    elif case=='third_schedule':r['schedule_sources'].append(deepcopy(r['schedule_sources'][0]))
    elif case=='unused_month':r['schedule_sources'][0]['month']='2026-04'
    elif case=='bad_digest':r['code_sha256']='PRIVATE_MARKER'
    elif case=='unknown_field':r['activate']=True
    result=run_cli(tmp_path,r)
    assert result.returncode==2 and not result.stderr
    assert json.loads(result.stdout)=={'status':'review_required','issues':['invalid_release_roster']}
    assert 'PRIVATE_MARKER' not in result.stdout


def test_duplicate_json_keys_are_rejected(tmp_path):
    from cash_cow.packet_research.release_plan import read_json
    path=tmp_path/'duplicate.json';path.write_text('{"units": [], "units": []}')
    with pytest.raises(ValueError,match='duplicate_json_key'):read_json(path)


def test_frozen_before_observation_and_start_before_first_slot():
    r=roster_fixture();r['prospective_start']='2026-02-06T13:29:30Z'
    with pytest.raises(ValueError):build_plan(r,'2026-04-01T00:00:00Z')
    with pytest.raises(ValueError):build_plan(roster_fixture(),'2026-01-01T00:00:00Z')
