"""Synthetic operational snapshots; no trading or model calls."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest

from cash_cow.paper import preflight
from cash_cow.paper.ai import model_fingerprint, require_model_preflight

NOW = datetime(2026, 11, 15, 8, tzinfo=timezone.utc)
CONFIG = Path(__file__).resolve().parents[1] / 'configs/paper_ai_v1.json'


def inputs():
    common = {'as_of': NOW.isoformat(), 'issues': []}
    local = dict(common, status='local_checks_passed')
    broker = dict(common, status='reconciliation_checks_passed')
    telemetry = dict(common, status='no_local_issue_detected', heartbeat_age_seconds=12,
                     news_fresh=True, news_age_seconds=90, news_coverage_gap_now=False, sessions={})
    clock = {'is_open': False, 'timestamp': NOW.isoformat(),
             'next_open': '2026-11-16T14:30:00Z', 'next_close': '2026-11-16T21:00:00Z'}
    allowance = {'status': 'available', 'session_date': '2026-11-15', 'used': 0, 'limit': 80, 'remaining': 80}
    return [local, broker, telemetry, clock, True, NOW-timedelta(seconds=2), NOW, allowance]


def test_closed_market_is_not_a_failure_or_a_trade_permission():
    result = preflight.summarize(*inputs())
    assert result['status'] == 'market_closed_checks_passed'
    assert result['market_open'] is False
    assert result['model_check'] == 'stored_fingerprint_only'


def test_old_incidents_retained_separately_but_today_block_prevents_pass():
    args = inputs()
    telemetry = args[2]
    telemetry.update(status='review_required', issues=['session_requires_coverage_review:2026-11-13'],
                     sessions={'2026-11-13': {'closed': True, 'unresolved_at_close': False}})
    result = preflight.summarize(*args)
    assert result['status'] == 'market_closed_checks_passed'
    assert result['past_incomplete_sessions'] == ['2026-11-13']
    telemetry['issues'].append('session_requires_coverage_review:2026-11-15')
    assert preflight.summarize(*args)['status'] == 'attention_required'


@pytest.mark.parametrize('problem', ['power', 'broker', 'heartbeat', 'news', 'clock', 'model', 'slow', 'stale_check', 'nan', 'unresolved'])
def test_independent_failures_cannot_be_hidden_by_a_running_process(problem):
    args = inputs()
    if problem == 'power':
        args[0].update(status='review_required', issues=['external_power_not_verified'])
    if problem == 'broker':
        args[1]['status'] = 'review_required'
    if problem == 'heartbeat':
        args[2]['heartbeat_age_seconds'] = 121
    if problem == 'news':
        args[2]['news_coverage_gap_now'] = True
    if problem == 'clock':
        args[3]['timestamp'] = (NOW-timedelta(minutes=2)).isoformat()
    if problem == 'model':
        args[4] = False
    if problem == 'slow':
        args[5] = NOW-timedelta(seconds=31)
    if problem == 'stale_check':
        args[0]['as_of'] = (NOW-timedelta(minutes=3)).isoformat()
    if problem == 'nan':
        args[2]['heartbeat_age_seconds'] = float('nan')
    if problem == 'unresolved':
        args[2].update(issues=['session_requires_coverage_review:2026-11-13'],
                       sessions={'2026-11-13': {'closed': True, 'unresolved_at_close': True}})
    assert preflight.summarize(*args)['status'] == 'attention_required'


def test_snapshot_failures_are_sanitized_and_other_checks_continue(tmp_path, monkeypatch):
    (tmp_path/'configs').mkdir()
    (tmp_path/'configs/paper_ai_v1.json').write_bytes(CONFIG.read_bytes())
    calls = []

    def fail(*args, **kwargs):
        calls.append('failed')
        raise RuntimeError('private-account-secret')

    monkeypatch.setattr(preflight.readiness, 'inspect', fail)
    monkeypatch.setattr(preflight.broker_audit, 'audit', fail)
    monkeypatch.setattr(preflight.health, 'audit', fail)
    monkeypatch.setattr(preflight.decision_audit, 'audit', fail)
    def clock():
        calls.append('clock')
        return {}

    client = Mock(clock=clock)
    result = preflight.inspect(tmp_path, client=client)
    assert calls == ['failed', 'failed', 'failed', 'failed', 'clock']
    assert 'private-account-secret' not in json.dumps(result)
    assert result['status'] == 'attention_required'


@pytest.mark.parametrize('field,age,issue', [
    ('heartbeat_age_seconds', 110, 'heartbeat_not_fresh'),
    ('news_age_seconds', 590, 'news_not_fresh_or_coverage_gap'),
])
def test_measurements_age_while_later_checks_run(field, age, issue):
    args = inputs()
    args[2][field] = age
    args[2]['as_of'] = (NOW-timedelta(seconds=20)).isoformat()
    args[5] = NOW-timedelta(seconds=22)
    assert issue in preflight.summarize(*args)['issues']


def test_local_allowance_counts_failures_and_pending_requests():
    audit = {'as_of': NOW.isoformat(), 'status': 'integrity_checks_passed', 'errors': {},
             'subscription_attempts': {'2026-11-15': {'completed': 77, 'failed': 2, 'pending': 1}}}
    cfg = {'ai': {'backend': 'codex_subscription', 'daily_request_limit': 80}}
    result = preflight.local_allowance(audit, cfg, NOW)
    assert result['status'] == 'exhausted' and result['used'] == 80 and result['remaining'] == 0
    args = inputs()
    args[-1] = result
    assert 'local_model_allowance_not_available' in preflight.summarize(*args)['issues']
    # UTC midnight has not yet reset the New York day.
    early_utc = datetime(2026, 11, 16, 1, tzinfo=timezone.utc)
    audit['as_of'] = early_utc.isoformat()
    assert preflight.local_allowance(audit, cfg, early_utc)['session_date'] == '2026-11-15'


@pytest.mark.parametrize('change', ['bad_status', 'negative', 'bool', 'unknown_status', 'stale', 'bad_cap', 'errors'])
def test_allowance_cannot_turn_bad_evidence_into_unused_budget(change):
    audit = {'as_of': NOW.isoformat(), 'status': 'integrity_checks_passed', 'errors': {},
             'subscription_attempts': {'2026-11-15': {'completed': 1}}}
    cfg = {'ai': {'backend': 'codex_subscription', 'daily_request_limit': 80}}
    if change == 'bad_status':
        audit['status'] = 'review_required'
    if change == 'negative':
        audit['subscription_attempts']['2026-11-15']['completed'] = -1
    if change == 'bool':
        audit['subscription_attempts']['2026-11-15']['completed'] = True
    if change == 'unknown_status':
        audit['subscription_attempts']['2026-11-15']['unknown'] = 1
    if change == 'stale':
        audit['as_of'] = (NOW-timedelta(seconds=121)).isoformat()
    if change == 'bad_cap':
        cfg['ai']['daily_request_limit'] = True
    if change == 'errors':
        audit['errors'] = {'unreadable_usage': 1}
    result = preflight.local_allowance(audit, cfg, NOW)
    assert result['status'] == 'unverified' and result['remaining'] is None


@pytest.fixture
def cli(tmp_path, monkeypatch):
    config = tmp_path / 'configs/paper_ai_v1.json'
    proof = tmp_path / 'data/telemetry/paper_ai_v1/model_preflight.json'
    config.parent.mkdir()
    proof.parent.mkdir(parents=True)
    config.write_bytes(CONFIG.read_bytes())
    digest = model_fingerprint(json.loads(config.read_bytes()))
    proof.write_text(json.dumps({'status': 'passed', 'fingerprint': digest}))
    local, broker, telemetry, clock = inputs()[:4]
    state_path = proof.parent / 'state.json'
    state_path.write_text(json.dumps({
        'orders': {}, 'halt': None, 'account_fingerprint': 'original', 'initial_broker_cash': 5000,
        'fingerprint': 'frozen', 'sessions': {'2026-11-15': {'blocked': None}},
    }))
    broker['state_sha256'] = hashlib.sha256(state_path.read_bytes()).hexdigest()
    decisions = {'as_of': NOW.isoformat(), 'status': 'integrity_checks_passed',
                 'errors': {}, 'subscription_attempts': {}}
    monkeypatch.setattr(sys, 'argv', ['preflight'])
    monkeypatch.setattr(preflight, '__file__', str(tmp_path / 'cash_cow/paper/preflight.py'))
    monkeypatch.setattr(preflight, 'datetime', Mock(now=Mock(return_value=NOW)))
    monkeypatch.setattr(preflight.readiness, 'inspect', Mock(return_value=local))
    monkeypatch.setattr(preflight.broker_audit, 'audit', Mock(return_value=broker))
    monkeypatch.setattr(preflight.health, 'audit', Mock(return_value=telemetry))
    monkeypatch.setattr(preflight.decision_audit, 'audit', Mock(return_value=decisions))
    monkeypatch.setattr(preflight, 'PaperClient', Mock())
    preflight.PaperClient.return_value.clock.return_value = clock
    monkeypatch.setattr(preflight, 'require_model_preflight', Mock(wraps=preflight.require_model_preflight))
    return config, proof


def run_cli(capsys, expected_code=2):
    with pytest.raises(SystemExit) as exit_info:
        preflight.main()
    output = capsys.readouterr()
    assert not output.err and 'PRIVATE' not in output.out
    assert exit_info.value.code == expected_code
    result = json.loads(output.out)
    assert result['status'] == ('attention_required' if expected_code else 'market_closed_checks_passed')
    return result


def test_cli_unchanged_evidence_uses_frozen_identity_check(cli, capsys):
    config, proof = cli
    before = config.read_bytes(), proof.read_bytes()
    assert run_cli(capsys, expected_code=0)['issues'] == []
    preflight.require_model_preflight.assert_called_once_with(json.loads(before[0]), proof.parent)
    assert (config.read_bytes(), proof.read_bytes()) == before


@pytest.mark.parametrize('original, replacement', [
    (None, '[]'), (None, '{}'), (None, '{"PRIVATE":'),
    ('{', '{"PRIVATE": NaN, '), ('{', '{"PRIVATE": 1e999, '),
    ('{', r'{"m\u006fde": "PRIVATE", '), ('{', '{"ai": {"PRIVATE": true}, '),
    ('"daily_request_limit":', '"daily_request_limit": 1, "daily_request_limit":'),
    ('"version": "paper_ai_v1"', '"version": "PRIVATE"'),
    ('"mode": "paper"', '"mode": "PRIVATE"'),
    ('"enabled": true', '"enabled": false'),
    ('"daily_request_limit": 80', '"daily_request_limit": true'),
])
def test_cli_rejects_invalid_configuration_before_client_or_model(cli, capsys, original, replacement):
    config, _ = cli
    valid = json.dumps(json.loads(config.read_bytes()))
    raw = valid.replace(original, replacement, 1) if original else replacement
    assert raw != valid
    config.write_text(raw)
    assert run_cli(capsys)['issues'] == ['configuration_unavailable']
    preflight.PaperClient.assert_not_called()
    preflight.broker_audit.audit.assert_not_called()
    preflight.require_model_preflight.assert_not_called()
    assert config.read_text() == raw


@pytest.mark.parametrize('invalid', [
    '[]', '{"status":"passed","fingerprint":"PRIVATE"}', '{"status":"failed"}',
    '"status":"failed"', r'"f\u0069ngerprint":"PRIVATE"', '"PRIVATE":{"a":1,"a":2}',
    '"PRIVATE":-Infinity', '"PRIVATE":1e999',
])
def test_cli_rejects_ambiguous_or_unverified_proof_but_keeps_independent_checks(cli, capsys, invalid):
    _, proof = cli
    raw = '{' + invalid + ', ' + proof.read_text()[1:] if invalid.startswith('"') else invalid
    proof.write_text(raw)
    assert run_cli(capsys)['issues'] == ['frozen_model_preflight_not_verified']
    preflight.broker_audit.audit.assert_called_once()
    preflight.PaperClient.return_value.clock.assert_called_once()
    assert proof.read_text() == raw


@pytest.mark.parametrize('target', ['config', 'proof'])
@pytest.mark.parametrize('change', ['rewrite', 'replace', 'delete'])
def test_cli_rejects_inputs_changed_during_checks(cli, capsys, target, change):
    config, proof = cli
    path = config if target == 'config' else proof

    def clock():
        if change == 'rewrite':
            path.write_bytes(path.read_bytes() + b'\n')
        elif change == 'replace':
            other = path.with_suffix('.new')
            other.write_bytes(path.read_bytes())
            other.replace(path)
        else:
            path.unlink()
        return inputs()[3]

    preflight.PaperClient.return_value.clock.side_effect = clock
    issue = 'configuration_changed_during_preflight' if target == 'config' else 'frozen_model_preflight_not_verified'
    assert issue in run_cli(capsys)['issues']


def test_cli_proof_must_exist_before_checks_start(cli, capsys):
    _, proof = cli
    valid = proof.read_bytes()
    proof.unlink()

    def clock():
        proof.write_bytes(valid)
        return inputs()[3]

    preflight.PaperClient.return_value.clock.side_effect = clock
    assert run_cli(capsys)['issues'] == ['frozen_model_preflight_not_verified']


def test_cli_checks_proof_again_after_identity_read(cli, capsys):
    _, proof = cli

    def verify(cfg, directory):
        require_model_preflight(cfg, directory)
        proof.write_text('{"status":"PRIVATE"}')

    preflight.require_model_preflight.side_effect = verify
    assert run_cli(capsys)['issues'] == ['frozen_model_preflight_not_verified']


def test_cli_audit_cannot_change_configuration_after_fingerprint_check(cli, capsys):
    def audit(directory, cfg):
        cfg['ai']['daily_request_limit'] = 10
        return preflight.decision_audit.audit.return_value

    preflight.decision_audit.audit.side_effect = audit
    assert run_cli(capsys)['issues'] == ['frozen_model_preflight_not_verified']


@pytest.mark.parametrize('child,issue', [
    ('local', 'service_or_power_requires_review'),
    ('broker', 'broker_reconciliation_requires_review'),
    ('telemetry', 'heartbeat_not_fresh'),
    ('decisions', 'local_model_allowance_not_available'),
])
@pytest.mark.parametrize('reported', [
    '2026-11-15T08:00:00.000000001Z',  # future, despite matching the local microsecond
    '2026-11-15T07:58:30Z',            # younger than 120 seconds but predates this invocation
    '2026-11-15T09:00:00+00:60',       # fromisoformat normalizes the invalid offset
    '2026-11-15T08:00:00',
])
def test_cli_child_clock_must_belong_to_this_check(cli, capsys, child, issue, reported):
    children = {'local': preflight.readiness.inspect, 'broker': preflight.broker_audit.audit,
                'telemetry': preflight.health.audit, 'decisions': preflight.decision_audit.audit}
    children[child].return_value['as_of'] = reported
    result = run_cli(capsys)
    assert issue in result['issues']
    if child == 'telemetry':
        assert 'news_not_fresh_or_coverage_gap' in result['issues']
        assert result['heartbeat_age_at_completion_seconds'] is None
        assert result['news_age_at_completion_seconds'] is None
    if child == 'decisions':
        assert result['local_model_allowance']['remaining'] is None


@pytest.mark.parametrize('changes', [
    {'timestamp': '2026-11-15T08:00:30.000000001Z'},
    {'timestamp': '2026-11-15T07:59:29.999999999Z'},
    {'timestamp': '2026-11-15T09:00:00+00:60'},
    {'timestamp': '2026-11-15T08:00:00.0000000001Z'},
    {'timestamp': '2026-11-15T08:00:20Z', 'next_open': '2026-11-15T08:00:05Z'},
    {'timestamp': '2026-11-15T08:00:20Z', 'next_open': '2026-11-15T08:00:20Z'},
    {'next_open': '2026-11-16T15:30:00+00:60'},
    {'next_close': '2026-11-16T21:00:00.000000001Z'},
    {'is_open': True, 'timestamp': '2026-11-15T08:00:30.000000001Z'},
])
def test_cli_rejects_inconsistent_market_clock(cli, capsys, changes):
    preflight.PaperClient.return_value.clock.return_value.update(changes)
    result = run_cli(capsys)
    assert result['issues'] == ['broker_clock_not_verified']
    assert result['market_open'] is result['next_regular_open'] is None


@pytest.mark.parametrize('reported', [
    '2026-11-15T07:59:30Z', '2026-11-15T03:00:30.000000000-05:00',
    '2026-11-15T08:00:29.999999999Z', '2026-11-15T07:59:30.000000001Z',
])
def test_cli_broker_skew_is_inclusive_and_preserves_nanoseconds(cli, capsys, reported):
    preflight.PaperClient.return_value.clock.return_value['timestamp'] = reported
    result = run_cli(capsys, expected_code=0)
    assert result['next_regular_open'] == '2026-11-16T14:30:00+00:00'


@pytest.mark.parametrize('change', [
    {'status': 'review_required'},
    {'issues': ['session_requires_coverage_review:2026-11-13'],
     'sessions': {'2026-11-13': {'closed': True, 'unresolved_at_close': False}}},
])
def test_cli_health_status_must_agree_with_issues(cli, capsys, change):
    preflight.health.audit.return_value.update(change)
    assert run_cli(capsys)['issues'] == ['telemetry_requires_review']


def test_cli_new_york_midnight_requires_current_day_allowance_evidence(cli, capsys):
    finish = NOW.replace(hour=5)
    start = finish - timedelta(seconds=1)
    preflight.datetime.now.side_effect = [start, finish]
    for child in (preflight.readiness.inspect, preflight.broker_audit.audit, preflight.health.audit,
                  preflight.decision_audit.audit):
        child.return_value['as_of'] = start.isoformat()
    preflight.PaperClient.return_value.clock.return_value['timestamp'] = finish.isoformat()
    result = run_cli(capsys)
    assert result['issues'] == ['local_model_allowance_not_available']
    assert result['local_model_allowance']['remaining'] is None


def test_cli_inclusive_check_window_and_aged_evidence_limits(cli, capsys):
    finish = NOW + timedelta(seconds=30)
    preflight.datetime.now.side_effect = [NOW, finish]
    preflight.health.audit.return_value.update(
        as_of='2026-11-15T03:00:00.000000000-05:00', heartbeat_age_seconds=90, news_age_seconds=570)
    result = run_cli(capsys, expected_code=0)
    assert result['heartbeat_age_at_completion_seconds'] == 120
    assert result['news_age_at_completion_seconds'] == 600


@pytest.mark.parametrize('started', [
    '2026-11-15T07:59:59Z', '2026-11-15T08:00:00.000001Z',
    '2026-11-15T09:00:00+00:60', 'PRIVATE',
])
def test_cli_broker_audit_interval_is_inside_preflight(cli, capsys, started):
    preflight.broker_audit.audit.return_value['started_at'] = started
    assert run_cli(capsys)['issues'] == ['broker_reconciliation_requires_review']


@pytest.mark.parametrize('age', [False, float('inf'), float('nan'), -0.000001, 10**400])
def test_cli_invalid_age_keeps_independent_diagnostics(cli, capsys, age):
    preflight.health.audit.return_value['heartbeat_age_seconds'] = age
    result = run_cli(capsys)
    assert result['issues'] == ['heartbeat_not_fresh']
    assert result['heartbeat_age_at_completion_seconds'] is None
    assert result['news_age_at_completion_seconds'] == 90


@pytest.mark.parametrize('change', [
    'pending', 'halt', 'missing', 'corrupt', 'binding', 'duplicate', 'session_block',
    'stop', 'dangling_stop', 'needs_attention', 'stopped',
])
def test_cli_rechecks_trading_controls_after_clock(cli, capsys, change):
    _, proof = cli
    state = proof.parent / 'state.json'
    marker = proof.parent / 'STOP'

    def clock():
        ledger = json.loads(state.read_bytes())
        if change == 'pending':
            ledger['orders']['PRIVATE'] = {'payload': {}}
        elif change == 'halt':
            ledger['halt'] = 'PRIVATE'
        elif change == 'session_block':
            ledger['sessions']['2026-11-15']['blocked'] = 'PRIVATE'
        elif change in {'needs_attention', 'stopped'}:
            ledger['last_event'] = {'kind': change, 'detail': 'PRIVATE'}
        elif change == 'binding':
            ledger['account_fingerprint'] = 'PRIVATE'
        elif change == 'missing':
            state.unlink()
        elif change == 'corrupt':
            state.write_text('PRIVATE')
        elif change == 'duplicate':
            state.write_text('{"halt":"PRIVATE",' + state.read_text()[1:])
        elif change == 'stop':
            marker.write_text('PRIVATE')
        elif change == 'dangling_stop':
            marker.symlink_to('PRIVATE')
        if change in {'pending', 'halt', 'session_block', 'binding', 'needs_attention', 'stopped'}:
            state.write_text(json.dumps(ledger))
        return inputs()[3]

    preflight.PaperClient.return_value.clock.side_effect = clock
    issue = ('stop_marker_requires_review' if change in {'stop', 'dangling_stop'}
             else 'reconciliation_state_changed_or_unavailable')
    assert run_cli(capsys)['issues'] == [issue]
    if change == 'stop':
        assert marker.read_text() == 'PRIVATE'
    elif change == 'dangling_stop':
        assert marker.is_symlink()
    elif change == 'missing':
        assert not state.exists()
    else:
        assert 'PRIVATE' in state.read_text()


def test_cli_allows_routine_journal_poll_during_clock(cli, capsys):
    _, proof = cli
    state = proof.parent / 'state.json'

    def clock():
        ledger = json.loads(state.read_bytes())
        ledger['last_event'] = {'kind': 'observation', 'at': NOW.isoformat()}
        ledger['sessions']['2026-11-15']['last_nav'] = 2000
        state.write_text(json.dumps(ledger, sort_keys=True))
        return inputs()[3]

    preflight.PaperClient.return_value.clock.side_effect = clock
    assert run_cli(capsys, expected_code=0)['issues'] == []


def test_cli_binds_broker_reader_to_checked_journal(cli, capsys):
    preflight.broker_audit.audit.return_value['state_sha256'] = '0' * 64
    assert run_cli(capsys)['issues'] == ['reconciliation_state_changed_or_unavailable']
