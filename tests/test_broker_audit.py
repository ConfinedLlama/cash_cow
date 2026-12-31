"""Synthetic broker snapshots only; no API requests or trading outcomes."""
import hashlib
import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from cash_cow.paper import broker_audit
from cash_cow.paper.broker_audit import assess, audit


def fixture():
    config = json.loads((Path(__file__).resolve().parents[1]/'configs/paper_v1.json').read_text())
    account = {'id': 'PRIVATE_ACCOUNT', 'status': 'ACTIVE', 'trading_blocked': False,
               'account_blocked': False, 'trade_suspended_by_user': False, 'cash': '100000'}
    state = {'orders': {}, 'account_fingerprint': hashlib.sha256(account['id'].encode()).hexdigest(),
             'initial_broker_cash': 100000, 'halt': None}
    return state, config, account


def test_flat_reconciliation_is_private_and_read_only():
    state, cfg, account = fixture()
    before = deepcopy((state, cfg, account))
    result = assess(state, cfg, account, [], [])
    assert result['status'] == 'reconciliation_checks_passed'
    assert result['cash_difference_usd'] == 0 and result['sleeve_cash_usd'] == 2000
    assert 'PRIVATE' not in json.dumps(result)
    assert before == (state, cfg, account)


@pytest.mark.parametrize('field', ['trading_blocked', 'account_blocked', 'trade_suspended_by_user'])
@pytest.mark.parametrize('value', [True, None, 'false', 0, 'missing'])
def test_all_broker_restrictions_must_be_explicitly_false(field, value):
    state,cfg,a=fixture()
    if value=='missing':
        a.pop(field)
    else:
        a[field]=value
    result=assess(state,cfg,a,[],[])
    assert result['status']=='review_required'
    assert 'account_inactive_or_blocked' in result['issues']


@pytest.mark.parametrize('change,issue', [('cash','cash_ledger_mismatch'),('account','account_identity_mismatch'),
    ('blocked','account_inactive_or_blocked'),('short','unexpected_short_position'),
    ('unowned','unowned_open_order'),('nan','invalid_reconciliation_input'),
    ('orders','invalid_reconciliation_input'),('boolean','invalid_reconciliation_input')])
def test_failures_cannot_be_mistaken_for_flat_success(change, issue):
    state,cfg,a = fixture()
    positions=[]
    orders=[]
    if change=='cash':
        a['cash']='99999'
    elif change=='account':
        a['id']='OTHER_PRIVATE_ACCOUNT'
    elif change=='blocked':
        a['trading_blocked']=True
    elif change=='short':
        positions=[{'symbol':'SPY','qty':'-1','side':'short'}]
    elif change=='unowned':
        orders=[{'client_order_id':'PRIVATE_OTHER'}]
    elif change=='nan':
        a['cash']='NaN'
    elif change=='orders':
        state['orders']=[]
    elif change=='boolean':
        a['cash']=True
    result=assess(state,cfg,a,positions,orders)
    assert result['status']=='review_required' and issue in result['issues']
    assert 'PRIVATE' not in json.dumps(result)


def filled_entry():
    state, cfg, account = fixture()
    payload = dict(client_order_id='PRIVATE_ORDER', symbol='SPY', side='buy', type='limit',
                   time_in_force='day', qty='2', extended_hours=False, limit_price='600.00')
    order = dict(payload=payload, broker=dict(payload, status='filled', filled_qty='2',
                                             limit_price='600', filled_avg_price='600'))
    state['orders']['PRIVATE_ORDER'] = order
    account['cash'] = '98800'
    positions = [dict(symbol='SPY', qty='2', side='long')]
    return state, cfg, account, positions, order


def test_realistic_filled_intent_and_cost_stress():
    state, cfg, account, positions, order = filled_entry()
    result = assess(state, cfg, account, positions, [])
    assert result['status'] == 'reconciliation_checks_passed'
    assert result['sleeve_cash_usd'] == 800 and result['modeled_cost_usd'] == pytest.approx(.64)
    order['broker']['side'] = 'sell'
    assert 'invalid_reconciliation_input' in assess(state, cfg, account, [], [])['issues']


