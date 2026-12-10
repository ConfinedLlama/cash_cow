"""Offline diagnostics for blocked v4 inputs, never a backtest approval.

Report all calendar gaps and close discrepancies without repairing prices,
changing the frozen validator, fetching data or evaluating strategies.
"""
import hashlib
import io
import json
import re

import numpy as np
import pandas as pd
import pandas_market_calendars as mcal

from cash_cow.data import ROOT, sha256
from .data import NY


def missing_intervals(index):
    """Group consecutive absent minutes; end is exclusive, not a fill time."""
    intervals = []
    for timestamp in index:
        if intervals and intervals[-1]['end_exclusive'] == timestamp.isoformat():
            intervals[-1]['end_exclusive'] = (timestamp+pd.Timedelta(minutes=1)).isoformat()
            intervals[-1]['minutes'] += 1
        else:
            intervals.append({'start': timestamp.isoformat(),
                              'end_exclusive': (timestamp+pd.Timedelta(minutes=1)).isoformat(),
                              'minutes': 1})
    return intervals


def diagnose(minute_index, daily_close, reference_close, start, end):
    """Use exchange-local dates and an exclusive end, retaining all gaps."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    if (start.tz is not None or end.tz is not None or start != start.normalize()
            or end != end.normalize() or start >= end or end > pd.Timestamp('2025-01-01')):
        raise ValueError('Invalid historical diagnostic interval')
    if (minute_index.empty or minute_index.tz is None or minute_index.has_duplicates
            or minute_index.hasnans or not minute_index.is_monotonic_increasing
            or not minute_index.equals(minute_index.floor('min'))):
        raise ValueError('Invalid minute timestamps')
    minute_index = minute_index.tz_convert(NY)
    for series in (daily_close, reference_close):
        index = series.index
        if (index.empty or index.tz is not None or index.has_duplicates or index.hasnans
                or not index.is_monotonic_increasing or not index.equals(index.normalize())
                or not np.isfinite(series.to_numpy()).all() or (series <= 0).any()):
            raise ValueError('Invalid daily close series')
    schedule = mcal.get_calendar('NYSE').schedule(start, end-pd.Timedelta(days=1))
    if schedule.empty:
        raise ValueError('No scheduled sessions')
    expected = pd.DatetimeIndex([], tz=NY)
    for _, session in schedule.iterrows():
        expected = expected.append(pd.date_range(session.market_open, session.market_close,
                                                freq='min', inclusive='left').tz_convert(NY))
    missing = expected.difference(minute_index)
    gap_counts = pd.Series(missing.date).value_counts().sort_index()
    missing_daily = schedule.index.difference(daily_close.index)
    extra_daily = daily_close.index.difference(schedule.index)
    reference = reference_close.reindex(daily_close.index)
    discrepancy = (reference/daily_close-1)*10000
    bad = discrepancy[discrepancy.abs() > 10]
    outside = ((minute_index < start.tz_localize(NY)) | (minute_index >= end.tz_localize(NY)))
    issues = []
    for condition, label in ((len(missing), 'missing_regular_minutes'),
                             (len(missing_daily), 'missing_daily_sessions'),
                             (len(extra_daily), 'unexpected_daily_sessions'),
                             (reference.isna().any(), 'missing_reference_closes'),
                             (len(bad), 'daily_close_difference_exceeds_10bps'),
                             (outside.any(), 'minute_rows_outside_local_date_interval')):
        if condition:
            issues.append(label)
    return {
        'status': 'review_required' if issues else 'diagnostic_checks_passed',
        'issues': issues,
        'requested_sessions': len(schedule),
        'expected_regular_minutes': len(expected),
        'missing_regular_minutes': len(missing),
        'missing_minutes_by_session': {str(k): int(v) for k, v in gap_counts.items()},
        'missing_intervals': missing_intervals(missing),
        'minute_rows_outside_local_date_interval': int(outside.sum()),
        'missing_daily_sessions': [str(d.date()) for d in missing_daily],
        'unexpected_daily_sessions': [str(d.date()) for d in extra_daily],
        'missing_reference_closes': int(reference.isna().sum()),
        'max_absolute_close_difference_bps': float(discrepancy.abs().max()) if discrepancy.notna().any() else None,
        'close_discrepancies_over_10bps': {str(k.date()): float(v) for k, v in bad.items()},
        'limits': 'Offline diagnostics only, not full OHLC validation or permission to backtest. '
                  'No forward fill, threshold relaxation, missing-session deletion or causal attribution.',
    }


def audit_cache(root=ROOT):
    """Verify immutable download hashes before reading the fixed v4 cache."""
    raw = root/'data/raw/intraday'
    frames, sources, manifests = {}, {}, {}

    def read_manifest(path):
        content = path.read_bytes()
        manifests[str(path.relative_to(root))] = hashlib.sha256(content).hexdigest()
        return json.loads(content)

    def read_csv(path, expected, **kwargs):
        # Parse the bytes that were verified, not a second pathname read that
        # could belong to a different download or an accidental local edit.
        if not isinstance(expected, str) or not re.fullmatch('[0-9a-f]{64}', expected):
            raise ValueError('Invalid cached input hash')
        content = path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        if digest != expected:
            raise ValueError('Cached input hash mismatch')
        sources[str(path.relative_to(root))] = digest
        return pd.read_csv(io.BytesIO(content), **kwargs)

    for timeframe in ('1Min', '1Day'):
        path = raw/f'alpaca_SPY_{timeframe}_2016-01-01_2025-01-01.csv.gz'
        manifest = read_manifest(path.with_suffix('.manifest.json'))
        frames[timeframe] = read_csv(path, manifest['sha256'], compression='gzip',
                                    usecols=['timestamp'] if timeframe == '1Min' else ['timestamp', 'close'])
    minute_index = pd.DatetimeIndex(pd.to_datetime(frames['1Min'].timestamp, utc=True))
    daily = frames['1Day']
    daily.index = pd.DatetimeIndex(pd.to_datetime(daily.timestamp, utc=True)).tz_convert(NY).tz_localize(None).normalize()
    reference_path = root/'data/raw/SPY.csv'
    reference_manifest = read_manifest(root/'data/manifest.json')
    reference = read_csv(reference_path, reference_manifest['files']['SPY']['sha256'],
                         index_col=0, parse_dates=True)
    result = diagnose(minute_index, daily.close, reference.Close, '2016-01-01', '2025-01-01')
    if any(sha256(root/path) != digest for path, digest in {**sources, **manifests}.items()):
        raise ValueError('Cached input evidence changed during audit')
    result['source_sha256'] = sources
    result['manifest_sha256'] = manifests
    return result


def main():
    try:
        result = audit_cache()
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, EOFError):
        print(json.dumps({'status': 'review_required', 'issues': ['invalid_or_unreadable_input_evidence']}))
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return 2 if result['issues'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
