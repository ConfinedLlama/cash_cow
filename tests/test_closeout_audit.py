"""Actual offline CLI checks against synthetic retained evidence and losses."""
from datetime import datetime, timezone
import hashlib
import json
import subprocess
import sys

import pytest

from cash_cow.paper import closeout_audit, scorecard
from test_scorecard_cli import write_fixture

NOW = datetime(2026, 12, 13, 8, tzinfo=timezone.utc)


def make_fixture(root):
    write_fixture(root)
    current = scorecard.build_report(root/'reference.json', root/'calendar.json', root, NOW)
    retained = {
        'schema': 'paper_trial_closeout_v1', 'trial': 'paper_ai_v1', 'mode': 'paper',
        'recorded_at': '2026-12-03T08:00:00Z',
        'window': {'start': '2026-11-04', 'end': '2026-12-02', 'scheduled_sessions': 20, 'elapsed_sessions': 20},
        'coverage': current['attendance']['counts'], 'executions': current['executions'],
        'decisions': {'unique_completed': 0, 'actions': {}, 'proposal_events': 0, 'repeated_events': 0},
        'partial_accounting': {k: current['paper_performance'][k] for k in closeout_audit.PARTIAL_FIELDS},
        'complete_month_metrics': {k: None for k in closeout_audit.MONTHLY_FIELDS},
        'provenance': {
            'reference_snapshot': closeout_audit.REFERENCE,
            'reference_sha256': current['reference_source_sha256'],
            'calendar_sha256': current['calendar_source_sha256'],
            'state_sha256': current['execution_state_sha256'],
            'accounting_sha256': current['paper_performance']['sha256'],
            'decision_manifest_sha256': current['decisions']['manifest_sha256'],
            'configuration_sha256': hashlib.sha256(json.dumps(json.loads(
                (root/'configs/paper_ai_v1.json').read_bytes()), sort_keys=True).encode()).hexdigest(),
        }, 'sessions': current['sessions'],
    }
    path = root/'closeout.json'
    path.write_text(json.dumps(retained))
    return hashlib.sha256(path.read_bytes()).hexdigest()


CLI = '''
import socket,sys
from pathlib import Path
from datetime import datetime,timezone
from cash_cow.paper import closeout_audit as module
root,pin,race=Path(sys.argv[1]),sys.argv[2],sys.argv[3]
module.ROOT=root
# Synthetic retained original replaces the production pin only in this child.
module.CLOSEOUT_SHA256=pin
class Clock(datetime):
    @classmethod
    def now(cls,tz=None):
        value=datetime(2026,12,13,8,tzinfo=timezone.utc)
        return value.astimezone(tz) if tz else value.replace(tzinfo=None)
module.datetime=Clock
def forbidden(*a,**k): raise AssertionError('network forbidden')
socket.socket.connect=forbidden
socket.create_connection=forbidden
original=module.scorecard.build_report
read=Path.read_bytes
close_reads=0
built=False
def transient(path):
    global close_reads,built
    raw=read(path)
    if path==root/'closeout.json':
        close_reads+=1
        if race=='transient_closeout' and close_reads==2:
            return raw[:-1]+b', "unexpected":"PRIVATE_MARKER"}'
    if path==root/'configs/paper_ai_v1.json' and built and race=='transient_configuration':
        built=False
        return raw+b' '
    return raw
Path.read_bytes=transient
def build(*a,**k):
    global built
    result=original(*a,**k)
    built=True
    if race=='reference':
        path=root/'reference.json'
        path.write_bytes(path.read_bytes()+b'\\n')
    elif race=='new_decision':
        (root/'data/telemetry/paper_ai_v1/ai_decisions/new.json').write_text('{}')
    elif race=='inconsistent_counts':
        result['decisions']['unique_decisions_referenced']=1
    return result
module.scorecard.build_report=build
sys.argv=['closeout_audit','--calendar',str(root/'calendar.json'),
          '--snapshot',str(root/'reference.json'),'--closeout',str(root/'closeout.json')]
raise SystemExit(module.main())
'''


def cli(root, pin, race='none'):
    return subprocess.run([sys.executable, '-c', CLI, str(root), pin, race],
                          capture_output=True, text=True, timeout=20)