@pytest.mark.parametrize('target,field,value', [
    ('broker', 'qty', '2.0000000000000001'),
    ('broker', 'filled_qty', '2.0000000000000001'),
    ('broker', 'limit_price', '625'),
    ('broker', 'limit_price', '600.00000000000001'),
    ('payload', 'limit_price', None),
    ('broker', 'limit_price', 'missing'),
    ('broker', 'limit_price', False),
    ('broker', 'limit_price', 'NaN'),
    ('payload', 'extended_hours', True),
    ('broker', 'extended_hours', True),
    ('broker', 'extended_hours', 'missing'),
    ('broker', 'extended_hours', 0),
    ('broker', 'extended_hours', 'false'),
])
def test_matching_cash_and_inventory_do_not_excuse_changed_or_unverifiable_terms(target, field, value):
    state, cfg, account, positions, order = filled_entry()
    if value == 'missing':
        del order[target][field]
    else:
        order[target][field] = value
    before = deepcopy(state)
    result = assess(state, cfg, account, positions, [])
    assert result['status'] == 'review_required'
    assert state == before and 'PRIVATE' not in json.dumps(result)


@pytest.mark.parametrize('status,quantity', [('filled', '2'), ('canceled', '1')])
@pytest.mark.parametrize('price', ['601', '600.00000000000001'])
def test_entry_average_above_limit_requires_review_even_after_cancellation(status, quantity, price):
    state, cfg, account, positions, order = filled_entry()
    order['broker'].update(status=status, filled_qty=quantity, filled_avg_price=price)
    positions[0]['qty'] = quantity
    account['cash'] = str(100000 - int(quantity) * float(price))
    result = assess(state, cfg, account, positions, [])
    assert result['issues'] == ['average_fill_above_buy_limit']
    assert result['status'] == 'review_required'


def test_nonzero_fill_too_small_for_the_ledger_requires_review():
    state, cfg, account, _, order = filled_entry()
    order['broker'].update(status='canceled', filled_qty='1e-400')
    account['cash'] = '100000'
    result = assess(state, cfg, account, [], [])
    assert result['status'] == 'review_required'


@pytest.mark.parametrize('change', ['market_entry', 'fractional_entry', 'limit_exit', 'priced_market_exit', None])
def test_improved_partial_entry_then_market_sale_can_reconcile_only_on_registered_terms(change):
    state, cfg, account, _, order = filled_entry()
    order['broker'].update(status='canceled', filled_qty='1', filled_avg_price='599')
    sale = dict(client_order_id='PRIVATE_EXIT', symbol='SPY', side='sell', type='market',
                time_in_force='day', qty='1', extended_hours=False)
    if change == 'market_entry':
        for row in order.values():
            row.update(type='market', limit_price=None)
    elif change == 'fractional_entry':
        for row in order.values():
            row['qty'] = '1.5'
    elif change == 'limit_exit':
        sale.update(type='limit', limit_price='598')
    reply = dict(sale, status='filled', filled_qty='1', filled_avg_price='598')
    if change == 'priced_market_exit':
        reply['limit_price'] = '598'
    state['orders']['PRIVATE_EXIT'] = dict(payload=sale, broker=reply)
    account['cash'] = '99999'
    result = assess(state, cfg, account, [], [])
    assert result['status'] == ('review_required' if change else 'reconciliation_checks_passed')
    if not change:
        assert result['sleeve_cash_usd'] == 1999 and result['ledger_quantity'] == 0


@pytest.mark.parametrize('missing_terms', [True, False])
def test_unresolved_intent_is_not_retried_or_reported_success(missing_terms):
    state, cfg, account, _, order = filled_entry()
    del order['broker']
    if missing_terms:
        del order['payload']['limit_price'], order['payload']['extended_hours']
    account['cash'] = '100000'
    result = assess(state, cfg, account, [], [])
    assert result['pending_intents'] == 1 and 'unresolved_order_intents' in result['issues']


def test_wrapper_uses_reads_only_and_detects_concurrent_state_change(tmp_path):
    state,cfg,a=fixture()
    import cash_cow.paper.broker_audit as module
    source=Path(module.__file__).with_name('strategy.py').read_bytes()
    state['fingerprint']=hashlib.sha256(json.dumps(cfg,sort_keys=True).encode()+source).hexdigest()
    path=tmp_path/'state.json'
    path.write_text(json.dumps(state))
    before=path.read_bytes()
    class Client:
        def account(self):return a
        def positions(self):return []
        def open_orders(self):return []
    assert audit(tmp_path,cfg,Client())['status']=='reconciliation_checks_passed'
    assert path.read_bytes()==before
    class Changing(Client):
        def positions(self):
            state['initial_broker_cash']=99999
            path.write_text(json.dumps(state))
            return []
    assert 'reconciliation_state_changed_during_audit' in audit(tmp_path,cfg,Changing())['issues']


