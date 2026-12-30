"""CLI-level synthetic snapshot races; no private telemetry or broker access."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

from test_scorecard import bars, calendar, snapshot


def write_fixture(root):
    directory = root / 'data/telemetry/paper_ai_v1'
    (directory / 'news').mkdir(parents=True)
    (directory / 'ai_decisions').mkdir()
    (root / 'configs').mkdir()
    values = {
        root / 'calendar.json': calendar(),
        root / 'reference.json': snapshot(),
        root / 'configs/paper_ai_v1.json': {
            'version': 'paper_ai_v1', 'capital': 2000, 'max_quote_age_seconds': 60,
            'ai': {'proposal_ttl_seconds': 120}},
        directory / 'state.json': {
            'orders': {}, 'last_event': {'at': '2026-11-04T21:00:00Z', 'kind': 'stopped'},
            'sessions': {'2026-11-04': {
                'open': '2026-11-04T14:30:00Z', 'close': '2026-11-04T21:00:00Z',
                'closed': True, 'partial_attendance': True, 'blocked': None,
                'opening_stress_nav': 2000, 'closing_stress_nav': 1980, 'modeled_costs': 0}}},
        directory / 'sessions.json': {
            'mode': 'paper', 'strategy_id': 'paper_ai_v1_cost_stress',
            'sessions': [{'session_date': '2026-11-04', 'opening_nav': 2000,
                          'closing_nav': 1980, 'fees': 0, 'external_flow': 0}]},
        directory / 'news/status.json': {'last_success': '2026-11-04T21:00:00Z'},
        directory / 'ai_subscription_usage.json': {},
    }
    for path, value in values.items():
        path.write_text(json.dumps(value))
    (directory / 'events.jsonl').write_text(json.dumps({
        'at': '2026-11-04T21:00:00Z', 'kind': 'stopped'}) + '\n')
    (directory / 'STOP').touch()


# Run the real CLI parser, loaders, audits and JSON renderer in a child process.
# Only the root, clock, network prohibition and deterministic write race differ.
CLI = r'''
import json, socket, sys
from datetime import datetime, timezone
from pathlib import Path
from cash_cow.paper import scorecard as s

root, race = Path(sys.argv[1]), sys.argv[2]
s.ROOT = root
now = datetime(2026, 12, 3, 8, tzinfo=timezone.utc)
class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return now.astimezone(tz) if tz else now.replace(tzinfo=None)
s.datetime = Clock
def no_network(*args, **kwargs):
    raise AssertionError('Offline scorecard attempted network access')
socket.socket = no_network
directory = root / 'data/telemetry/paper_ai_v1'
def mutate(kind):
    if kind == 'state':
        path = directory / 'state.json'
        value = json.loads(path.read_text())
        value['sessions']['2026-11-04']['blocked'] = 'synthetic_concurrent_write'
        path.write_text(json.dumps(value))
    elif kind == 'export':
        path = directory / 'sessions.json'
        path.write_text(path.read_text() + '\n')
    elif kind == 'events':
        with (directory / 'events.jsonl').open('a') as stream:
            stream.write(json.dumps({'at': '2026-11-04T21:00:01Z', 'kind': 'stopped'}) + '\n')
    elif kind == 'proposal':
        with (directory / 'events.jsonl').open('a') as stream:
            stream.write(json.dumps({'at': '2026-11-05T16:00:00Z', 'kind': 'ai_proposal',
                                     'decision_id': 'private-marker'}) + '\n')
    elif kind == 'inventory':
        (directory / 'ai_decisions/private-marker.json').write_text('{}')
    elif kind == 'decision':
        path = next((directory / 'ai_decisions').glob('*.json'))
        path.write_bytes(path.read_bytes() + b'\n')
    elif kind == 'empty_folder':
        (directory / 'ai_decisions').rmdir()
    elif kind == 'ledger':
        (directory / 'ai_subscription_usage.json').write_text('{"2026-11-03":{"preflight-marker":{"status":"failed"}}}')
    elif kind in {'news', 'calendar', 'reference', 'config'}:
        path = {'news': directory / 'news/status.json', 'calendar': root / 'calendar.json',
                'reference': root / 'reference.json', 'config': root / 'configs/paper_ai_v1.json'}[kind]
        path.write_bytes(path.read_bytes() + b'\n')

original_load = s.load_performance
def load(*args, **kwargs):
    value = original_load(*args, **kwargs)
    if race == 'state_after_accounting': mutate('state')
    return value
s.load_performance = load
original_health = s.health.audit
def health(*args, **kwargs):
    kwargs.setdefault('now', now)
    value = original_health(*args, **kwargs)
    if race == 'state_after_health': mutate('state')
    if race == 'events_after_health': mutate('events')
    return value
s.health.audit = health
original_attendance = s.attendance.audit
def attendance(*args, **kwargs):
    kwargs.setdefault('now', now)
    value = original_attendance(*args, **kwargs)
    if race.endswith('_after_attendance'): mutate(race.removesuffix('_after_attendance'))
    return value
s.attendance.audit = attendance
original_decisions = s.decision_audit.audit
def decisions(*args, **kwargs):
    kwargs.setdefault('now', now)
    value = original_decisions(*args, **kwargs)
    if race.endswith('_after_decisions'): mutate(race.removesuffix('_after_decisions'))
    return value
s.decision_audit.audit = decisions
sys.argv = ['scorecard', '--snapshot', str(root/'reference.json'), '--calendar', str(root/'calendar.json')]
s.main()
'''


def run_cli(root, race):
    return subprocess.run([sys.executable, '-c', CLI, str(root), race],
                          cwd=Path(__file__).resolve().parents[1], capture_output=True,
                          text=True, timeout=15)


@pytest.mark.parametrize('race', [
    'state_after_accounting', 'state_after_health', 'events_after_health',
    'state_after_attendance', 'export_after_attendance', 'events_after_attendance',
    'proposal_after_decisions', 'ledger_after_decisions', 'inventory_after_decisions',
    'empty_folder_after_decisions', 'decision_after_decisions', 'ledger_after_attendance',
    'news_after_attendance', 'reference_after_attendance', 'calendar_after_attendance',
    'config_after_attendance',
])
def test_cli_refuses_changed_evidence_without_emitting_scorecard(tmp_path, race):
    write_fixture(tmp_path)
    if race == 'decision_after_decisions':
        from test_decision_audit import fixture
        directory = tmp_path / 'data/telemetry/paper_ai_v1'
        (directory / 'ai_decisions').rmdir()
        fixture(directory)
    result = run_cli(tmp_path, race)
    assert result.returncode != 0
    assert result.stdout == ''
    assert 'Scorecard evidence changed or is unverifiable' in result.stderr
    assert 'synthetic_concurrent_write' not in result.stderr
    assert 'private-marker' not in result.stderr


def test_cli_retains_loss_with_stable_missing_ledger_and_unavailable_decisions(tmp_path):
    write_fixture(tmp_path)
    directory = tmp_path / 'data/telemetry/paper_ai_v1'
    (directory / 'ai_subscription_usage.json').unlink()
    result = run_cli(tmp_path, 'none')
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report['sessions'][0]['paper_accounting_return'] == pytest.approx(-.01)
    assert report['decisions']['errors'] == {'unreadable_usage': 1}
    assert all(row['ai_decisions']['status'] == 'unavailable' for row in report['sessions'])


def test_cli_reconciles_unchanged_nonempty_decision_archive(tmp_path):
    from test_decision_audit import fixture
    write_fixture(tmp_path)
    directory = tmp_path / 'data/telemetry/paper_ai_v1'
    (directory / 'ai_decisions').rmdir()
    fixture(directory)
    result = run_cli(tmp_path, 'none')
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report['decisions']['proposal_events'] == 3
    assert report['decisions']['repeated_proposal_events'] == 2
    assert report['sessions'][1]['ai_decisions']['completed_actions']['HOLD'] == 1


def test_cli_preserves_stable_losses_missing_dates_and_source_hashes(tmp_path):
    write_fixture(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    result = run_cli(tmp_path, 'none')
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert len(report['sessions']) == 20
    assert report['sessions'][0]['paper_accounting_return'] == pytest.approx(-.01)
    assert all(row['paper_accounting_return'] is None for row in report['sessions'][1:])
    assert report['executions']['orders_with_fills'] == 0
    assert report['execution_state_sha256'] == report['attendance']['state_sha256']
    assert report['execution_state_sha256'] == report['paper_performance']['coverage']['state_sha256']
    assert before == {p: p.read_bytes() for p in before}


def test_fetch_cli_evaluates_receipts_after_request_time(tmp_path):
    write_fixture(tmp_path)
    script = r'''
import json,socket,sys
from pathlib import Path
from datetime import datetime,timedelta,timezone
from cash_cow.paper import scorecard as s
root=Path(sys.argv[1]);s.ROOT=root
start=datetime(2026,12,3,8,tzinfo=timezone.utc)
class Clock(datetime):
    calls=0
    @classmethod
    def now(cls,tz=None):
        value=start+timedelta(seconds=3*cls.calls);cls.calls+=1
        return value.astimezone(tz) if tz else value.replace(tzinfo=None)
s.datetime=Clock
def forbidden(*a,**k):raise AssertionError('network forbidden')
socket.socket.connect=forbidden
socket.create_connection=forbidden
s.PaperClient=lambda:object()
def fetch(client,requested):
    value=json.loads((root/'reference.json').read_bytes())
    value['requested_at']=requested.isoformat()
    value['sessions'][0]['received_at']=(requested+timedelta(seconds=1)).isoformat()
    return value
s.fetch=fetch
sys.argv=['scorecard','--fetch',str(root/'data/research/new.json'),
          '--calendar',str(root/'calendar.json')]
s.main()
'''
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path)],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report['as_of'] == '2026-12-03T08:00:03+00:00'
    assert len(report['sessions']) == 20
    retained = json.loads((tmp_path/'data/research/new.json').read_bytes())
    assert retained['sessions'][0]['received_at'] == '2026-12-03T08:00:01+00:00'


@pytest.mark.parametrize('defect', [
    'duplicate', 'off_minute', 'bool_version', 'offset', 'private_date',
    'request_fraction', 'receipt_fraction', 'bars_shape', 'sessions_shape',
])
def test_cli_rejects_ambiguous_reference_without_leaking_input(tmp_path, defect):
    write_fixture(tmp_path)
    path = tmp_path / 'reference.json'
    data = json.loads(path.read_bytes())
    session = data['sessions'][0]
    bar = session['bars'][0]
    if defect == 'off_minute':
        bar['t'] = '2026-11-04T14:30:00.000000001Z'
    elif defect == 'bool_version':
        data['version'] = True
    elif defect == 'offset':
        bar['t'] = '2026-11-04T15:30:00+00:60'
    elif defect == 'private_date':
        session['received_at'] = 'private-marker'
    elif defect == 'request_fraction':
        data['requested_at'] = '2026-11-05T12:00:00.000000001Z'
    elif defect == 'receipt_fraction':
        session['received_at'] = '2026-12-03T08:00:00.000000001Z'
    elif defect == 'bars_shape':
        session['bars'] = {}
    elif defect == 'sessions_shape':
        data['sessions'] = {}
    payload = json.dumps(data)
    if defect == 'duplicate':
        payload = payload.replace('"o":', '"o": "private-marker", "o":', 1)
    path.write_text(payload)
    result = run_cli(tmp_path, 'none')
    assert result.returncode == 2
    assert not result.stdout
    assert 'Scorecard evidence changed or is unverifiable' in result.stderr
    assert 'private-marker' not in result.stderr and 'Traceback' not in result.stderr


@pytest.mark.parametrize(('quote_time', 'usable'), [
    ('2026-11-04T15:10:07.000000000Z', 2),
    ('2026-11-04T15:10:07.000000001Z', 1),
    ('2026-11-04T15:09:02.000000001Z', 2),
    ('2026-11-04T15:09:01.999999999Z', 1),
])
def test_quote_eligibility_keeps_provider_nanoseconds(quote_time, usable):
    from cash_cow.paper.scorecard import execution_counts
    from test_scorecard import execution_fixture
    state = execution_fixture()
    state['orders']['entry']['reference_quote']['t'] = quote_time
    result = execution_counts(state)
    assert result['orders_with_fills'] == 2
    assert result['orders_with_usable_reference_quote'] == usable


def order_fixture(root, *, minimal=False):
    from test_scorecard import execution_fixture

    write_fixture(root)
    orders = execution_fixture()['orders']
    if not minimal:
        for key, order in orders.items():
            for record in (order['payload'], order['broker']):
                record['extended_hours'] = False
                if key == 'entry':
                    record['limit_price'] = '102'
                else:
                    record['type'] = 'market'
            order['broker']['id'] = 'private-marker-' + key
    return orders


def score_orders(root, orders):
    path = root / 'data/telemetry/paper_ai_v1/state.json'
    state = json.loads(path.read_bytes())
    state['orders'] = orders
    raw = json.dumps(state).encode()
    path.write_bytes(raw)
    result = run_cli(root, 'none')
    assert path.read_bytes() == raw
    assert 'private-marker' not in result.stdout + result.stderr
    return result


@pytest.mark.parametrize('change', [
    'duplicate_id', 'duplicate_uuid', 'blank_id', 'invalid_client_id', 'blank_status',
    'zero_with_price', 'rejected_with_fill', 'canceled_complete', 'expired_complete',
    'different_request', 'overfill', 'underflow', 'partial_zero', 'partial_complete',
    'after_hours', 'mismatch_limit', 'price_above_limit', 'missing_term', 'legacy_invalid',
])
def test_cli_refuses_contradictory_order_evidence(tmp_path, change):
    orders = order_fixture(tmp_path, minimal=change == 'legacy_invalid')
    buy, sell = orders['entry']['broker'], orders['exit']['broker']
    if change == 'duplicate_id':
        sell['id'] = buy['id']
    elif change == 'duplicate_uuid':
        buy['id'] = 'abcdef00-0000-4000-8000-000000000001'
        sell['id'] = buy['id'].upper()
    elif change == 'blank_id':
        sell['id'] = ' '
    elif change == 'invalid_client_id':
        orders[' '] = orders.pop('exit')
        orders[' ']['payload']['client_order_id'] = sell['client_order_id'] = ' '
    elif change == 'blank_status':
        sell['status'] = ' '
    elif change == 'zero_with_price':
        sell['filled_qty'] = '0'
    elif change in ('rejected_with_fill', 'legacy_invalid'):
        sell['status'] = 'rejected'
    elif change == 'canceled_complete':
        buy['status'] = 'canceled'
    elif change == 'expired_complete':
        buy['status'] = 'expired'
    elif change == 'different_request':
        buy['qty'] = '2.000000000000000001'
    elif change == 'overfill':
        buy['filled_qty'] = '2.000000000000000001'
    elif change == 'underflow':
        sell.update(filled_qty='1e-520', filled_avg_price=None)
    elif change == 'partial_zero':
        sell.update(status='partially_filled', filled_qty='0', filled_avg_price=None)
    elif change == 'partial_complete':
        buy['status'] = 'partially_filled'
    elif change == 'after_hours':
        sell['extended_hours'] = True
    elif change == 'mismatch_limit':
        buy['limit_price'] = '102.00000000000000001'
    elif change == 'price_above_limit':
        buy['filled_avg_price'] = '102.00000000000000001'
    elif change == 'missing_term':
        del buy['limit_price']
    result = score_orders(tmp_path, orders)
    assert result.returncode == 2 and not result.stdout
    assert 'Scorecard evidence changed or is unverifiable' in result.stderr
    assert 'Traceback' not in result.stderr


@pytest.mark.parametrize('case', [
    'shortfall_overflow', 'turnover_overflow', 'quantity_overflow',
    'notional_underflow', 'reference_underflow', 'turnover_underflow', 'shortfall_underflow',
])
def test_unrepresentable_execution_aggregates_fail_before_rendering(tmp_path, case):
    from cash_cow.paper.scorecard import execution_counts

    orders = order_fixture(tmp_path)
    del orders['entry']
    sell = orders['exit']
    capital = 2000
    if case == 'shortfall_overflow':
        sell['reference_quote'].update(bp=1e-310, ap=1e-310)
    elif case == 'turnover_overflow':
        capital = 1e-310
        path = tmp_path / 'configs/paper_ai_v1.json'
        config = json.loads(path.read_bytes())
        path.write_text(json.dumps(dict(config, capital=capital)))
    elif case == 'quantity_overflow':
        orders['second'] = json.loads(json.dumps(sell))
        for cid, order in orders.items():
            for row in ('payload', 'broker'):
                order[row].update(client_order_id=cid, qty='1e308')
            order['broker'].update(id='private-marker-' + cid, filled_qty='1e308',
                                   filled_avg_price='1e-308', status='filled')
            order['reference_quote'].update(bp=1e-308, ap=1e-308)
    elif case == 'notional_underflow':
        sell['broker'].update(filled_qty='1e-200', filled_avg_price='1e-200')
    elif case == 'reference_underflow':
        sell['broker']['filled_qty'] = '1e-200'
        sell['reference_quote'].update(bp=1e-200, ap=1e-200)
    elif case == 'turnover_underflow':
        sell['broker'].update(filled_qty='1e-200', filled_avg_price='1e-123')
    elif case == 'shortfall_underflow':
        sell['broker']['filled_avg_price'] = '99.' + '9' * 340

    result = score_orders(tmp_path, orders)
    assert result.returncode == 2 and not result.stdout
    assert 'Scorecard evidence changed or is unverifiable' in result.stderr
    assert 'Traceback' not in result.stderr
    with pytest.raises(ValueError, match='Unrepresentable execution aggregate'):
        execution_counts({'orders': orders}, capital)


@pytest.mark.parametrize('price,expected', [
    ('99', 100.0),
    ('100', 0.0),
    ('101', -100.0),
    ('99.999999999999999999', 1e-16),
])
def test_cli_reports_signed_shortfall_before_rounding_order_terms(tmp_path, price, expected):
    orders = order_fixture(tmp_path)
    del orders['entry']
    orders['exit']['broker']['filled_avg_price'] = price
    result = score_orders(tmp_path, orders)
    assert result.returncode == 0, result.stderr
    counts = json.loads(result.stdout)['executions']
    assert counts['signed_quote_shortfall_bps'] == expected
    assert counts['gross_turnover_fraction_of_initial_capital'] == float(price) / 2000


@pytest.mark.parametrize('case', ['minimal', 'opaque_ids', 'expired', 'rejected', 'partial', 'pending'])
def test_cli_preserves_legacy_and_valid_cumulative_executions(tmp_path, case):
    orders = order_fixture(tmp_path, minimal=case == 'minimal')
    sell = orders['exit']['broker']
    if case == 'opaque_ids':
        sell['id'] = orders['entry']['broker']['id'].upper()
    elif case == 'expired':
        sell['status'] = 'expired'
    elif case == 'rejected':
        sell.update(status='rejected', filled_qty='0', filled_avg_price=None)
    elif case == 'partial':
        sell['status'] = 'partially_filled'
    elif case == 'pending':
        del orders['exit']['broker']

    result = score_orders(tmp_path, orders)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    counts = report['executions']
    has_sale = case not in ('pending', 'rejected')
    assert counts['durable_intents'] == 2
    assert counts['broker_responses'] == (1 if case == 'pending' else 2)
    assert counts['orders_with_fills'] == (2 if has_sale else 1)
    assert counts['filled_notional_usd'] == (301 if has_sale else 202)
    assert counts['modeled_fill_cost_usd'] == pytest.approx(.8602 if has_sale else .4404)
    assert report['nonterminal_order_intents'] == int(case in ('partial', 'pending'))


@pytest.mark.parametrize("reply,valid", [
    ({}, False),
    ({"bars": []}, False),
    ({"bars": {"PRIVATE": []}}, False),
    ({"bars": {"SPY": [], "PRIVATE": []}}, False),
    ({"bars": {"SPY": False}}, False),
    ({"bars": {"SPY": bars()[::-1]}}, False),
    ({"bars": {"SPY": {}}}, False),
    ({"bars": {}, "next_page_token": 0}, False),
    ({"bars": {}, "next_page_token": ""}, False),
    ({"bars": {}, "next_page_token": None}, True),
    ({"bars": {"SPY": []}}, True),
])
def test_fetch_cli_distinguishes_empty_minutes_from_invalid_responses(tmp_path, monkeypatch, capsys, reply, valid):
    import socket
    from datetime import datetime, timezone
    from cash_cow.paper import scorecard

    write_fixture(tmp_path)
    calendar = tmp_path / "calendar.json"
    first = json.loads(calendar.read_bytes())["sessions"][0]
    target = tmp_path / "data/research/new.json"
    requests = []

    class Client:
        def request(self, method, path, **kwargs):
            requests.append((method, path))
            if path == "/v2/calendar":
                return [first]
            assert kwargs["params"]["symbols"] == "SPY"
            return reply

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 4, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(scorecard, "datetime", Clock)
    monkeypatch.setattr(scorecard, "ROOT", tmp_path)
    monkeypatch.setattr(scorecard, "PaperClient", Client)
    monkeypatch.setattr(socket.socket, "connect", lambda *_: pytest.fail("unexpected network access"))
    monkeypatch.setattr(sys, "argv", ["scorecard", "--calendar", str(calendar), "--fetch", str(target)])
    if valid:
        scorecard.main()
        out = capsys.readouterr()
        assert not out.err
        result = json.loads(out.out)["sessions"][0]["spy_reference"]
        assert result["return"] is None and result["missing_minute_count"] == 390
        assert json.loads(target.read_bytes())["sessions"][0]["bars"] == []
    else:
        with pytest.raises(SystemExit) as error:
            scorecard.main()
        out = capsys.readouterr()
        assert error.value.code == 2 and not out.out and "PRIVATE" not in out.err
        assert not target.exists()
    assert requests == [("GET", "/v2/calendar"), ("GET", "/v2/stocks/bars")]


@pytest.mark.parametrize('second_receipt,reverse,valid', [
    ('2026-11-06T07:00:00-05:00', False, True),  # Equal UTC receipt times.
    ('2026-11-06T13:00:00+01:00', True, False),
    ('2026-11-06T12:59:59.999999+01:00', False, False),
    ('2026-11-06T07:00:00.000001-05:00', False, True),
])
def test_cli_validates_sequential_snapshot_chronology(tmp_path, second_receipt, reverse, valid):
    write_fixture(tmp_path)
    data = snapshot()
    data['requested_at'] = '2026-11-06T11:59:59Z'
    first = data['sessions'][0]
    first['received_at'] = '2026-11-06T12:00:00Z'
    day = dict(first['calendar'], date='2026-11-05')
    minutes = bars(day)
    if reverse:
        minutes.reverse()
    data['sessions'].append(dict(calendar=day, bars=minutes, received_at=second_receipt))
    (tmp_path / 'reference.json').write_text(json.dumps(data))
    result = run_cli(tmp_path, 'none')
    if valid:
        assert result.returncode == 0
        rows = json.loads(result.stdout)['sessions']
        assert [row['spy_reference']['minute_count'] for row in rows[:2]] == [2, 2]
    else:
        assert result.returncode == 2
        assert not result.stdout


def test_fetch_cli_stops_before_saving_backward_receipt(tmp_path, monkeypatch, capsys):
    from datetime import datetime, timezone
    from cash_cow.paper import scorecard

    write_fixture(tmp_path)
    source = tmp_path / 'calendar.json'
    days = json.loads(source.read_bytes())['sessions'][:2]
    target = tmp_path / 'data/research/backward.json'
    seconds = iter([0, 2, 1, 3])

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 4, 0, 0, next(seconds), tzinfo=timezone.utc).astimezone(tz)

    class Client:
        def request(self, method, path, **kwargs):
            assert method == 'GET'
            return days if path == '/v2/calendar' else {'bars': {}}

    monkeypatch.setattr(scorecard, 'datetime', Clock)
    monkeypatch.setattr(scorecard, 'ROOT', tmp_path)
    monkeypatch.setattr(scorecard, 'PaperClient', Client)
    monkeypatch.setattr(sys, 'argv', ['scorecard', '--calendar', str(source), '--fetch', str(target)])
    with pytest.raises(SystemExit) as error:
        scorecard.main()
    assert error.value.code == 2 and not capsys.readouterr().out
    assert not target.exists()


@pytest.mark.parametrize('key,changes', [
    ('entry', {'type': 'market'}),
    ('entry', {'limit_price': '0'}),
    ('entry', {'limit_price': None}),
    ('entry', {'extended_hours': True}),
    ('entry', {'qty': '1.5'}),
    ('exit', {'type': 'limit'}),
    ('exit', {'limit_price': '100'}),
])
def test_unanswered_orders_still_require_registered_terms(tmp_path, key, changes):
    orders = order_fixture(tmp_path)
    del orders[key]['broker']
    orders[key]['payload'].update(changes)
    result = score_orders(tmp_path, orders)
    assert result.returncode == 2 and not result.stdout
    assert 'Scorecard evidence changed or is unverifiable' in result.stderr
    assert 'Traceback' not in result.stderr
