"""Read-only paper scorecard; reference prices are never trading inputs."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_FLOOR
import hashlib
import json
import math
from pathlib import Path
from zoneinfo import ZoneInfo

from cash_cow.daily_report import load_performance
from cash_cow.evidence_json import decode_object
from cash_cow.packet_research.clocks import provider_timestamp, timestamp
from .client import PaperClient, iso
from . import attendance, decision_audit, health
from .broker_audit import finite
from .ai import SCHEMA

ROOT = Path(__file__).resolve().parents[2]
NY = ZoneInfo('America/New_York')
START, END = date(2026, 11, 4), date(2026, 12, 2)
SOURCE = 'Alpaca GET /v2/stocks/bars; SPY; 1Min; iex; raw'


def execution_counts(state, capital=2000, max_quote_age_seconds=60):
    """Count cumulative order fills once, never count repeated polling as fills."""
    capital, max_quote_age_seconds = finite(capital), finite(max_quote_age_seconds)
    if capital <= 0 or max_quote_age_seconds <= 0:
        raise ValueError('Invalid execution measurement configuration')
    orders = state['orders']
    if not isinstance(orders, dict):
        raise ValueError('Malformed order ledger')
    result = {'durable_intents': len(orders), 'broker_responses': 0,
              'orders_with_fills': 0, 'filled_buy_orders': 0, 'filled_sell_orders': 0,
              'filled_buy_quantity': 0.0, 'filled_sell_quantity': 0.0,
              'filled_notional_usd': 0.0, 'modeled_fill_cost_usd': 0.0,
              'orders_with_usable_reference_quote': 0,
              'orders_without_usable_reference_quote': 0}
    shortfall, reference_notional = 0.0, 0.0
    for cid, order in orders.items():
        payload = order['payload']
        side = payload['side']
        requested = finite(payload['qty'])
        if (side not in ('buy', 'sell') or requested <= 0 or payload['client_order_id'] != cid
                or payload['symbol'] != 'SPY' or payload['type'] not in ('limit', 'market')
                or payload['time_in_force'] != 'day'):
            raise ValueError('Invalid intent')
        broker = order.get('broker')
        if broker is None:
            continue  # Intent persisted before POST is not an acknowledged order.
        if any(broker.get(k) != payload[k] for k in ('client_order_id', 'side', 'symbol', 'type', 'time_in_force')):
            raise ValueError('Intent and broker response disagree')
        filled = finite(broker['filled_qty'])
        if not 0 <= filled <= requested or finite(broker['qty']) != requested:
            raise ValueError('Invalid cumulative fill')
        if not isinstance(broker.get('status'), str) or not broker['status']:
            raise ValueError('Missing broker status')
        if broker['status'] == 'filled' and filled != requested:
            raise ValueError('Filled status disagrees with cumulative quantity')
        result['broker_responses'] += 1
        if filled:
            price = finite(broker['filled_avg_price'])
            if price <= 0:
                raise ValueError('Invalid fill price')
            result['orders_with_fills'] += 1
            result[f'filled_{side}_orders'] += 1
            result[f'filled_{side}_quantity'] += filled
            result['filled_notional_usd'] += filled * price
            result['modeled_fill_cost_usd'] += max(.40, .0035*filled) + .0002*filled*price
            # Report only against an actual saved, fresh submission quote.
            # Cumulative average fills count once, including canceled partials.
            try:
                quote = order['reference_quote']
                bid, ask = finite(quote['bp']), finite(quote['ap'])
                instant, tail_ns = provider_timestamp(quote['t'])
                age = (timestamp(order['created_at']) - instant).total_seconds() - tail_ns / 1e9
                if not 0 < bid <= ask or not -5 <= age <= max_quote_age_seconds:
                    raise ValueError('Invalid reference quote')
                reference_price = ask if side == 'buy' else bid
            except (KeyError, ValueError, TypeError, AttributeError):
                result['orders_without_usable_reference_quote'] += 1
            else:
                result['orders_with_usable_reference_quote'] += 1
                shortfall += filled * (price-reference_price) * (1 if side == 'buy' else -1)
                reference_notional += filled * reference_price
    if not all(math.isfinite(v) for v in (shortfall, reference_notional, result['filled_notional_usd'], result['modeled_fill_cost_usd'])):
        raise ValueError('Nonfinite execution aggregate')
    result['gross_turnover_fraction_of_initial_capital'] = result['filled_notional_usd']/capital
    result['signed_quote_shortfall_bps'] = shortfall/reference_notional*10000 if reference_notional else None
    return result


def session_decisions(decisions, day):
    """Join validated unique records, never repeated polls or setup requests."""
    unavailable = {'status': 'unavailable', 'unique_records': None,
                   'record_statuses': None, 'completed_actions': None}
    try:
        if (decisions['status'] != 'integrity_checks_passed' or decisions['errors'] != {}
                or date.fromisoformat(day).isoformat() != day):
            return unavailable
        counts = decisions['by_session'].get(day, {})
        statuses = ('pending', 'failed', 'completed')
        actions = tuple(SCHEMA['properties']['action']['enum'])
        if not isinstance(counts, dict) or not counts.keys() <= set(statuses+actions):
            return unavailable
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in counts.values()):
            return unavailable
        if sum(counts.get(k, 0) for k in actions) != counts.get('completed', 0):
            return unavailable
        return {'status': 'integrity_checked',
                'unique_records': sum(counts.get(k, 0) for k in statuses),
                'record_statuses': {k: counts.get(k, 0) for k in statuses},
                'completed_actions': {k: counts.get(k, 0) for k in actions}}
    except (KeyError, ValueError, TypeError, AttributeError):
        return unavailable


def interval(row):
    day = date.fromisoformat(row['date'])
    if not START <= day <= END:
        raise ValueError('Outside registered paper reference window')
    if row['open'] != '09:30' or row['close'] not in ('13:00', '16:00'):
        raise ValueError('Unrecognized regular-session clock values')
    opening = datetime.fromisoformat(f"{day}T{row['open']}").replace(tzinfo=NY)
    closing = datetime.fromisoformat(f"{day}T{row['close']}").replace(tzinfo=NY)
    if opening.hour != 9 or opening.minute != 30 or not opening < closing:
        raise ValueError('Invalid regular session')
    if closing.hour not in (13, 16) or closing.minute != 0:
        raise ValueError('Unrecognized session close')
    return opening, closing


def reference(row, bars):
    """Independent USD 2,000 day; missing boundaries never become zero return."""
    opening, closing = interval(row)
    if not isinstance(bars, list):
        raise ValueError('Invalid reference bars')
    indexed = {}
    for bar in bars:
        at = timestamp(bar['t'])
        if at in indexed or not opening <= at < closing or at.second or at.microsecond:
            raise ValueError('Duplicate or out-of-session minute')
        for field in ('o', 'h', 'l', 'c', 'v'):
            value = bar[field]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError('Invalid bar number')
        if not 0 < bar['l'] <= min(bar['o'], bar['c']) <= max(bar['o'], bar['c']) <= bar['h'] or bar['v'] <= 0:
            raise ValueError('Invalid bar range or volume')
        indexed[at] = bar
    expected_minutes = int((closing - opening).total_seconds() // 60)
    coverage = {'minute_count': len(indexed), 'expected_minute_count': expected_minutes,
                'missing_minute_count': expected_minutes - len(indexed)}
    last = closing - timedelta(minutes=1)
    if opening not in indexed or last not in indexed:
        return {'status': 'missing_boundary_minutes', 'return': None, 'modeled_cost_usd': None, **coverage}
    entry, exit_price = Decimal(str(indexed[opening]['o'])), Decimal(str(indexed[last]['c']))
    qty = int((Decimal('1899') / entry).to_integral_value(rounding=ROUND_FLOOR))

    def fee(price):
        return max(Decimal('.40'), Decimal('.0035') * qty) + Decimal('.0002') * qty * price

    cost = fee(entry) + fee(exit_price) if qty else Decimal(0)
    pnl = qty * (exit_price - entry) - cost
    return {'status': 'reference_available', 'return': float(pnl / 2000),
            'modeled_cost_usd': float(cost), 'quantity': qty,
            **coverage}


def fetch(client, now):
    """GET only; entire bounded evaluation window, no tuning or order calls."""
    end = min(now.astimezone(NY).date(), END)
    if end < START:
        raise ValueError('Trial has not started')
    calendar = client.request('GET', '/v2/calendar', params={'start': str(START), 'end': str(end)})
    days, seen = [], set()
    for row in calendar:
        opening, closing = interval(row)
        if row['date'] in seen or (days and row['date'] <= days[-1]['calendar']['date']):
            raise ValueError('Calendar must be unique and ordered')
        seen.add(row['date'])
        if closing + timedelta(minutes=15) > now:
            continue
        response = client.request('GET', '/v2/stocks/bars', data=True, params={
            'symbols': 'SPY', 'timeframe': '1Min', 'feed': 'iex', 'adjustment': 'raw',
            'start': iso(opening), 'end': iso(closing-timedelta(microseconds=1)),
            'limit': 10000, 'sort': 'asc',
        })
        # A single SPY session contains at most 390 minute bars. Refuse a
        # truncated/unexpected response rather than accepting partial pages.
        if response.get('next_page_token'):
            raise ValueError('Unexpected paginated single-session response')
        bars = (response.get('bars') or {}).get('SPY', []) or []
        reference(row, bars)
        days.append({'calendar': row, 'bars': bars, 'received_at': iso(datetime.now(timezone.utc))})
    return {'version': 1, 'source': SOURCE, 'requested_at': iso(now), 'sessions': days}


def evaluate(snapshot, session_rows, now, calendar):
    # An independent full calendar keeps a day visible even when BOTH prices
    # and accounting are missing. Never infer the denominator from observations.
    scheduled = attendance.calendar_sessions(calendar, str(START), 20, now)
    if scheduled[-1][0] != str(END):
        raise ValueError('Calendar changed the registered window; review before extending')
    expected = {day: (opened, closed) for day, opened, closed in scheduled if closed <= now}
    if (type(snapshot.get('version')) is not int or snapshot['version'] != 1
            or snapshot.get('source') != SOURCE or not isinstance(snapshot.get('sessions'), list)):
        raise ValueError('Unrecognized reference snapshot')
    requested = timestamp(snapshot['requested_at'])
    if requested > now:
        raise ValueError('Future snapshot')
    refs, last_day = {}, None
    for item in snapshot['sessions']:
        row = item['calendar']
        day = row['date']
        opened, closing = interval(row)
        if day not in expected or (opened, closing) != expected[day]:
            raise ValueError('Reference interval disagrees with independent calendar')
        receipt = timestamp(item['received_at'])
        if closing + timedelta(minutes=15) > requested or not requested <= receipt <= now:
            raise ValueError('Reference was not a completed-session observation')
        if last_day and day <= last_day:
            raise ValueError('Duplicate or unordered snapshot session')
        last_day = day
        refs[day] = reference(row, item['bars'])
    exports = {r['session_date']: r for r in session_rows}
    if len(exports) != len(session_rows):
        raise ValueError('Duplicate paper session')
    if not exports.keys() <= expected.keys():
        raise ValueError('Accounting contains a nonelapsed or out-of-window session')
    for row in session_rows:
        if finite(row['opening_nav']) <= 0 or finite(row['closing_nav']) <= 0:
            raise ValueError('Invalid accounting NAV')
    result = []
    for day in expected:
        row = exports.get(day)
        result.append({'session_date': day,
                       'paper_accounting_return': row['closing_nav']/row['opening_nav']-1 if row else None,
                       'cash_reference_return': 0.0,
                       'spy_reference': refs.get(day, {'status': 'missing_calendar_session', 'return': None})})
    return result


def verify_decision_manifest(directory, decisions, health_hashes):
    """Rebuild the decision audit's relative-path digest with the shared journal and ledger."""
    folder = directory/'ai_decisions'
    if folder.is_dir() != ('missing_decision_directory' not in decisions['errors']):
        raise ValueError()
    manifest = {name: health_hashes[name] for name in ('events.jsonl', 'ai_subscription_usage.json')
                if name in health_hashes}
    for path in folder.glob('*.json'):
        manifest[str(path.relative_to(directory))] = hashlib.sha256(path.read_bytes()).hexdigest()
    digest = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    if digest != decisions['manifest_sha256']:
        raise ValueError()