def test_transport_errors_hide_payloads(tmp_path):
    state,cfg,_=fixture()
    (tmp_path/'state.json').write_text(json.dumps(state))
    from cash_cow.paper.client import TransportError
    class Client:
        def account(self):raise TransportError('PRIVATE_RESPONSE_OR_SECRET')
    result=audit(tmp_path,cfg,Client())
    assert result['issues']==['reconciliation_unavailable'] and 'PRIVATE' not in json.dumps(result)


def configure_cli(tmp_path, monkeypatch, state, cfg, account, positions):
    class Client:
        def account(self):
            return account

        def positions(self):
            return positions

        def open_orders(self):
            return []

    # Exercise the real CLI, including the frozen strategy and read-only journal checks.
    source = Path(broker_audit.__file__).with_name("strategy.py").read_bytes()
    strategy = tmp_path / "cash_cow/paper/strategy.py"
    strategy.parent.mkdir(parents=True)
    strategy.write_bytes(source)
    state["fingerprint"] = hashlib.sha256(json.dumps(cfg, sort_keys=True).encode() + source).hexdigest()
    (tmp_path / "configs").mkdir()
    config = tmp_path / "configs/paper_v1.json"
    config.write_text(json.dumps(cfg))
    journal = tmp_path / "data/telemetry/paper_v1/state.json"
    journal.parent.mkdir(parents=True)
    journal.write_text(json.dumps(state))
    monkeypatch.setattr(broker_audit, "__file__", str(strategy.with_name("broker_audit.py")))
    monkeypatch.setattr(broker_audit, "PaperClient", Client)
    monkeypatch.setattr(sys, "argv", ["broker_audit", "--config", "paper_v1"])
    return config, journal, Client


def run_cli(capsys):
    code = broker_audit.main()
    output = capsys.readouterr()
    assert not output.err and "PRIVATE" not in output.out
    return code, json.loads(output.out)


@pytest.mark.parametrize("filled, reported, issue", [
    ("0", "0", "invalid_reconciliation_input"),
    ("0", "0.0000001", "position_ledger_mismatch"),
    ("0.000001", None, "position_ledger_mismatch"),
    ("1", "1.0000000000000001", "position_ledger_mismatch"),
    ("0.0000001", "1e-7", None),
])
def test_cli_reconciles_exact_fractional_inventory(tmp_path, monkeypatch, capsys, filled, reported, issue):
    state, cfg, account, positions, entry = filled_entry()
    entry["broker"].update(status="canceled", filled_qty=filled, filled_avg_price="600" if float(filled) else None)
    account["cash"] = str(100000 - 600 * float(filled))
    positions[0]["qty"] = reported
    inventory = positions if reported is not None else []
    _, journal, _ = configure_cli(tmp_path, monkeypatch, state, cfg, account, inventory)
    before = journal.read_bytes()
    code, report = run_cli(capsys)
    assert journal.read_bytes() == before
    assert code == (2 if issue else 0)
    assert report["issues"] == ([issue] if issue else [])


def test_cli_decimal_partial_fills_can_net_to_zero(tmp_path, monkeypatch, capsys):
    state, cfg, account, _, entry = filled_entry()
    entry["broker"].update(status="canceled", filled_qty="0.3")
    for cid, quantity in (("PRIVATE_EXIT_A", "0.1"), ("PRIVATE_EXIT_B", "0.2")):
        sale = dict(client_order_id=cid, symbol="SPY", side="sell", type="market",
                    time_in_force="day", qty=quantity, extended_hours=False)
        reply = dict(sale, status="filled", filled_qty=quantity, filled_avg_price="600")
        state["orders"][cid] = dict(payload=sale, broker=reply)
    account["cash"] = "100000"
    configure_cli(tmp_path, monkeypatch, state, cfg, account, [])
    code, report = run_cli(capsys)
    assert code == 0 and report["issues"] == []


