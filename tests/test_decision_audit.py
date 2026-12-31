"""Synthetic packets only; audit never invokes a model or submits an order."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from cash_cow.paper.decision_audit import audit

NOW = datetime(2026, 11, 5, 16, tzinfo=timezone.utc)
CONFIG = {'version': 'paper_ai_v1', 'max_quote_age_seconds': 60,
          'ai': {'proposal_ttl_seconds': 120}}


def fixture(folder, status='completed'):
    (folder/'ai_decisions').mkdir()
    observed = NOW-timedelta(minutes=1)
    context = {'as_of': observed.isoformat(), 'session_date': '2026-11-05',
               'features': {'bar': '2026-11-05T15:54:00Z'}, 'position_qty': 0.0, 'capital_limit': 2000,
               'news': [{'id': 'private-news', 'headline': 'private-headline',
                         'published_at': observed.isoformat(), 'updated_at': observed.isoformat(),
                         'first_observed_at': observed.isoformat()}],
               'quote': {'bp': 600, 'ap': 600.1, 't': observed.isoformat()}}
    slot = hashlib.sha256(f"paper_ai_v1:{context['features']['bar']}:0.0".encode()).hexdigest()[:24]
    record = {'status': status, 'context': context}
    if status == 'completed':
        record.update(received_at=(observed+timedelta(seconds=4)).isoformat(),
                      proposal={'action': 'HOLD', 'confidence': .8, 'rationale': 'private-rationale', 'news_ids': []})
    if status == 'failed':
        record.update(error_type='ValueError', error='private-error')
    write(folder/'ai_decisions'/f'{slot}.json', record)
    attempt = {'status': status}
    events = []
    if status == 'completed':
        attempt['usage'] = {'input_tokens': 100, 'output_tokens': 20}
        event = {'kind': 'ai_proposal', 'decision_id': slot, 'as_of': observed.isoformat(),
                 'at': NOW.isoformat(), **record['proposal']}
        events = [event] * 3
    write(folder/'ai_subscription_usage.json', {'2026-11-05': {
        slot: attempt, 'preflight-check': {'status': 'failed'}}})
    (folder/'events.jsonl').write_text('\n'.join(map(json.dumps, events)))
    return slot, record


def write(path, obj):
    path.write_text(json.dumps(obj))


def test_distinct_decisions_not_poll_counts_and_no_mutation(tmp_path):
    fixture(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    result = audit(tmp_path, CONFIG, NOW)
    assert result['errors'] == {}
    expected = {str(path.relative_to(tmp_path)): hashlib.sha256(raw).hexdigest() for path, raw in before.items()}
    assert result['manifest_sha256'] == hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest()
    assert result['completed_actions'] == {'HOLD': 1}
    assert result['proposal_events'] == 3
    assert result['unique_decisions_referenced'] == 1
    assert result['repeated_proposal_events'] == 2
    assert result['preflight_attempts'] == 1
    assert result['reported_tokens_all_attempts']['input_tokens'] == 100
    assert 'private' not in json.dumps(result).replace('Private', '')
    assert before == {p: p.read_bytes() for p in before}


def test_future_news_and_response_are_reviewed_not_rewritten(tmp_path):
    slot, record = fixture(tmp_path)
    record['context']['news'][0]['first_observed_at'] = NOW.isoformat()
    write(tmp_path/'ai_decisions'/f'{slot}.json', record)
    result = audit(tmp_path, CONFIG, NOW)
    assert result['errors']['noncausal_packet_news'] == 1
    record['received_at'] = (NOW+timedelta(seconds=1)).isoformat()
    write(tmp_path/'ai_decisions'/f'{slot}.json', record)
    assert audit(tmp_path, CONFIG, NOW)['errors']['invalid_decision_record'] == 1


def test_mismatched_usage_and_unowned_events_are_reported(tmp_path):
    slot, _ = fixture(tmp_path)
    write(tmp_path/'ai_subscription_usage.json', {'2026-11-05': {'unmatched': {'status': 'completed'}}})
    result = audit(tmp_path, CONFIG, NOW)
    assert result['errors']['decision_usage_mismatch'] == 1
    assert result['errors']['market_usage_without_decision'] == 1
    (tmp_path/'ai_decisions'/f'{slot}.json').unlink()
    assert audit(tmp_path, CONFIG, NOW)['errors']['event_without_completed_decision'] == 3


def test_failed_and_expired_pending_trials_stay_visible(tmp_path):
    slot, record = fixture(tmp_path, status='failed')
    result = audit(tmp_path, CONFIG, NOW)
    assert result['errors'] == {}
    assert result['decision_statuses'] == {'failed': 1}
    assert result['completed_actions'] == {}
    del record['error_type'], record['error']
    record['status'] = 'pending'
    write(tmp_path/'ai_decisions'/f'{slot}.json', record)
    result = audit(tmp_path, CONFIG, NOW+timedelta(minutes=5))
    assert result['errors']['expired_pending_decision'] == 1


def test_stale_quote_and_expired_consumption_cannot_pass(tmp_path):
    slot, record = fixture(tmp_path)
    record['context']['quote']['t'] = (NOW-timedelta(minutes=5)).isoformat()
    write(tmp_path/'ai_decisions'/f'{slot}.json', record)
    event = {'kind': 'ai_proposal', 'decision_id': slot, 'as_of': record['context']['as_of'],
             'at': (NOW+timedelta(minutes=2)).isoformat(), 'action': 'BUY'}
    (tmp_path/'events.jsonl').write_text(json.dumps(event))
    result = audit(tmp_path, CONFIG, NOW+timedelta(minutes=3))
    assert result['errors']['invalid_packet_quote_age'] == 1
    assert result['errors']['invalid_consumption_time'] == 1
    assert result['errors']['event_decision_mismatch'] == 1


def test_corrupt_sources_do_not_leak_private_content(tmp_path):
    slot, _ = fixture(tmp_path)
    (tmp_path/'ai_decisions'/f'{slot}.json').write_text('{private-token')
    write(tmp_path/'ai_subscription_usage.json', {'private-date': {}, '2026-11-05': []})
    (tmp_path/'events.jsonl').write_text('private-headline')
    result = audit(tmp_path, CONFIG, NOW)
    assert result['status'] == 'review_required'
    assert 'private-' not in json.dumps(result)
    assert result['errors']['invalid_usage_date'] == 1


def test_missing_sources_and_naive_now(tmp_path):
    assert audit(tmp_path, CONFIG, NOW)['errors']['missing_decision_directory'] == 1
    with pytest.raises(ValueError, match='timezone'):
        audit(tmp_path, CONFIG, NOW.replace(tzinfo=None))


def test_setup_diagnostics_are_separate_and_bad_tokens_are_flagged(tmp_path):
    fixture(tmp_path)
    p = tmp_path/'ai_subscription_usage.json'
    usage = json.loads(p.read_text())
    usage['2026-11-05']['diagnostic-test'] = {'status': 'failed', 'usage': {'input_tokens': True}}
    write(p, usage)
    result = audit(tmp_path, CONFIG, NOW)
    assert result['diagnostic_attempts'] == 1
    assert 'market_usage_without_decision' not in result['errors']
    assert result['errors']['invalid_token_usage'] == 1
    assert result['completed_actions'] == {'HOLD': 1}


@pytest.mark.parametrize('action', ['BUY', 'HOLD', 'EXIT'])
def test_audited_model_actions_survive_scorecard_join(tmp_path, action):
    from cash_cow.paper.scorecard import session_decisions
    slot, record = fixture(tmp_path)
    record['proposal']['action'] = action
    write(tmp_path/'ai_decisions'/f'{slot}.json', record)
    events = [json.loads(line) for line in (tmp_path/'events.jsonl').read_text().splitlines()]
    for event in events:
        event['action'] = action
    (tmp_path/'events.jsonl').write_text('\n'.join(json.dumps(event) for event in events))
    audited = audit(tmp_path, CONFIG, NOW)
    assert audited['status'] == 'integrity_checks_passed'
    row = session_decisions(audited, '2026-11-05')
    assert row['status'] == 'integrity_checked'
    assert row['unique_records'] == 1
    assert row['completed_actions'][action] == 1
    assert 'SELL' not in row['completed_actions']


@pytest.mark.parametrize('bar', [
    '2026-11-05T16:04:00Z',  # Future five-minute boundary.
    '2026-11-05T15:59:00Z',  # Its final minute has not closed at observation.
    '2026-11-04T15:54:00Z',  # Previous session, despite a matching record hash.
    '2026-11-05T15:53:00Z',  # Not the final minute of a five-minute interval.
    '2026-11-05T15:54:01Z',  # Not aligned to a minute.
])
def test_feature_bar_timing_is_independent_of_hash_and_quote_validity(tmp_path, bar):
    old_slot, record = fixture(tmp_path)
    record['context']['features']['bar'] = bar
    slot = hashlib.sha256(f"paper_ai_v1:{bar}:0.0".encode()).hexdigest()[:24]
    (tmp_path/'ai_decisions'/f'{old_slot}.json').unlink()
    write(tmp_path/'ai_decisions'/f'{slot}.json', record)
    usage = json.loads((tmp_path/'ai_subscription_usage.json').read_text())
    usage['2026-11-05'][slot] = usage['2026-11-05'].pop(old_slot)
    write(tmp_path/'ai_subscription_usage.json', usage)
    events = [json.loads(line) for line in (tmp_path/'events.jsonl').read_text().splitlines()]
    for event in events:
        event['decision_id'] = slot
    (tmp_path/'events.jsonl').write_text('\n'.join(json.dumps(event) for event in events))
    result = audit(tmp_path, CONFIG, NOW)
    assert result['status'] == 'review_required'
    assert result['errors']['invalid_feature_bar_timing'] == 1
    assert result['unique_records'] == 1  # Preserve the invalid trial evidence.


# Run the real argument parser, evidence loaders and renderer in a child process.
# The fixed checkout path and clock are replaced; network access is prohibited.
CLI = r"""
from datetime import datetime, timezone
from pathlib import Path
import socket, sys
from cash_cow.paper import decision_audit as audit
root = Path(sys.argv[1])
audit.__file__ = str(root/'cash_cow/paper/decision_audit.py')
class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        instant = datetime(2026, 11, 5, 16, tzinfo=timezone.utc)
        return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)