def test_cli_recomputes_stable_closed_trial_without_network_or_writes(tmp_path):
    pin = make_fixture(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    result = cli(tmp_path, pin)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report['status'] == 'closed_trial_unchanged'
    assert report['coverage'] == {'incomplete': 1, 'missing': 19}
    assert report['accounting_sessions'] == 1 and report['filled_orders'] == 0
    assert report['complete_month_metrics'] == 'unavailable'
    assert report['retained_closeout_sha256'] == pin
    assert before == {p: p.read_bytes() for p in before}
    # The negative return remains in private retained rows, not erased or printed.
    assert json.loads((tmp_path/'closeout.json').read_text())['sessions'][0]['paper_accounting_return'] < 0
    assert 'spy_reference' not in report and 'sessions' not in report


@pytest.mark.parametrize('name,expected', [
    ('reference.json', 'reference_provenance_changed'),
    ('calendar.json', 'calendar_provenance_changed'),
    ('data/telemetry/paper_ai_v1/state.json', 'state_provenance_changed'),
    ('data/telemetry/paper_ai_v1/sessions.json', 'accounting_provenance_changed'),
    ('data/telemetry/paper_ai_v1/ai_subscription_usage.json', 'decision_manifest_provenance_changed'),
])
def test_cli_detects_byte_changed_provenance_even_when_values_agree(tmp_path, name, expected):
    pin = make_fixture(tmp_path)
    path = tmp_path/name
    path.write_bytes(path.read_bytes()+b'\n')
    result = cli(tmp_path, pin)
    assert result.returncode == 2 and not result.stderr
    assert expected in json.loads(result.stdout)['issues']


def test_cli_configuration_binding_uses_retained_canonical_hash_semantics(tmp_path):
    pin = make_fixture(tmp_path)
    path = tmp_path/'configs/paper_ai_v1.json'
    cfg = json.loads(path.read_bytes())
    path.write_text(json.dumps(cfg, indent=4, sort_keys=True)+'\n')
    result = cli(tmp_path, pin)
    assert result.returncode == 0, result.stderr
    cfg['capital'] = 1000
    path.write_text(json.dumps(cfg))
    result = cli(tmp_path, pin)
    assert result.returncode == 2 and not result.stderr
    assert 'configuration_provenance_changed' in json.loads(result.stdout)['issues']


@pytest.mark.parametrize('case,expected', [
    ('removed_row', 'session_rows_changed'), ('zero_missing_return', 'session_rows_changed'),
    ('filled_order', 'execution_evidence_changed'), ('decision_count', 'decision_counts_changed'),
    ('monthly_claim', 'unsupported_complete_month_claim'), ('extended_window', 'fixed_window_changed'),
    ('partial_return', 'partial_accounting_changed'),
])
def test_cli_rejects_inconsistent_retained_claims_with_fresh_evidence(tmp_path, case, expected):
    make_fixture(tmp_path)
    path = tmp_path/'closeout.json'
    retained = json.loads(path.read_text())
    if case == 'removed_row':
        retained['sessions'].pop()
    elif case == 'zero_missing_return':
        retained['sessions'][1]['paper_accounting_return'] = 0
    elif case == 'filled_order':
        retained['executions']['orders_with_fills'] = 1
    elif case == 'decision_count':
        retained['decisions']['unique_completed'] = 1
    elif case == 'monthly_claim':
        retained['complete_month_metrics']['worst_month'] = 0
    elif case == 'extended_window':
        retained['window']['end'] = '2026-12-03'
    elif case == 'partial_return':
        retained['partial_accounting']['observed_return'] = 0
    path.write_text(json.dumps(retained))
    # Pinning a synthetic original must not bypass independent semantic checks.
    pin = hashlib.sha256(path.read_bytes()).hexdigest()
    result = cli(tmp_path, pin)
    assert result.returncode == 2 and not result.stderr
    assert expected in json.loads(result.stdout)['issues']


def test_cli_original_closeout_pin_cannot_be_silently_replaced(tmp_path):
    pin = make_fixture(tmp_path)
    (tmp_path/'closeout.json').write_text('{"private":"PRIVATE_MARKER"}')
    result = cli(tmp_path, pin)
    assert result.returncode == 2 and not result.stderr
    assert json.loads(result.stdout)['issues'] == ['retained_closeout_changed']
    assert 'PRIVATE_MARKER' not in result.stdout


@pytest.mark.parametrize('race', ['reference', 'new_decision'])
def test_cli_rechecks_files_and_decision_inventory_after_fresh_audits(tmp_path, race):
    pin = make_fixture(tmp_path)
    result = cli(tmp_path, pin, race)
    assert result.returncode == 2 and not result.stderr
    assert json.loads(result.stdout)['issues'] == ['evidence_changed_during_audit']


def test_cli_rejects_internally_inconsistent_unique_decision_denominator(tmp_path):
    pin = make_fixture(tmp_path)
    result = cli(tmp_path, pin, 'inconsistent_counts')
    assert result.returncode == 2 and not result.stderr
    assert 'decision_evidence_unverifiable' in json.loads(result.stdout)['issues']


@pytest.mark.parametrize('case', ['missing_file', 'corrupt_decision', 'empty_accounting'])
def test_cli_missing_or_unverifiable_evidence_never_discloses_private_text(tmp_path, case):
    pin = make_fixture(tmp_path)
    directory = tmp_path/'data/telemetry/paper_ai_v1'
    if case == 'missing_file':
        (tmp_path/'reference.json').unlink()
    elif case == 'corrupt_decision':
        (directory/'ai_decisions/bad.json').write_text('PRIVATE_MARKER')
    else:
        value = json.loads((directory/'sessions.json').read_text())
        value['sessions'] = []
        (directory/'sessions.json').write_text(json.dumps(value))
    result = cli(tmp_path, pin)
    assert result.returncode == 2 and not result.stderr
    assert json.loads(result.stdout)['status'] == 'review_required'
    assert 'PRIVATE_MARKER' not in result.stdout


@pytest.mark.parametrize('case', ['transient_closeout', 'transient_configuration',
                                  'duplicate_closeout_field', 'nonfinite_closeout_field'])
def test_cli_binds_parsed_bytes_and_refuses_ambiguous_closeout(tmp_path, case):
    pin = make_fixture(tmp_path)
    if case.endswith('_field'):
        path = tmp_path / 'closeout.json'
        extra = (b'"trial":"PRIVATE_MARKER"' if case.startswith('duplicate')
                 else b'"PRIVATE_MARKER":1e400')
        raw = b'{' + extra + b',' + path.read_bytes()[1:]
        path.write_bytes(raw)
        pin = hashlib.sha256(raw).hexdigest()
    result = cli(tmp_path, pin, case)
    assert result.returncode == 2 and not result.stderr
    assert json.loads(result.stdout)['status'] == 'review_required'
    assert 'PRIVATE_MARKER' not in result.stdout