@pytest.mark.parametrize("status, quantity, valid", [
    ("rejected", "1", False),
    ("rejected", "2", False),
    ("canceled", "2.0", False),
    ("expired", "2", False),
    ("filled", "0", False),
    ("filled", "1", False),
    ("rejected", "0", True),
    ("canceled", "0", True),
    ("expired", "0", True),
    ("canceled", "1", True),
    ("expired", "1", True),
    ("filled", "2.0", True),
])
def test_cli_checks_terminal_status_even_with_matching_totals(
    tmp_path, monkeypatch, capsys, status, quantity, valid
):
    state, cfg, account, positions, order = filled_entry()
    amount = float(quantity)
    order["broker"].update(status=status, filled_qty=quantity, filled_avg_price="600" if amount else None)
    account["cash"] = str(100000 - 600 * amount)
    positions[0]["qty"] = quantity

    _, journal, _ = configure_cli(tmp_path, monkeypatch, state, cfg, account, positions if amount else [])
    before = journal.read_bytes()
    code, report = run_cli(capsys)
    assert journal.read_bytes() == before
    assert code == (0 if valid else 2)
    assert report["status"] == ("reconciliation_checks_passed" if valid else "review_required")
    if valid:
        assert report["cash_difference_usd"] == 0
        assert report["ledger_quantity"] == amount
    else:
        assert report["issues"] == ["invalid_reconciliation_input"]
        assert report["sleeve_cash_usd"] is None and report["ledger_quantity"] is None


@pytest.mark.parametrize("entry_id, exit_id, valid", [
    ("abcdef00-0000-4000-8000-000000000001", "abcdef00-0000-4000-8000-000000000001", False),
    ("abcdef00-0000-4000-8000-000000000001", "ABCDEF00-0000-4000-8000-000000000001", False),
    ("abcdef00-0000-4000-8000-000000000001", "abcdef00-0000-4000-8000-000000000002", True),
    ("PRIVATE_ID", "PRIVATE_ID", False),
    ("PRIVATE_ID", "PRIVATE_id", True),
])
def test_cli_requires_distinct_broker_ids_even_for_a_flat_round_trip(
    tmp_path, monkeypatch, capsys, entry_id, exit_id, valid
):
    state, cfg, account, _, entry = filled_entry()
    entry["broker"]["id"] = entry_id
    sale = dict(client_order_id="PRIVATE_EXIT", symbol="SPY", side="sell", type="market",
                time_in_force="day", qty="2", extended_hours=False)
    reply = dict(sale, id=exit_id, status="filled", filled_qty="2", filled_avg_price="600")
    state["orders"]["PRIVATE_EXIT"] = dict(payload=sale, broker=reply)
    account["cash"] = "100000"

    _, journal, _ = configure_cli(tmp_path, monkeypatch, state, cfg, account, [])
    before = journal.read_bytes()
    code, report = run_cli(capsys)
    assert journal.read_bytes() == before
    assert all(value.lower() not in json.dumps(report).lower() for value in (entry_id, exit_id))
    if valid:
        assert code == 0 and report["status"] == "reconciliation_checks_passed"
        assert report["ledger_quantity"] == 0 and report["sleeve_cash_usd"] == 2000
    else:
        assert code == 2 and report["status"] == "review_required"
        assert report["issues"] == ["invalid_reconciliation_input"]
        assert report["ledger_quantity"] is None and report["sleeve_cash_usd"] is None


@pytest.mark.parametrize("field, value", [
    ("account", " \t"), ("client", ""), ("client", " \t"), ("client", " PRIVATE_ORDER"),
    ("broker", ""), ("broker", " \t"), ("broker", None), ("broker", 1), ("broker", "PRIVATE_ID "),
])
def test_cli_rejects_invalid_identifiers_even_when_references_match(
    tmp_path, monkeypatch, capsys, field, value
):
    state, cfg, account, positions, order = filled_entry()
    if field == "account":
        account["id"] = value
        state["account_fingerprint"] = hashlib.sha256(value.encode()).hexdigest()
    elif field == "client":
        state["orders"] = {value: order}
        order["payload"]["client_order_id"] = order["broker"]["client_order_id"] = value
    else:
        order["broker"]["id"] = value
    configure_cli(tmp_path, monkeypatch, state, cfg, account, positions)
    code, report = run_cli(capsys)
    assert code == 2 and report["status"] == "review_required"
    assert report["issues"] == ["invalid_reconciliation_input"]
    assert report["ledger_quantity"] is None and report["sleeve_cash_usd"] is None