audit.datetime = Clock
def no_network(*args, **kwargs):
    raise AssertionError('Decision audit attempted network access')
socket.socket = no_network
sys.argv = ['decision_audit', '--config', 'paper_ai_v1']
audit.main()
"""


def cli_fixture(root, status='completed'):
    directory = root/'data/telemetry/paper_ai_v1'
    directory.mkdir(parents=True)
    (root/'configs').mkdir()
    write(root/'configs/paper_ai_v1.json', CONFIG)
    slot, _ = fixture(directory, status)
    return directory, slot


def run_cli(root):
    return subprocess.run([sys.executable, '-c', CLI, str(root)],
                          cwd=Path(__file__).resolve().parents[1], capture_output=True,
                          text=True, timeout=15)


@pytest.mark.parametrize('kind,expected', [
    ('wrong_day', 'market_usage_session_mismatch'),
    ('future_setup', 'future_usage_date'),
])
def test_cli_rejects_cross_date_usage_without_discarding_attempts(tmp_path, kind, expected):
    directory, slot = cli_fixture(tmp_path)
    usage_path = directory/'ai_subscription_usage.json'
    usage = json.loads(usage_path.read_text())
    if kind == 'wrong_day':
        usage['2026-11-04'] = {slot: usage['2026-11-05'][slot]}
    else:
        usage['2026-11-06'] = {'preflight-future': {'status': 'failed'}}
    write(usage_path, usage)
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    result = run_cli(tmp_path)
    assert result.returncode == 2
    report = json.loads(result.stdout)
    assert report['errors'] == {expected: 1}
    assert report['unique_records'] == 1
    assert sum(sum(counts.values()) for counts in report['subscription_attempts'].values()) == 3
    assert result.stderr == ''
    assert all(word not in result.stdout for word in ['private-', slot, 'preflight-future'])
    assert before == {p: p.read_bytes() for p in before}


def test_cli_accepts_stable_usage_and_preserves_failed_setup_attempt(tmp_path):
    directory, slot = cli_fixture(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    result = run_cli(tmp_path)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report['status'] == 'integrity_checks_passed'
    assert report['preflight_attempts'] == 1
    assert report['subscription_attempts'] == {'2026-11-05': {'completed': 1, 'failed': 1}}
    assert before == {p: p.read_bytes() for p in before}


def test_usage_future_day_is_measured_in_new_york_not_utc(tmp_path):
    fixture(tmp_path)
    p = tmp_path/'ai_subscription_usage.json'
    usage = json.loads(p.read_text())
    usage['2026-11-06'] = {'diagnostic-future': {'status': 'failed'}}
    write(p, usage)
    # November 6 UTC is still November 5 in the account's budget timezone.
    result = audit(tmp_path, CONFIG, datetime(2026, 11, 6, 1, tzinfo=timezone.utc))
    assert result['errors'] == {'future_usage_date': 1}
    assert result['diagnostic_attempts'] == 1
    assert result['subscription_attempts']['2026-11-06'] == {'failed': 1}


def add_slot(directory, existing, bar, quantity, status):
    """Add a second filename and matching ledger entry, as the frozen writer would."""
    folder = directory / 'ai_decisions'
    record = json.loads((folder / f'{existing}.json').read_bytes())
    record['context']['features']['bar'] = bar
    record['context']['position_qty'] = quantity
    record['status'] = status
    if status != 'completed':
        del record['received_at'], record['proposal']
    slot = hashlib.sha256(f"paper_ai_v1:{bar}:{quantity}".encode()).hexdigest()[:24]
    assert slot != existing
    write(folder / f'{slot}.json', record)
    ledger = directory / 'ai_subscription_usage.json'
    attempts = json.loads(ledger.read_bytes())
    attempts['2026-11-05'][slot] = {'status': status}
    write(ledger, attempts)


@pytest.mark.parametrize('bar,quantity,status', [
    ('2026-11-05T10:54:00-05:00', 0.0, 'completed'),
    ('2026-11-05T15:54:00Z', 0, 'failed'),
    ('2026-11-05T15:54:00Z', -0.0, 'pending'),
])
def test_cli_detects_repeated_bar_and_position_across_encodings(tmp_path, bar, quantity, status):
    directory, original = cli_fixture(tmp_path)
    add_slot(directory, original, bar, quantity, status)
    before = {p: p.read_bytes() for p in directory.rglob('*') if p.is_file()}
    result = run_cli(tmp_path)
    assert result.returncode == 2 and not result.stderr
    assert 'private-' not in result.stdout and original not in result.stdout
    report = json.loads(result.stdout)
    assert report['errors'] == {'repeated_bar_position_attempt': 1}
    assert report['unique_records'] == 2
    assert sum(report['subscription_attempts']['2026-11-05'].values()) == 3
    assert report['decision_statuses'][status] == (2 if status == 'completed' else 1)
    assert report['repeated_proposal_events'] == 2
    assert before == {p: p.read_bytes() for p in before}


@pytest.mark.parametrize('quantity', [False, '0', -1, float('inf'), None])
def test_cli_refuses_invalid_position_identity_without_erasing_attempts(tmp_path, quantity):
    directory, original = cli_fixture(tmp_path)
    add_slot(directory, original, '2026-11-05T15:54:00Z', quantity, 'completed')
    result = run_cli(tmp_path)
    assert result.returncode == 2 and not result.stderr
    report = json.loads(result.stdout)
    assert report['errors'] == {'invalid_position_quantity': 1}
    assert report['unique_records'] == 2


@pytest.mark.parametrize('bar,quantity', [
    ('2026-11-05T15:54:00Z', 0.125),
    ('2026-11-05T15:49:00Z', 0.0),
])
def test_cli_preserves_distinct_positions_and_bars(tmp_path, bar, quantity):
    directory, original = cli_fixture(tmp_path)
    add_slot(directory, original, bar, quantity, 'completed')
    result = run_cli(tmp_path)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['completed_actions'] == {'HOLD': 2}


@pytest.mark.parametrize('limit,total,issue', [
    (80, 80, None), (80, 81, 'daily_request_limit_exceeded'),
    (2, 3, 'daily_request_limit_exceeded'), (True, 3, 'invalid_daily_request_limit'),
    (None, 3, 'invalid_daily_request_limit'), (81, 3, 'invalid_daily_request_limit'),
])
def test_cli_checks_all_subscription_slots_by_day(tmp_path, limit, total, issue):
    directory, slot = cli_fixture(tmp_path)
    config = dict(CONFIG, ai=dict(CONFIG['ai'], backend='codex_subscription', daily_request_limit=limit))
    write(tmp_path/'configs/paper_ai_v1.json', config)
    path = directory/'ai_subscription_usage.json'
    ledger = json.loads(path.read_bytes())
    ledger['2026-11-04'] = {'preflight-earlier': {'status': 'failed'}}
    ledger['2026-11-05'].update({f'diagnostic-{i}': {'status': 'pending'} for i in range(total-2)})
    write(path, ledger)
    result = run_cli(tmp_path)
    assert not result.stderr and slot not in result.stdout
    report = json.loads(result.stdout)
    assert report['errors'] == ({issue: 1} if issue else {})
    assert result.returncode == (2 if issue else 0)
    assert report['subscription_attempts']['2026-11-05'] == {
        'completed': 1, 'failed': 1, 'pending': total-2}
    assert report['completed_actions'] == {'HOLD': 1}


@pytest.mark.parametrize('source', ['ledger', 'record', 'journal'])
def test_cli_refuses_duplicate_fields_without_echoing_evidence(tmp_path, source):
    directory, slot = cli_fixture(tmp_path)
    path = {'ledger': directory/'ai_subscription_usage.json',
            'record': directory/'ai_decisions'/f'{slot}.json',
            'journal': directory/'events.jsonl'}[source]
    field = 'status' if source == 'ledger' else 'action'
    raw = path.read_text().replace(f'"{field}":', f'"{field}": "private-shadow", "{field}":', 1)
    path.write_text(raw)
    result = run_cli(tmp_path)
    assert result.returncode == 2
    assert not result.stderr and 'private-' not in result.stdout and slot not in result.stdout
    assert json.loads(result.stdout)['status'] == 'review_required'
    assert path.read_text() == raw


def provenance_fixture(root, status='completed'):
    """Match the identity fields saved by DecisionProvider before dispatch."""
    from cash_cow.paper.ai import PROMPT

    directory, slot = cli_fixture(root, status)
    config = dict(CONFIG, symbol='SPY', feed='iex', capital=2000.0,
                  ai=dict(CONFIG['ai'], enabled=True, model='private-model'))
    write(root/'configs/paper_ai_v1.json', config)
    path = directory/'ai_decisions'/f'{slot}.json'
    record = json.loads(path.read_bytes())
    record.update(model=config['ai']['model'],
                  prompt_sha256=hashlib.sha256(PROMPT.encode()).hexdigest())
    record['context'].update(symbol='SPY', feed=config['feed'], capital_limit=config['capital'])
    write(path, record)
    return path, record


@pytest.mark.parametrize('status,field,replacement,issue', [
    ('completed', 'model', 'private-other', 'decision_model_mismatch'),
    ('failed', 'model', None, 'decision_model_mismatch'),
    ('completed', 'prompt_sha256', 'a'*64, 'decision_prompt_mismatch'),
    ('pending', 'prompt_sha256', None, 'decision_prompt_mismatch'),
    ('failed', 'symbol', 'private-other', 'packet_symbol_mismatch'),
    ('pending', 'feed', None, 'packet_feed_mismatch'),
    ('completed', 'capital_limit', 2000.01, 'packet_capital_mismatch'),
    ('completed', 'capital_limit', '2000', 'packet_capital_mismatch'),
])
def test_cli_rejects_changed_or_missing_decision_provenance(tmp_path, status, field, replacement, issue):
    path, record = provenance_fixture(tmp_path, status)
    target = record if field in ('model', 'prompt_sha256') else record['context']
    if replacement is None:
        del target[field]
    else:
        target[field] = replacement
    write(path, record)
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    result = run_cli(tmp_path)
    assert result.returncode == 2 and not result.stderr
    assert 'private-' not in result.stdout and path.stem not in result.stdout
    report = json.loads(result.stdout)
    assert report['errors'] == {issue: 1}
    assert report['decision_statuses'] == {status: 1}
    assert report['unique_records'] == 1 and report['preflight_attempts'] == 1
    assert report['completed_actions'] == ({'HOLD': 1} if status == 'completed' else {})
    assert report['proposal_events'] == (3 if status == 'completed' else 0)
    assert before == {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}


def test_cli_accepts_exact_writer_prompt_and_configured_identity(tmp_path):
    path, record = provenance_fixture(tmp_path)
    result = run_cli(tmp_path)
    assert result.returncode == 0 and not result.stderr
    assert json.loads(result.stdout)['status'] == 'integrity_checks_passed'
    assert all(value not in result.stdout for value in ('private-', path.stem, record['prompt_sha256']))


@pytest.mark.parametrize('backend,status,size,oversized', [
    ('codex_subscription', 'completed', 20_000, False),
    ('codex_subscription', 'completed', 20_001, True),
    ('codex_subscription', 'pending', 20_001, False),
    ('codex_subscription', 'failed', 20_001, False),
    ('responses_api', 'completed', 20_001, False),
    (None, 'completed', 20_001, False),
])
def test_cli_checks_completed_subscription_request_bytes(tmp_path, backend, status, size, oversized):
    from cash_cow.paper.ai import PROMPT

    path, record = provenance_fixture(tmp_path, status)
    config_path = tmp_path/'configs/paper_ai_v1.json'
    config = json.loads(config_path.read_bytes())
    if backend:
        config['ai'].update(backend=backend, daily_request_limit=80)
        write(config_path, config)

    # Match CodexAdvisor's stdin, including JSON whitespace and Unicode escapes.
    context = record['context']
    context['event_watchlist'] = [{'label': 'private-"📈"\n'}]
    prefix = PROMPT + '\nUse only the supplied packet. Do not use tools.\n'
    payload = prefix + json.dumps(context, sort_keys=True)
    context['event_watchlist'][0]['label'] += 'x' * (size - len(payload.encode()))
    assert len((prefix + json.dumps(context, sort_keys=True)).encode()) == size
    # The stored evidence envelope and on-disk encoding do not count.
    path.write_text(json.dumps(record, ensure_ascii=False, indent=4), encoding='utf-8')
    before = path.read_bytes()
    result = run_cli(tmp_path)
    assert result.returncode == (2 if oversized else 0) and not result.stderr
    assert 'private-' not in result.stdout and path.stem not in result.stdout
    report = json.loads(result.stdout)
    assert report['errors'] == ({'oversized_subscription_request': 1} if oversized else {})
    assert report['decision_statuses'] == {status: 1}
    assert report['completed_actions'] == ({'HOLD': 1} if status == 'completed' else {})
    assert report['preflight_attempts'] == 1 and report['unique_records'] == 1
    assert path.read_bytes() == before


def test_cli_rejects_duplicate_config_model_even_when_last_value_matches(tmp_path):
    provenance_fixture(tmp_path)
    path = tmp_path/'configs/paper_ai_v1.json'
    raw = path.read_text().replace('"model":', '"model": "private-shadow", "model":')
    path.write_text(raw)
    result = run_cli(tmp_path)
    assert result.returncode == 2 and not result.stderr
    assert json.loads(result.stdout)['errors'] == {'invalid_decision_config': 1}
    assert 'private-' not in result.stdout and path.read_text() == raw


@pytest.mark.parametrize('key,value', [('version', 'paper_ai_v2'), ('ai', None)])
def test_cli_refuses_unusable_identity_config(tmp_path, key, value):
    provenance_fixture(tmp_path)
    path = tmp_path/'configs/paper_ai_v1.json'
    config = json.loads(path.read_bytes())
    config[key] = value
    write(path, config)
    result = run_cli(tmp_path)
    assert result.returncode == 2 and not result.stderr
    assert json.loads(result.stdout)['errors'] == {'invalid_decision_config': 1}
    assert 'private-' not in result.stdout


def test_cli_missing_model_in_enabled_config_cannot_disable_identity_checks(tmp_path):
    path, record = provenance_fixture(tmp_path)
    config_path = tmp_path/'configs/paper_ai_v1.json'
    config = json.loads(config_path.read_bytes())
    del config['ai']['model'], record['model'], record['prompt_sha256']
    write(config_path, config)
    write(path, record)
    result = run_cli(tmp_path)
    assert result.returncode == 2 and not result.stderr
    report = json.loads(result.stdout)
    assert report['errors'] == {'decision_model_mismatch': 1, 'decision_prompt_mismatch': 1}
    assert report['unique_records'] == 1


@pytest.mark.parametrize('status,bid,ask,valid', [
    ('completed', 601, 600, False),
    ('completed', 0, 600, False),
    ('failed', None, 600, False),
    ('pending', 600, None, False),
    ('completed', True, 600, False),
    ('completed', 600, 'private-value', False),
    ('completed', 600, float('inf'), False),
    ('completed', 600, 600, True),
    ('pending', 600.25, 600.26, True),
])
def test_cli_checks_saved_quotes_on_all_attempts(tmp_path, status, bid, ask, valid):
    path, record = provenance_fixture(tmp_path, status)
    quote = record['context']['quote']
    for key, value in [('bp', bid), ('ap', ask)]:
        if value is None:
            quote.pop(key, None)
        else:
            quote[key] = value
    write(path, record)
    before = path.read_bytes()
    result = run_cli(tmp_path)
    assert result.returncode == (0 if valid else 2) and not result.stderr
    assert 'private-' not in result.stdout and path.stem not in result.stdout
    report = json.loads(result.stdout)
    assert report['errors'] == ({} if valid else {'invalid_packet_quote_prices': 1})
    assert report['decision_statuses'] == {status: 1}
    assert path.read_bytes() == before


@pytest.mark.parametrize('field,value', [
    ('confidence', .79), ('confidence', True), ('rationale', 'private-alternative'),
    ('news_ids', ['private-news']), ('news_ids', None), ('rationale', None),
    ('confidence', None),
])
def test_cli_rechecks_full_proposal_on_every_poll(tmp_path, field, value):
    path, record = provenance_fixture(tmp_path)
    if value is True:
        record['proposal']['confidence'] = 1
        write(path, record)
    journal = path.parent.parent / 'events.jsonl'
    rows = [dict(json.loads(line), **record['proposal']) for line in journal.read_text().splitlines()]
    if value is None:
        del rows[1][field]
    else:
        rows[1][field] = value
    journal.write_text('\n'.join(map(json.dumps, rows)))
    before = journal.read_bytes()
    result = run_cli(tmp_path)
    assert result.returncode == 2 and not result.stderr
    report = json.loads(result.stdout)
    assert report['errors'] == {'event_decision_mismatch': 1}
    assert report['completed_actions'] == {'HOLD': 1}
    assert report['proposal_events'] == 3 and report['repeated_proposal_events'] == 2
    assert 'private-' not in result.stdout
    assert journal.read_bytes() == before


@pytest.mark.parametrize('status,extra', [
    ('failed', {'proposal': {'action': 'HOLD', 'confidence': .8,
                             'rationale': 'private-rationale', 'news_ids': []}}),
    ('failed', {'received_at': None}),
    ('pending', {'proposal': None}),
    ('pending', {'received_at': '2026-11-05T15:59:04Z'}),
    ('pending', {'error': 'private-error'}),
    ('pending', {'error_type': None}),
    ('completed', {'error': ''}),
    ('completed', {'error_type': 'private-class'}),
    ('pending', {'proposal': {}, 'received_at': None, 'error': 'private-error', 'error_type': None}),
])
def test_cli_flags_conflicting_outcomes_without_dropping_attempts(tmp_path, status, extra):
    path, record = provenance_fixture(tmp_path, status)
    write(path, {**record, **extra})
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    result = run_cli(tmp_path)
    assert result.returncode == 2 and not result.stderr
    assert 'private-' not in result.stdout and path.stem not in result.stdout
    report = json.loads(result.stdout)
    assert report['errors'] == {'decision_status_payload_mismatch': 1}
    assert report['unique_records'] == 1 and report['decision_statuses'] == {status: 1}
    assert sum(report['subscription_attempts']['2026-11-05'].values()) == 2
    assert report['completed_actions'] == ({'HOLD': 1} if status == 'completed' else {})
    assert report['proposal_events'] == (3 if status == 'completed' else 0)
    assert before == {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}


@pytest.mark.parametrize('source', [
    'trial', 'ai_decisions', 'record', 'events.jsonl', 'ai_subscription_usage.json',
    'config', 'configs', 'data', 'telemetry',
])
def test_cli_rejects_symlinks_even_when_contents_are_valid(tmp_path, source):
    directory, slot = cli_fixture(tmp_path)
    path = {
        'trial': directory,
        'configs': tmp_path/'configs',
        'data': tmp_path/'data',
        'telemetry': tmp_path/'data/telemetry',
        'record': directory/'ai_decisions'/f'{slot}.json',
        'config': tmp_path/'configs/paper_ai_v1.json',
    }.get(source, directory/source)
    target = path.rename(tmp_path/'private-target')
    path.symlink_to(target, target_is_directory=target.is_dir())
    result = run_cli(tmp_path)
    assert result.returncode == 2 and result.stderr == ''
    assert json.loads(result.stdout)['status'] == 'review_required'
    assert 'private-' not in result.stdout and slot not in result.stdout
    assert path.is_symlink() and target.exists()


def test_cli_rejects_fifo_without_waiting_for_writer(tmp_path):
    directory, slot = cli_fixture(tmp_path)
    path = directory/'events.jsonl'
    path.unlink()
    os.mkfifo(path)
    result = run_cli(tmp_path)
    assert result.returncode == 2 and result.stderr == ''
    assert json.loads(result.stdout)['errors'] == {'unreadable_events': 1}
    assert 'private-' not in result.stdout and slot not in result.stdout


@pytest.mark.parametrize('fail_on', [1, 2])
def test_unreadable_listing_cannot_certify_an_empty_archive(tmp_path, monkeypatch, fail_on):
    folder = tmp_path/'ai_decisions'
    folder.mkdir()
    write(tmp_path/'ai_subscription_usage.json', {})
    (tmp_path/'events.jsonl').write_text('')
    assert audit(tmp_path, CONFIG, NOW)['errors'] == {}
    original = Path.iterdir
    calls = 0

    def fail_listing(path):
        nonlocal calls
        if path == folder:
            calls += 1
            if calls == fail_on:
                raise PermissionError('private-path')
        return original(path)

    monkeypatch.setattr(Path, 'iterdir', fail_listing)
    result = audit(tmp_path, CONFIG, NOW)
    assert result['status'] == 'review_required'
    assert 'private-' not in json.dumps(result)


@pytest.mark.parametrize('change', ['added', 'removed', 'record', 'events.jsonl', 'ai_subscription_usage.json'])
def test_post_read_changes_require_review_even_with_consistent_original_counts(tmp_path, monkeypatch, change):
    from cash_cow.paper import decision_audit

    slot, _ = fixture(tmp_path)
    record = tmp_path/'ai_decisions'/f'{slot}.json'
    original = decision_audit.decode
    changed = False

    def edit_during_journal(raw):
        nonlocal changed
        value = original(raw)
        if not changed and value.get('kind') == 'ai_proposal':
            changed = True
            if change == 'added':
                write(record.parent/'private-added.json', {})
            elif change == 'removed':
                record.unlink()
            else:
                path = record if change == 'record' else tmp_path/change
                # Even a same-length change that leaves valid JSON must be detected.
                data = path.read_bytes()
                assert b': ' in data
                path.write_bytes(data.replace(b': ', b':\t', 1))
        return value

    monkeypatch.setattr(decision_audit, 'decode', edit_during_journal)
    report = audit(tmp_path, CONFIG, NOW)
    assert changed and report['unique_records'] == 1 and report['proposal_events'] == 3
    assert report['errors'] == {'changed_decision_evidence': 1}
    assert 'private-' not in json.dumps(report) and slot not in json.dumps(report)


def test_cli_rechecks_configuration_after_decision_processing(tmp_path, monkeypatch):
    cli_fixture(tmp_path)
    inject = """
original = audit.audit
def change_config(*args, **kwargs):
    result = original(*args, **kwargs)
    path = root/'configs/paper_ai_v1.json'
    path.write_bytes(path.read_bytes() + b' ')
    return result
audit.audit = change_config
"""
    monkeypatch.setattr(sys.modules[__name__], 'CLI', CLI.replace('audit.main()', inject + 'audit.main()'))
    result = run_cli(tmp_path)
    assert result.returncode == 2 and result.stderr == ''
    assert json.loads(result.stdout)['errors'] == {'invalid_decision_config': 1}
