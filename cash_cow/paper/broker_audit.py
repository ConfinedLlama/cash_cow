"""Read-only paper reconciliation with sanitized output; never repairs state.

All network calls are GETs through the fixed paper client. This is a sequential
snapshot, not a broker transaction or permission to trade.
"""
import argparse
import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path
from uuid import UUID

from ..evidence_json import decode_object
from ..packet_research.clocks import provider_timestamp, timestamp
from .client import APIError, PaperClient, TransportError
from .runner import TERMINAL, totals, validate_config

CORE_FIELDS = ('fingerprint', 'account_fingerprint', 'initial_broker_cash', 'orders', 'halt')


def finite(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError('invalid_number')
    result = float(value)
    if not math.isfinite(result):
        raise ValueError('invalid_number')
    return result


def _identifier(value):
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError('invalid_identifier')
    return value


def _broker_identity(value):
    # Compare UUIDs by value while keeping opaque identifiers case-sensitive.
    identifier = _identifier(value)
    try:
        return UUID(identifier)
    except ValueError:
        return identifier


def _core_snapshot(state):
    # Dict equality treats False and 0 as equal. Preserve types and missing keys
    # while ignoring key order, whitespace and unrelated heartbeat updates.
    return json.dumps({k: state[k] for k in CORE_FIELDS if k in state}, sort_keys=True)


def _execution_number(value):
    """Keep the original decimal precision when comparing order terms."""
    ledger_value = finite(value)
    exact = Decimal(str(value))
    if ledger_value == 0 and exact:
        raise ValueError('ledger_number_underflow')
    return exact


def _legacy_terms(payload, broker):
    # Only the offline scorecard permits minimal records. Any supplied
    # pricing or hours field requires full checks, even before a reply.
    return all('extended_hours' not in row and 'limit_price' not in row
               for row in (payload, broker) if row is not None)


def _intent_issues(payload, requested):
    buy = payload['side'] == 'buy'
    if payload['type'] != ('limit' if buy else 'market') or payload.get('extended_hours') is not False:
        return ['unregistered_order_terms']
    if buy:
        try:
            limit = _execution_number(payload.get('limit_price'))
        except (ValueError, ArithmeticError):
            # Preserve the unresolved count even if an intent lacks a valid limit.
            return ['unregistered_order_terms']
        if limit <= 0 or requested != requested.to_integral_value():
            return ['unregistered_order_terms']
    elif payload.get('limit_price') is not None:
        return ['unregistered_order_terms']
    return []


def _execution_issues(payload, broker, *, allow_legacy_terms):
    """Enforce cumulative fills independently of optional legacy pricing terms."""
    issues = []
    requested = _execution_number(payload['qty'])
    filled = _execution_number(broker['filled_qty'])
    if _execution_number(broker['qty']) != requested or not 0 <= filled <= requested:
        raise ValueError('invalid_fill')
    status = broker['status']
    if status == 'filled' and filled != requested:
        raise ValueError('Filled status disagrees with cumulative quantity')
    if ((status == 'rejected' and filled != 0)
            or (status in ('canceled', 'expired') and filled == requested)):
        raise ValueError('terminal_fill_quantity_mismatch')
    if status == 'partially_filled' and not 0 < filled < requested:
        issues.append('partial_fill_quantity_mismatch')
    if not status or status != status.strip():
        issues.append('invalid_status')
    if filled:
        price = _execution_number(broker['filled_avg_price'])
        if price <= 0:
            raise ValueError('invalid_price')
    elif broker.get('filled_avg_price') is not None:
        raise ValueError('price_without_fill')

    if allow_legacy_terms and _legacy_terms(payload, broker):
        return issues

    issues.extend(_intent_issues(payload, requested))
    buy = payload['side'] == 'buy'
    if buy:
        limit = _execution_number(payload['limit_price'])

    if broker.get('extended_hours') is not False:
        issues.append('broker_hours_mismatch')
    if buy:
        if _execution_number(broker['limit_price']) != limit:
            issues.append('broker_limit_mismatch')
    elif broker.get('limit_price') is not None:
        issues.append('unexpected_market_order_limit')

    if filled and buy and price > limit:
        issues.append('average_fill_above_buy_limit')
    return issues


def checked_orders(orders, *, allow_legacy_terms=False):
    """Yield each intent and any term issues after checking identity and quantities."""
    if not isinstance(orders, dict):
        raise ValueError('Malformed order ledger')
    broker_ids = set()
    for cid, order in orders.items():
        _identifier(cid)
        payload = order['payload']
        if (payload['client_order_id'] != cid or payload['symbol'] != 'SPY'
                or payload['side'] not in {'buy', 'sell'} or payload['type'] not in {'market', 'limit'}
                or payload['time_in_force'] != 'day' or finite(payload['qty']) <= 0):
            raise ValueError('Invalid intent')
        broker = order.get('broker')
        if broker is None:
            legacy = allow_legacy_terms and _legacy_terms(payload, broker)
            yield order, [] if legacy else _intent_issues(payload, _execution_number(payload['qty']))
            continue
        if not isinstance(broker, dict):
            raise ValueError('invalid_order')
        if any(broker.get(k) != payload[k] for k in ('client_order_id', 'symbol', 'side', 'type', 'time_in_force')):
            raise ValueError('intent_response_mismatch')
        # Older snapshots can omit the broker ID. When present, it must
        # identify one order only, even if the fills net to zero.
        if 'id' in broker:
            broker_id = _broker_identity(broker['id'])
            if broker_id in broker_ids:
                raise ValueError('duplicate_broker_id')
            broker_ids.add(broker_id)
        if not isinstance(broker['status'], str):
            raise ValueError('invalid_status')
        yield order, _execution_issues(payload, broker, allow_legacy_terms=allow_legacy_terms)


def _entry_quote_issues(order, config):
    """Check the runner's saved submission quote independently of the broker echo."""
    payload = order['payload']
    if payload['side'] != 'buy':
        return []
    # Legacy fixtures may lack both fields. Once either is present a partial
    # snapshot cannot establish the submission price or the clock boundary.
    if 'created_at' not in order and 'reference_quote' not in order:
        return []
    try:
        quote = order['reference_quote']
        bid, ask = (Fraction(_execution_number(quote[k])) for k in ('bp', 'ap'))
        if not 0 < bid <= ask:
            return ['invalid_entry_quote']
        instant, tail = provider_timestamp(quote['t'])
        elapsed = timestamp(order['created_at']) - instant
        age_ns = (elapsed // timedelta(microseconds=1)) * 1000 - tail
        limit = Fraction(_execution_number(payload['limit_price']))
    except (LookupError, ValueError, ArithmeticError, TypeError):
        return ['invalid_entry_quote']

    issues = []
    if not -5_000_000_000 <= age_ns <= Fraction(str(config['max_quote_age_seconds'])) * 10**9:
        issues.append('entry_quote_time_mismatch')
    if 20000 * (ask - bid) > Fraction(str(config['max_spread_bps'])) * (ask + bid):
        issues.append('entry_spread_exceeded')
    buffer = Fraction(str(config['entry_limit_buffer_bps'])) / 10000
    if limit * 100 != math.ceil(ask * (1 + buffer) * 100):
        issues.append('entry_limit_quote_mismatch')
    return issues


def assess(state, config, account, positions, open_orders):
    """Validate snapshots without returning identifiers or raw broker fields."""
    result = {'status': 'review_required', 'issues': [], 'identity_matches': None,
              'position_count': None, 'open_order_count': None, 'pending_intents': None,
              'cash_difference_usd': None, 'sleeve_cash_usd': None,
              'ledger_quantity': None, 'modeled_cost_usd': None}
    issues = result['issues']
    try:
        validate_config(config)
        if config['symbol'] != 'SPY' or config['mode'] != 'paper':
            raise ValueError('config')
        if not isinstance(state, dict) or not isinstance(state['orders'], dict):
            raise ValueError('state')
        account_id = _identifier(account['id'])
        result['identity_matches'] = hashlib.sha256(account_id.encode()).hexdigest() == state['account_fingerprint']
        if not result['identity_matches']:
            issues.append('account_identity_mismatch')
        if account['status'] != 'ACTIVE' or any(
            account.get(field) is not False
            for field in ('trading_blocked', 'account_blocked', 'trade_suspended_by_user')
        ):
            issues.append('account_inactive_or_blocked')
        halt = state['halt']
        if halt is not None:
            if not isinstance(halt, str) or not halt.strip():
                raise ValueError('invalid_halt')
            issues.append('journal_halted')
        if not isinstance(positions, list) or not isinstance(open_orders, list):
            raise ValueError('inventories')
        result['position_count'], result['open_order_count'] = len(positions), len(open_orders)
        if len(open_orders) >= 500:
            issues.append('open_inventory_may_be_truncated')
        pending = 0
        # Net the original decimal fills exactly. A tolerance for the runner's
        # floating-point totals must never hide an unrecorded fractional share.
        net_fills = Fraction()
        net_spend = Fraction()
        for order, order_issues in checked_orders(state['orders']):
            issues.extend(order_issues)
            issues.extend(_entry_quote_issues(order, config))
            broker = order.get('broker')
            if broker is not None:
                filled = Fraction(_execution_number(broker['filled_qty']))
                if filled:
                    signed = filled if broker['side'] == 'buy' else -filled
                    net_fills += signed
                    net_spend += signed * Fraction(_execution_number(broker['filled_avg_price']))
            if broker is None or broker['status'] not in TERMINAL:
                pending += 1
        result['pending_intents'] = pending
        if pending:
            issues.append('unresolved_order_intents')
        cash, qty, cost = totals(state, config['capital'])
        actual = Fraction()
        if len(positions) > 1:
            issues.append('unexpected_position_inventory')
        for position in positions:
            if position['symbol'] != 'SPY':
                issues.append('unowned_position')
            amount = Fraction(_execution_number(position['qty']))
            if not amount:
                raise ValueError('zero_size_position')
            if amount < 0 or position.get('side') != 'long':
                issues.append('unexpected_short_position')
            actual += amount
        if actual != net_fills or abs(float(actual) - qty) > 1e-6:
            issues.append('position_ledger_mismatch')
        for order in open_orders:
            cid = order['client_order_id']
            if cid not in state['orders']:
                issues.append('unowned_open_order')
                continue
            if order != state['orders'][cid].get('broker'):
                # Conservative: changed fills/status require a fresh audit after
                # the runner reconciles; this tool never accepts broker updates.
                issues.append('open_order_snapshot_mismatch')
        if open_orders:
            issues.append('open_orders_require_review')
        initial = _execution_number(state['initial_broker_cash'])
        if initial < _execution_number(config['capital']):
            raise ValueError('invalid_initial_cash')
        # Check the two-cent boundary before rounding for JSON. Preserve a
        # separate warning if the frozen runner's float math alone blocks it.
        reported = _execution_number(account['cash'])
        difference = Fraction(reported) - Fraction(initial) + net_spend
        runner_difference = float(reported) - (float(initial) + cash - config['capital'])
        if not all(math.isfinite(v) for v in (cash, qty, cost, difference, runner_difference)):
            raise ValueError('nonfinite_reconciliation')
        if abs(difference) > Fraction(2, 100):
            issues.append('cash_ledger_mismatch')
        elif abs(runner_difference) > .02:
            issues.append('runner_cash_tolerance_exceeded')
        result.update(cash_difference_usd=float(difference), sleeve_cash_usd=cash,
                      ledger_quantity=qty, modeled_cost_usd=cost)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, InvalidOperation):
        issues.append('invalid_reconciliation_input')
    result['issues'] = sorted(set(issues))
    result['status'] = 'review_required' if issues else 'reconciliation_checks_passed'
    return result


def audit(directory, config, client=None):
    directory = Path(directory)
    now = datetime.now(timezone.utc)
    try:
        raw = (directory/'state.json').read_bytes()
        state = decode_object(raw)
        strategy = Path(__file__).with_name('strategy.py').read_bytes()
        if config.get('ai'):
            strategy += Path(__file__).with_name('ai.py').read_bytes()
        config_bytes = json.dumps(config, sort_keys=True, allow_nan=False).encode()
        frozen = hashlib.sha256(config_bytes + strategy).hexdigest()
        client = client or PaperClient()
        account, positions, orders = client.account(), client.positions(), client.open_orders()
        result = assess(state, config, account, positions, orders)
        if state.get('fingerprint') != frozen:
            result['issues'].append('frozen_configuration_mismatch')
        after = decode_object((directory/'state.json').read_bytes())
        if _core_snapshot(state) != _core_snapshot(after):
            result['issues'].append('reconciliation_state_changed_during_audit')
        if result['issues']:
            result['status'] = 'review_required'
        result['state_sha256'] = hashlib.sha256(raw).hexdigest()
        result['configuration_sha256'] = hashlib.sha256(config_bytes).hexdigest()
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, APIError, TransportError):
        result = {'status': 'review_required', 'issues': ['reconciliation_unavailable']}
    result['started_at'] = now.isoformat()
    result['as_of'] = datetime.now(timezone.utc).isoformat()
    result['limits'] = 'Sequential read-only paper snapshots; concurrent broker changes remain possible. No state repair, order submission, funded trading or complete-session/performance certification. Modeled costs are not broker fees.'
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', choices=('paper_ai_v1', 'paper_v1'), default='paper_ai_v1')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    try:
        config = decode_object((root/'configs'/f'{args.config}.json').read_bytes())
        result = audit(root/'data/telemetry'/args.config, config)
    except (OSError, ValueError, RecursionError):
        result = {'status': 'review_required', 'issues': ['configuration_unavailable']}
    print(json.dumps(result, indent=2))
    return 2 if result['status'] == 'review_required' else 0


if __name__ == '__main__':
    raise SystemExit(main())