@pytest.mark.parametrize("status, price", [
    ("canceled", "600"), ("expired", "600"), ("rejected", "600"),
    ("canceled", False), ("canceled", "0"), ("canceled", "missing"),
])
def test_cli_zero_fills_have_no_average_price(tmp_path, monkeypatch, capsys, status, price):
    state, cfg, account, _, order = filled_entry()
    order["broker"].update(status=status, filled_qty="0", filled_avg_price=price)
    if price == "missing":
        del order["broker"]["filled_avg_price"]
    account["cash"] = "100000"
    configure_cli(tmp_path, monkeypatch, state, cfg, account, [])
    code, report = run_cli(capsys)
    if price == "missing":
        assert code == 0 and report["status"] == "reconciliation_checks_passed"
        assert report["modeled_cost_usd"] == 0
    else:
        assert code == 2 and report["status"] == "review_required"
        assert report["issues"] == ["invalid_reconciliation_input"]
        assert report["ledger_quantity"] is None and report["modeled_cost_usd"] is None


@pytest.fixture
def filled_cli(tmp_path, monkeypatch):
    state, cfg, account, positions, _ = filled_entry()
    return configure_cli(tmp_path, monkeypatch, state, cfg, account, positions)


@pytest.mark.parametrize("file, original, replacement", [
    ("config", '"capital":', '"capital": 100, "capital":'),
    ("config", '"mode":', r'"m\u006fde": "PRIVATE", "mode":'),
    ("state", '"halt":', '"halt": "PRIVATE_HALT", "halt":'),
    ("state", '"orders": {', '"orders": {"PRIVATE_ORDER": null, '),
    ("state", '"filled_qty":', '"filled_qty": "0", "filled_qty":'),
    ("state", '"orders":', '"extra": NaN, "orders":'),
    ("state", '"orders":', '"extra": 1e999, "orders":'),
    ("config", '"capital":', '"extra": -Infinity, "capital":'),
])
def test_cli_rejects_ambiguous_or_unreadable_files_before_broker_reads(
    filled_cli, monkeypatch, capsys, file, original, replacement
):
    config, journal, client = filled_cli
    path = config if file == "config" else journal
    raw = path.read_text()
    assert original in raw
    invalid = raw.replace(original, replacement, 1)
    path.write_text(invalid)
    monkeypatch.setattr(client, "account", lambda self: pytest.fail("Unexpected broker read"))

    code, report = run_cli(capsys)
    assert code == 2 and report["status"] == "review_required"
    assert report["issues"] == ["configuration_unavailable" if file == "config" else "reconciliation_unavailable"]
    assert path.read_text() == invalid


@pytest.mark.parametrize("halt", ["missing", False, 0, "", "   ", [], {}, "PRIVATE_HALT"])
def test_cli_requires_explicit_null_for_a_clear_journal(filled_cli, capsys, halt):
    _, journal, _ = filled_cli
    state = json.loads(journal.read_text())
    if halt == "missing":
        del state["halt"]
    else:
        state["halt"] = halt
    journal.write_text(json.dumps(state))
    before = journal.read_bytes()
    code, report = run_cli(capsys)
    assert code == 2 and report["status"] == "review_required"
    assert report["issues"] == ["journal_halted" if halt == "PRIVATE_HALT" else "invalid_reconciliation_input"]
    assert journal.read_bytes() == before


@pytest.mark.parametrize("change, issue", [
    ("duplicate", "reconciliation_unavailable"),
    ("missing_halt", "reconciliation_state_changed_during_audit"),
    ("changed_type", "reconciliation_state_changed_during_audit"),
    ("heartbeat", None),
])
def test_cli_rechecks_evidence_without_blocking_heartbeat_updates(
    filled_cli, monkeypatch, capsys, change, issue
):
    _, journal, client = filled_cli

    def open_orders(self):
        state = json.loads(journal.read_text())
        if change == "duplicate":
            journal.write_text('{"halt": "PRIVATE_HALT", ' + json.dumps(state)[1:])
        else:
            if change == "missing_halt":
                del state["halt"]
            elif change == "changed_type":
                state["orders"]["PRIVATE_ORDER"]["broker"]["extended_hours"] = 0
            else:
                state["last_event"] = {"kind": "heartbeat"}
            journal.write_text(json.dumps(state, sort_keys=True, indent=2))
        return []

    monkeypatch.setattr(client, "open_orders", open_orders)
    code, report = run_cli(capsys)
    assert code == (2 if issue else 0)
    assert report["status"] == ("review_required" if issue else "reconciliation_checks_passed")
    assert report["issues"] == ([issue] if issue else [])