def verify_reporting_evidence(directory, performance, operating, coverage, state_raw, exported,
                              decisions, input_files):
    """Refuse observed snapshot changes; no locks, repairs or atomicity claim."""
    state_hash = hashlib.sha256(state_raw).hexdigest()
    export_hash = hashlib.sha256(exported).hexdigest()
    try:
        state_hashes = (
            performance['coverage']['state_sha256'],
            operating['source_sha256']['state.json'],
            coverage['state_sha256'],
            coverage['health_source_sha256']['state.json'],
        )
        health_hashes = operating['source_sha256']
        if (any(value != state_hash for value in state_hashes)
                or performance['sha256'] != export_hash
                or 'events.jsonl' not in health_hashes
                or health_hashes != coverage['health_source_sha256']
                or any(issue != 'elapsed_sessions_require_review' for issue in coverage['issues'])):
            raise ValueError()
        verify_decision_manifest(directory, decisions, health_hashes)
        # Stable missing optional inputs still permit reporting losses. A newly
        # present ledger or news file would instead mix different observations.
        for name in ('ai_subscription_usage.json', 'news/status.json'):
            if name not in health_hashes and (directory/name).exists():
                raise ValueError()
        for name, expected in {**health_hashes, 'sessions.json': export_hash}.items():
            if hashlib.sha256((directory/name).read_bytes()).hexdigest() != expected:
                raise ValueError()
        for path, original in input_files:
            if path.read_bytes() != original:
                raise ValueError()
    except (OSError, KeyError, TypeError, ValueError):
        raise ValueError('Scorecard evidence changed or is unverifiable; retry or reconcile') from None


