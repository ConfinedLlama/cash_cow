"""Compare two historical SPY closes with trade labels in one second at the bell.

This retrospective diagnostic reads verified, private snapshots only. It cannot
select a price source or certify an official auction, fallback or correction.
"""
import argparse
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
from statistics import median

import pandas as pd
import pandas_market_calendars as mcal

from cash_cow.data import ROOT
from .data import NY
from .input_audit import END, START, audit_cache, read_bound_csv, verify_bindings
from .trade_audit import audit_snapshot, read_evidence


def controls(dates, flagged):
    """Pair in chronological order, without replacement or crossing a year."""
    if not flagged or not set(flagged).issubset(dates):
        raise ValueError('Invalid discrepancy dates')
    result = {}
    for day in sorted(flagged):
        for other in dates:
            if other > day and other[:4] == day[:4] and other not in flagged and other not in result.values():
                result[day] = other
                break
        else:
            raise ValueError('No same-year control')
    return result


def cents(value):
    price = Decimal(value)
    if not price.is_finite() or price <= 0:
        raise ValueError('Invalid price')
    return price.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def membership(prices, daily, reference):
    """Count a date once per group even when several records match."""
    if not prices:
        return 'no_6'
    if daily in prices:
        return 'both' if reference in prices else 'daily_only'
    return 'reference_only' if reference in prices else 'neither'


def classify(rows, daily, reference):
    # Every row has already passed the timestamp, condition and numeric checks.
    counts = Counter(sessions=1, records=len(rows), coincident=int(daily == reference))
    all_prices, venue_prices = set(), set()
    for row in rows:
        # Without correction links there is no principled way to net updates.
        if 'u' in row:
            raise ValueError('Unresolved trade revision')
        codes = row.get('c') or []
        counts['missing_conditions'] += int(not codes)
        counts['official_labels'] += int('M' in codes)
        counts['correction_labels'] += int('9' in codes)
        if '6' in codes:
            price = cents(row['p'])
            all_prices.add(price)
            counts['condition_6_records'] += 1
            venue = row.get('x')
            if not isinstance(venue, str) or len(venue) != 1 or not venue.strip():
                counts['unknown_venue'] += 1
            elif venue == 'P':
                venue_prices.add(price)
                counts['p_condition_6_records'] += 1
    for prefix, prices in [('', all_prices), ('p_', venue_prices)]:
        counts[prefix + membership(prices, daily, reference)] += 1
        counts[prefix + 'multiple'] += int(len(prices) > 1)
    return counts


def sequence_counts(rows, daily, reference):
    """Compare timestamp groups across venues, without ordering tied records."""
    groups = {}
    counts = Counter(sessions=1)
    for row in rows:
        if '6' in (row.get('c') or []):
            # audit_snapshot has checked the timezone and nanosecond precision.
            groups.setdefault(pd.Timestamp(row['t']), []).append(cents(row['p']))
    if not groups:
        counts['no_6'] = 1
        return counts

    counts['timestamps'] = len(groups)
    counts['multiple_timestamps'] = int(len(groups) > 1)
    counts['tied_timestamps'] = sum(len(prices) > 1 for prices in groups.values())
    counts['conflicting_timestamps'] = sum(len(set(prices)) > 1 for prices in groups.values())
    counts['recurrent_price'] = int(
        sum(len(set(prices)) for prices in groups.values()) > len(set().union(*groups.values()))
    )
    first, last = groups[min(groups)], groups[max(groups)]
    for label, prices in [('first', first), ('last', last)]:
        counts[label + '_tie'] = int(len(prices) > 1)
        counts[label + '_conflict'] = int(len(set(prices)) > 1)
    counts['same_endpoint_price'] = int(len(set(first + last)) == 1)
    start = membership(set(first), daily, reference)
    finish = membership(set(last), daily, reference)
    counts[f'first_{start}_last_{finish}'] = 1
    return counts


def venue_pair(rows):
    """Inspect the two code-P closing records on a date, without inferring executions."""
    selected = [row for row in rows if row.get('x') == 'P' and '6' in (row.get('c') or [])]
    if len(selected) != 2:
        return Counter(not_two_records=1), None
    a, b = sorted(selected, key=lambda row: pd.Timestamp(row['t']))
    delay = (pd.Timestamp(b['t']) - pd.Timestamp(a['t'])).value
    if not delay:
        return Counter(tied_records=1), None
    price_equal = a['p'] == b['p']
    size_equal = a['s'] == b['s']
    stats = Counter(ordered_pairs=1, equal_price=int(price_equal), equal_size=int(size_equal),
                    larger_second=int(a['s'] < b['s']), smaller_second=int(a['s'] > b['s']),
                    equal_conditions=int(set(a['c']) == set(b['c'])),
                    equal_tape=int(a.get('z') is not None and a['z'] == b.get('z')))
    ids = a.get('i'), b.get('i')
    if (type(ids[0]) is not type(ids[1]) or
            not all((type(i) is int and i >= 0) or (isinstance(i, str) and i.strip()) for i in ids)):
        stats['id_unavailable'] += 1
    elif ids[0] != ids[1]:
        stats['different_id'] += 1
    elif price_equal and size_equal:
        stats['same_id_unchanged'] += 1
    else:
        stats['same_id_changed'] += 1
    return stats, delay


