"""Synthetic exchange schedules and events, not trading evidence."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys

import pytest

from cash_cow.paper.attendance import audit

NOW = datetime(2026, 11, 7, 12, tzinfo=timezone.utc)
CALENDAR = {'source': 'Alpaca GET /v2/calendar', 'start': '2026-11-04', 'end': '2026-11-09',
            'fetched_at': NOW.isoformat(), 'sessions': [
                {'date': day, 'open': '09:30', 'close': '16:00'}
                for day in ('2026-11-04', '2026-11-05', '2026-11-06', '2026-11-09')]}


def fixture(folder):
    opened = NOW.replace(day=4, hour=14, minute=30)
    closed = opened+timedelta(hours=6, minutes=30)
    session = {'open': opened.isoformat(), 'close': closed.isoformat(), 'closed': True,
               'partial_attendance': False, 'blocked': None}
    state = {'last_event': {'at': NOW.isoformat(), 'kind': 'market_closed'},
             'orders': {}, 'sessions': {'2026-11-04': session}}
    (folder/'state.json').write_text(json.dumps(state))
    (folder/'news').mkdir()
    (folder/'news/status.json').write_text(json.dumps({'last_success': NOW.isoformat()}))
    events = [{'at': (opened+timedelta(minutes=i)).isoformat(), 'kind': 'warmup'} for i in range(391)]
    (folder/'events.jsonl').write_text('\n'.join(json.dumps(e) for e in events))
    return state


def test_missing_days_remain_in_denominator_and_future_is_not_zero_return(tmp_path):
    fixture(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    result = audit(tmp_path, CALENDAR, '2026-11-04', 4, NOW)
    assert result['elapsed_sessions'] == 3
    assert result['counts'] == {'no_local_attendance_issue': 1, 'missing': 2, 'scheduled': 1}
    assert result['planned_sessions'] == 4
    assert all('return' not in row for row in result['sessions'])
    assert before == {p: p.read_bytes() for p in before}


@pytest.mark.parametrize('change,reason', [
    ({'blocked': 'monitoring_gap'}, 'blocked'),
    ({'partial_attendance': True}, 'partial_attendance'),
    ({'closed': False}, 'close_not_recorded'),
    ({'close': '2026-11-04T20:00:00+00:00'}, 'calendar_interval_mismatch'),
    ({'close': '2026-11-04T21:00:00.0000001Z'}, 'invalid_local_session'),
    ({'blocked': 0}, 'invalid_local_session'),
    ({'blocked': ''}, 'invalid_local_session'),
    ({'blocked': '  '}, 'invalid_local_session'),
    ({'blocked': False}, 'invalid_local_session'),
    ({'unresolved_at_close': 0}, 'invalid_local_session'),
    ({'first_seen': '2026-11-04T14:29:59.999999Z'}, 'invalid_local_session'),
    ({'first_seen': '2026-11-04T21:00:00Z', 'partial_attendance': True}, 'invalid_local_session'),
    ({'monitoring_gap_detected_at': '2026-11-04T15:00:00Z'}, 'invalid_local_session'),
    ({'blocked': 'monitoring_gap', 'monitoring_gap_detected_at': '2026-11-04T21:00:00Z'},
     'invalid_local_session'),
    ({'first_seen': '2026-11-04T14:31:00.000001Z'}, 'invalid_local_session'),
    ({'closed_recorded_at': '2026-11-04T20:59:59Z'}, 'invalid_local_session'),
    ({'closed_recorded_at': '2026-11-07T12:00:00.000001Z'}, 'invalid_local_session'),
])
def test_recorded_sessions_do_not_imply_complete_attendance(tmp_path, change, reason):
    state = fixture(tmp_path)
    state['sessions']['2026-11-04'].update(change)
    (tmp_path/'state.json').write_text(json.dumps(state))
    result = audit(tmp_path, CALENDAR, '2026-11-04', 4, NOW)
    assert result['sessions'][0]['status'] == 'incomplete'
    assert reason in result['sessions'][0]['reasons']
    if reason in ('invalid_local_session', 'calendar_interval_mismatch'):
        assert result['sessions'][0]['event_coverage'] is None


@pytest.mark.parametrize('key', ['blocked', 'partial_attendance'])
def test_absent_closed_session_flags_do_not_imply_unblocked_full_attendance(tmp_path, key):
    state = fixture(tmp_path)
    del state['sessions']['2026-11-04'][key]
    (tmp_path/'state.json').write_text(json.dumps(state))
    row = audit(tmp_path, CALENDAR, '2026-11-04', 1, NOW)['sessions'][0]
    assert row['status'] == 'incomplete'
    assert row['reasons'] == ['invalid_local_session']


def test_valid_partial_session_retains_its_measured_gaps_and_reasons(tmp_path):
    state = fixture(tmp_path)
    state['sessions']['2026-11-04'].update(
        first_seen='2026-11-04T14:31:00.000001Z', partial_attendance=True,
        blocked='monitoring_gap', monitoring_gap_detected_at='2026-11-04T14:40:00Z',
        closed_recorded_at=NOW.isoformat())
    (tmp_path/'state.json').write_text(json.dumps(state))
    events = tmp_path/'events.jsonl'
    events.write_text('\n'.join(events.read_text().splitlines()[10:]))
    row = audit(tmp_path, CALENDAR, '2026-11-04', 1, NOW)['sessions'][0]
    assert row['status'] == 'incomplete'
    assert row['reasons'] == ['blocked', 'partial_attendance', 'event_gaps']
    assert row['event_coverage']['opening_gap_seconds'] == 600


def test_corrupt_event_evidence_never_passes_attendance(tmp_path):
    fixture(tmp_path)
    with (tmp_path/'events.jsonl').open('a') as f:
        f.write('\nprivate-corrupt-record')
    result = audit(tmp_path, CALENDAR, '2026-11-04', 4, NOW)
    assert result['counts'] == {'unverifiable': 3, 'scheduled': 1}
    assert 'private-' not in json.dumps(result)


def test_calendar_duplicates_and_short_horizon_are_rejected(tmp_path):
    fixture(tmp_path)
    with pytest.raises(ValueError, match='Calendar snapshot'):
        audit(tmp_path, CALENDAR, '2026-11-04', 20, NOW)
    bad = dict(CALENDAR, sessions=CALENDAR['sessions']+[CALENDAR['sessions'][-1]])
    with pytest.raises(ValueError, match='Calendar snapshot'):
        audit(tmp_path, bad, '2026-11-04', 4, NOW)


@pytest.mark.parametrize('opened,closed', [
    ('09:31', '16:00'), ('09:30:00', '16:00'), ('09:30', '13:00:00'),
    ('09:30', '16:00:00.0000001'), ('09:30', '16:00-05:00'), ('09:30', '15:59'),
])
def test_calendar_requires_exact_exchange_clock_labels(tmp_path, opened, closed):
    calendar = dict(CALENDAR, sessions=[dict(CALENDAR['sessions'][0], open=opened, close=closed)])
    with pytest.raises(ValueError, match='Calendar snapshot'):
        audit(tmp_path, calendar, '2026-11-04', 1, NOW)


def test_in_progress_session_is_not_a_completed_sample(tmp_path):
    fixture(tmp_path)
    now = NOW.replace(day=4, hour=15)
    calendar = dict(CALENDAR, fetched_at=now.isoformat())
    result = audit(tmp_path, calendar, '2026-11-04', 4, now)
    assert result['elapsed_sessions'] == 0
    assert result['counts'] == {'in_progress': 1, 'scheduled': 3}


def test_unreadable_state_is_unknown_not_missing_or_flat(tmp_path):
    result = audit(tmp_path, CALENDAR, '2026-11-04', 4, NOW)
    assert result['counts']['unverifiable'] == 3
    with pytest.raises(ValueError, match='timezone'):
        audit(tmp_path, CALENDAR, '2026-11-04', 4, NOW.replace(tzinfo=None))


def test_exchange_short_session_uses_its_actual_close(tmp_path):
    state = fixture(tmp_path)
    state['sessions']['2026-11-04']['close'] = '2026-11-04T18:00:00+00:00'
    (tmp_path/'state.json').write_text(json.dumps(state))
    calendar = dict(CALENDAR, sessions=[dict(CALENDAR['sessions'][0], close='13:00')]+CALENDAR['sessions'][1:])
    result = audit(tmp_path, calendar, '2026-11-04', 4, NOW)
    assert result['sessions'][0]['status'] == 'no_local_attendance_issue'


def test_state_change_between_reads_invalidates_completed_evidence(tmp_path, monkeypatch):
    import cash_cow.paper.attendance as module
    fixture(tmp_path)
    original = module.health_audit
    def changed(*args):
        result = original(*args)
        result['source_sha256']['state.json'] = 'different-snapshot'
        return result
    monkeypatch.setattr(module, 'health_audit', changed)
    result = audit(tmp_path, CALENDAR, '2026-11-04', 4, NOW)
    assert result['counts']['unverifiable'] == 3
    assert 'state_changed_during_audit' in result['issues']


# Run the real CLI against synthetic disk records. Only root/clock and a
# deterministic competing write differ; network use is prohibited.
CLI = r"""
from datetime import datetime, timezone
from pathlib import Path
import socket, sys
from cash_cow.paper import attendance as module
root, race = Path(sys.argv[1]), sys.argv[2]
module.__file__ = str(root/'cash_cow/paper/attendance.py')
class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        instant = datetime(2026, 11, 7, 12, tzinfo=timezone.utc)
        return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)