def build_report(path, calendar_path, root=ROOT, now=None):
    """Recompute the existing scorecard offline from saved source evidence."""
    now = now or datetime.now(timezone.utc)
    calendar_raw = Path(calendar_path).read_bytes()
    calendar = decode_object(calendar_raw)
    attendance.calendar_sessions(calendar, str(START), 20, now)
    path, root = Path(path), Path(root)
    raw = path.read_bytes()
    snapshot = decode_object(raw)
    directory = root/'data/telemetry/paper_ai_v1'
    config_path = root/'configs/paper_ai_v1.json'
    config_raw = config_path.read_bytes()
    cfg = decode_object(config_raw)
    performance = load_performance(directory/'sessions.json', now.astimezone(NY).date(), directory/'state.json')
    exported = (directory/'sessions.json').read_bytes()
    if hashlib.sha256(exported).hexdigest() != performance['sha256']:
        raise ValueError('Accounting export changed during read; retry')
    decisions = decision_audit.audit(directory, cfg, now=now)
    operating = health.audit(directory, now=now)
    state_raw = (directory/'state.json').read_bytes()
    executions = execution_counts(decode_object(state_raw), cfg['capital'], cfg['max_quote_age_seconds'])
    rows = evaluate(snapshot, decode_object(exported)['sessions'], now, calendar)
    coverage = attendance.audit(directory, calendar, str(START), now=now)
    coverage_by_day = {row['date']: row['status'] for row in coverage['sessions']}
    for row in rows:
        row['coverage'] = coverage_by_day[row['session_date']]
        row['ai_decisions'] = session_decisions(decisions, row['session_date'])
    inputs = ((Path(calendar_path), calendar_raw), (path, raw), (config_path, config_raw))
    verify_reporting_evidence(directory, performance, operating, coverage, state_raw, exported,
                              decisions, inputs)
    return {'version': 'scorecard_v1.4', 'as_of': iso(now),
        'reference_source_sha256': hashlib.sha256(raw).hexdigest(),
        'calendar_source_sha256': hashlib.sha256(calendar_raw).hexdigest(),
        'attendance': coverage,
        'paper_performance': performance, 'decisions': decisions,
        'executions': executions, 'execution_state_sha256': hashlib.sha256(state_raw).hexdigest(),
        'order_intents': operating['order_intents'],
        'nonterminal_order_intents': operating['nonterminal_order_intents'],
        'health_status': operating['status'], 'health_issues': operating['issues'],
        'sessions': rows,
        'limits': 'SPY rows are hypothetical independent USD 2,000 days, not broker fills or a compounded portfolio. '
                  'Incomplete strategy coverage is retained; no monthly performance or trading edge is certified. '
                  'Source bytes and decision inventory were rechecked. Sequential reads are not atomic. '
                  'Decision archive integrity and broker reconciliation remain separate. '
                  'Raw retrospective bars are not model inputs.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--fetch', type=Path, help='Create an immutable private reference snapshot')
    group.add_argument('--snapshot', type=Path, help='Read an existing reference snapshot')
    parser.add_argument('--calendar', required=True, type=Path,
                        help='Independent full twenty-session Alpaca calendar snapshot')
    args = parser.parse_args()
    try:
        _run(args, parser)
    except (OSError, EOFError, ValueError, TypeError, LookupError, AttributeError,
            ArithmeticError, RecursionError):
        parser.error('Scorecard evidence changed or is unverifiable')


def _run(args, parser):
    now = datetime.now(timezone.utc)
    path = args.fetch or args.snapshot
    if args.fetch:
        calendar_raw = args.calendar.read_bytes()
        calendar = decode_object(calendar_raw)
        attendance.calendar_sessions(calendar, str(START), 20, now)
        if not path.resolve().is_relative_to((ROOT/'data/research').resolve()):
            parser.error('Fetched raw data must remain inside ignored data/research/')
        if path.exists():
            parser.error('Snapshot exists; choose a new path')
        snapshot = fetch(PaperClient(), now)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('x') as stream:
            import os
            os.chmod(path, 0o600)
            json.dump(snapshot, stream, allow_nan=False)
    # A fetch can finish after its request timestamp. Evaluate received bytes
    # using the current clock, never the earlier request-start time.
    report = build_report(path, args.calendar, ROOT)
    if args.fetch and report['calendar_source_sha256'] != hashlib.sha256(calendar_raw).hexdigest():
        raise ValueError('Calendar changed during fetch; retain snapshot and review')
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