def pair_summary(pairs):
    totals, delays = Counter(sessions=len(pairs)), []
    for counts, delay in pairs:
        totals.update(counts)
        if delay is not None:
            delays.append(delay)
    return dict(counts=totals, min_ns=min(delays, default=None),
                median_ns=median(delays) if delays else None, max_ns=max(delays, default=None))


def bound_json(path, expected):
    raw = read_evidence(path)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('Changed trade evidence')
    # The exact bytes passed duplicate-field checks in audit_snapshot.
    return json.loads(raw, parse_float=Decimal)


def audit(path, root=ROOT):
    baseline = audit_cache(root)
    if baseline['compared_daily_sessions'] != baseline['requested_sessions']:
        raise ValueError('Incomplete daily pairs')
    calendar = mcal.get_calendar('NYSE').schedule(START, pd.Timestamp(END) - pd.Timedelta(days=1))
    pairs = controls(calendar.index.strftime('%Y-%m-%d').tolist(), baseline['close_discrepancies_over_10bps'])
    groups = {day: 'flagged' for day in pairs} | {day: 'controls' for day in pairs.values()}
    expected = {calendar.loc[day, 'market_close']: day for day in groups}
    snapshot = audit_snapshot(path)
    manifest = bound_json(path, snapshot['manifest_sha256'])
    data = root/'data/raw'
    daily = read_bound_csv(root, baseline, data/'intraday'/f'alpaca_SPY_1Day_{START}_{END}.csv.gz',
                           dtype=str, usecols=['timestamp', 'close'])
    daily.index = pd.to_datetime(daily.timestamp, utc=True).dt.tz_convert(NY).dt.strftime('%Y-%m-%d')
    reference = read_bound_csv(root, baseline, data/'SPY.csv', index_col=0, dtype=str)
    totals = {'flagged': Counter(), 'controls': Counter()}
    sequences = {key: Counter() for key in totals}
    pairs_by_group = {key: [] for key in totals}
    for probe, verified in zip(manifest['probes'], snapshot['probes'], strict=True):
        start, end = pd.Timestamp(probe['start']), pd.Timestamp(probe['end_exclusive'])
        if start not in expected or end - start != pd.Timedelta(seconds=1) or not verified['pagination_complete']:
            raise ValueError('Unexpected, duplicate or incomplete closing probe')
        day = expected.pop(start)
        response = bound_json(path.parent/probe['response_file'], verified['response_sha256'])
        rows = (response['trades'] or {}).get('SPY', [])
        closes = cents(daily.at[day, 'close']), cents(reference.at[day, 'Close'])
        totals[groups[day]].update(classify(rows, *closes))
        sequences[groups[day]].update(sequence_counts(rows, *closes))
        pairs_by_group[groups[day]].append(venue_pair(rows))
    if expected or audit_snapshot(path) != snapshot:
        raise ValueError('Missing or changed probe evidence')
    verify_bindings(root, baseline)
    return {
        'audit_version': 'closing_prints_v3', 'status': baseline['status'],
        'sequences': sequences,
        'venue_pairs': {key: pair_summary(group) for key, group in pairs_by_group.items()},
        'unchanged_input_issues': baseline['issues'], 'groups': totals,
        'source_sha256': baseline['source_sha256'], 'manifest_sha256': baseline['manifest_sha256'],
        'probe_manifest_sha256': snapshot['manifest_sha256'],
        'limits': 'Daily matches use cents. Venue pairs compare exact reported prices and sizes. '
                  'Matching identifiers do not prove duplication. Absent counter keys mean zero. '
                  'Sequences use sets of all condition 6 prices at each endpoint timestamp. '
                  'The code-P subset is exploratory. No official price determination or data repair.',
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    args = parser.parse_args()
    try:
        result = audit(args.manifest)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, EOFError, RecursionError):
        print(json.dumps({'status': 'review_required', 'issues': ['invalid_closing_evidence']}))
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return 2 if result['unchanged_input_issues'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