module.datetime = Clock
def no_network(*args, **kwargs):
    raise AssertionError('Attendance audit attempted network access')
socket.socket = no_network
original = module.health_audit
def health(*args, **kwargs):
    result = original(*args, **kwargs)
    directory = root/'data/telemetry/paper_ai_v1'
    if race == 'events': (directory/'events.jsonl').write_text('')
    elif race == 'removed_events': (directory/'events.jsonl').unlink()
    return result
module.health_audit = health
original_timestamp = module.timestamp
def timestamp(value):
    result = original_timestamp(value)
    if value == '2026-11-04T14:30:00+00:00' and race.startswith('late_'):
        path = root/'data/telemetry/paper_ai_v1'/('state.json' if race == 'late_state' else 'events.jsonl')
        path.write_bytes(path.read_bytes()+b'\n')
    return result
module.timestamp = timestamp
sys.argv = ['attendance', '--calendar', str(root/'calendar.json'),
            '--start', '2026-11-04', '--sessions', sys.argv[3]]
module.main()
"""


def run_cli(root, race, sessions=4):
    return subprocess.run([sys.executable, '-c', CLI, str(root), race, str(sessions)],
                          cwd=Path(__file__).resolve().parents[1], capture_output=True,
                          text=True, timeout=15)


@pytest.mark.parametrize('target,original,corrupt,issue', [
    ('calendar.json', '"close":', '"close":"private-clock","close":',
     'invalid_or_unreadable_calendar_or_arguments'),
    ('calendar.json', '12:00:00+00:00', '12:00:00.0000001Z',
     'invalid_or_unreadable_calendar_or_arguments'),
    ('state.json', '"blocked":', '"blocked":"private-block","blocked":', 'unreadable_session_state'),
    ('events.jsonl', '"kind":', '"kind":"needs_attention","kind":', 'event_evidence_requires_review'),
    ('events.jsonl', '"kind":', '"private-number":1e999,"kind":', 'event_evidence_requires_review'),
    ('events.jsonl', '14:30:00+00:00', '15:30:00+00:60', 'event_evidence_requires_review'),
    ('events.jsonl', '14:30:00+00:00', '14:30:00.0000001Z', 'event_evidence_requires_review'),
])
def test_cli_ambiguous_evidence_never_clears_an_otherwise_complete_session(
        tmp_path, target, original, corrupt, issue):
    directory = tmp_path/'data/telemetry/paper_ai_v1'
    directory.mkdir(parents=True)
    fixture(directory)
    (tmp_path/'calendar.json').write_text(json.dumps(CALENDAR))
    path = (tmp_path if target == 'calendar.json' else directory)/target
    raw = path.read_text()
    assert original in raw
    path.write_text(raw.replace(original, corrupt, 1))
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    result = run_cli(tmp_path, 'none', sessions=1)
    assert result.returncode == 2 and not result.stderr
    assert 'private-' not in result.stdout
    report = json.loads(result.stdout)
    assert report['status'] == 'review_required'
    assert issue in report['issues']
    if target != 'calendar.json':
        assert report['counts'] == {'unverifiable': 1}
        assert report['sessions'][0]['event_coverage'] is None
    assert before == {p: p.read_bytes() for p in before}


def test_cli_two_minute_interval_cannot_pass_with_an_empty_journal(tmp_path):
    directory = tmp_path/'data/telemetry/paper_ai_v1'
    directory.mkdir(parents=True)
    state = fixture(directory)
    state['sessions']['2026-11-04']['close'] = '2026-11-04T14:32:00Z'
    (directory/'state.json').write_text(json.dumps(state))
    (directory/'events.jsonl').write_text('')
    calendar = dict(CALENDAR, sessions=[dict(CALENDAR['sessions'][0], close='09:32')])
    (tmp_path/'calendar.json').write_text(json.dumps(calendar))
    result = run_cli(tmp_path, 'none', sessions=1)
    assert result.returncode == 2 and not result.stderr
    assert json.loads(result.stdout)['issues'] == ['invalid_or_unreadable_calendar_or_arguments']


def test_cli_numeric_block_flag_cannot_clear_attendance(tmp_path):
    directory = tmp_path/'data/telemetry/paper_ai_v1'
    directory.mkdir(parents=True)
    state = fixture(directory)
    state['sessions']['2026-11-04']['blocked'] = 0
    (directory/'state.json').write_text(json.dumps(state))
    (tmp_path/'calendar.json').write_text(json.dumps(CALENDAR))
    result = run_cli(tmp_path, 'none', sessions=1)
    assert result.returncode == 2 and not result.stderr
    report = json.loads(result.stdout)
    assert report['counts'] == {'incomplete': 1}
    assert report['sessions'][0]['reasons'] == ['invalid_local_session']
    assert report['sessions'][0]['event_coverage'] is None


def test_cli_valid_full_session_keeps_exact_clock_boundaries(tmp_path):
    directory = tmp_path/'data/telemetry/paper_ai_v1'
    directory.mkdir(parents=True)
    state = fixture(directory)
    state['sessions']['2026-11-04'].update(
        first_seen='2026-11-04T09:31:00-05:00', closed_recorded_at='2026-11-04T21:00:00.000000000Z')
    (directory/'state.json').write_text(json.dumps(state))
    (tmp_path/'calendar.json').write_text(json.dumps(CALENDAR))
    result = run_cli(tmp_path, 'none', sessions=1)
    assert result.returncode == 0 and not result.stderr
    report = json.loads(result.stdout)
    assert report['counts'] == {'no_local_attendance_issue': 1}
    assert report['sessions'][0]['event_coverage']['observed_interval_seconds'] == 390 * 60


@pytest.mark.parametrize('race', ['events', 'removed_events', 'late_state', 'late_events'])
def test_cli_changed_event_evidence_cannot_certify_attendance(tmp_path, race):
    directory = tmp_path/'data/telemetry/paper_ai_v1'
    directory.mkdir(parents=True)
    fixture(directory)
    (tmp_path/'calendar.json').write_text(json.dumps(CALENDAR))
    result = run_cli(tmp_path, race)
    assert result.returncode == 2, result.stderr
    report = json.loads(result.stdout)
    assert report['counts'] == {'unverifiable': 3, 'scheduled': 1}
    assert 'evidence_changed_or_unreadable_during_audit' in report['issues']
    assert all(row['event_coverage'] is None for row in report['sessions'])
    assert result.stderr == ''


def test_cli_unchanged_calendar_and_evidence_keep_missing_and_future_dates(tmp_path):
    directory = tmp_path/'data/telemetry/paper_ai_v1'
    directory.mkdir(parents=True)
    fixture(directory)
    (tmp_path/'calendar.json').write_text(json.dumps(CALENDAR))
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    result = run_cli(tmp_path, 'none')
    assert result.returncode == 2  # Missing sessions are still an honest failure.
    report = json.loads(result.stdout)
    assert report['counts'] == {'no_local_attendance_issue': 1, 'missing': 2, 'scheduled': 1}
    assert report['issues'] == ['elapsed_sessions_require_review']
    assert before == {p: p.read_bytes() for p in before}