@pytest.mark.parametrize("initial, cash, price, issue", [
    (5000, "3800.02", "600", None),
    (5000, "3799.98", "600", None),
    (5000, "3800.0200000000001", "600", "cash_ledger_mismatch"),
    (5000, "3799.9799999999999", "600", "cash_ledger_mismatch"),
    (5000, "3799.98", "599.99999999999999", "cash_ledger_mismatch"),
    (100000, "98800.02", "600", "runner_cash_tolerance_exceeded"),
])
def test_cli_checks_exact_cash_and_preserves_runner_guard(
    tmp_path, monkeypatch, capsys, initial, cash, price, issue
):
    state, cfg, account, positions, entry = filled_entry()
    state["initial_broker_cash"] = initial
    account["cash"] = cash
    entry["broker"]["filled_avg_price"] = price
    _, journal, _ = configure_cli(tmp_path, monkeypatch, state, cfg, account, positions)
    before = journal.read_bytes()

    code, report = run_cli(capsys)
    assert journal.read_bytes() == before
    assert code == (2 if issue else 0)
    assert report["issues"] == ([issue] if issue else [])
    if issue == "cash_ledger_mismatch":
        assert abs(report["cash_difference_usd"]) > .02
    else:
        assert abs(report["cash_difference_usd"]) == .02


@pytest.mark.parametrize('limit,invalid', [('100', False), ('0', True), (None, True)])
def test_unanswered_entry_checks_terms_and_remains_pending(tmp_path, monkeypatch, capsys, limit, invalid):
    state, cfg, account, _, order = filled_entry()
    del order['broker']
    order['payload']['limit_price'] = limit
    account['cash'] = '100000'
    _, journal, _ = configure_cli(tmp_path, monkeypatch, state, cfg, account, [])
    before = journal.read_bytes()
    code, report = run_cli(capsys)
    assert code == 2 and report['pending_intents'] == 1
    assert 'unresolved_order_intents' in report['issues']
    assert ('unregistered_order_terms' in report['issues']) is invalid
    assert journal.read_bytes() == before


@pytest.mark.parametrize("case,issue", [
    ("exact", None), ("round_up", None), ("future_boundary", None), ("age_boundary", None),
    ("higher_limit", "entry_limit_quote_mismatch"), ("subcent", "entry_limit_quote_mismatch"),
    ("crossed", "invalid_entry_quote"), ("missing", "invalid_entry_quote"),
    ("wide", "entry_spread_exceeded"), ("late", "entry_quote_time_mismatch"),
    ("future", "entry_quote_time_mismatch"), ("private", "invalid_entry_quote"),
    ("no_reply", "entry_limit_quote_mismatch"),
])
def test_cli_cross_checks_saved_entry_quote_even_when_broker_agrees(
    tmp_path, monkeypatch, capsys, case, issue
):
    state, cfg, account, positions, order = filled_entry()
    quote = dict(bp="599.99", ap="600", t="2026-11-05T15:55:00Z")
    order.update(created_at="2026-11-05T15:55:05Z", reference_quote=quote)
    price = "600.12"
    if case == "round_up":
        quote["ap"] = "600.01"
        price = "600.14"
    elif case in ("higher_limit", "no_reply"):
        price = "601"
    elif case == "subcent":
        price = "600.12000000000000001"
    elif case == "crossed":
        quote["bp"] = "601"
    elif case == "wide":
        quote["bp"] = "595"
    elif case == "private":
        quote["t"] = "PRIVATE_CLOCK"
    elif case == "missing":
        del order["reference_quote"]
    elif case in ("future", "future_boundary"):
        quote["t"] = "2026-11-05T15:55:10" + (".000000001Z" if case == "future" else "Z")
    elif case in ("late", "age_boundary"):
        quote["t"] = ("2026-11-05T15:54:04.999999999Z" if case == "late" else "2026-11-05T15:54:05Z")
    order["payload"]["limit_price"] = order["broker"]["limit_price"] = price
    if case == "no_reply":
        del order["broker"]
        positions = []
        account["cash"] = "100000"
    _, journal, _ = configure_cli(tmp_path, monkeypatch, state, cfg, account, positions)
    before = journal.read_bytes()
    code, report = run_cli(capsys)
    assert journal.read_bytes() == before
    assert code == (2 if issue else 0)
    assert report["pending_intents"] == int(case == "no_reply")
    assert report["issues"] == sorted(([issue] if issue else []) +
                                      (["unresolved_order_intents"] if case == "no_reply" else []))
