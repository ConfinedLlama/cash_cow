"""Offline diagnostics for blocked v4 inputs, never a backtest approval.

Report all calendar gaps and close discrepancies without repairing prices,
changing the frozen validator, fetching data or evaluating strategies.
"""
import csv
from fractions import Fraction
import gzip
import hashlib
import io
import json
import re

import numpy as np
import pandas as pd
import pandas_market_calendars as mcal

from cash_cow.data import ROOT, sha256
from .data import NY
from .evidence_clock import TIMESTAMP

START = '2016-01-01'
END = '2025-01-01'
REFERENCE_START = '2006-01-01'
REFERENCE_PROVIDER = 'Yahoo Finance via yfinance; unofficial personal research access'


def _unique_fields(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError('Ambiguous input provenance')
    return record


def _check_manifest(manifest, timeframe=None):
    """Validate the two original downloader contracts before reading prices."""
    if timeframe is None:
        expected = {'provider': REFERENCE_PROVIDER, 'start': REFERENCE_START, 'end_exclusive': END}
    else:
        expected = {'provider': 'Alpaca SIP', 'timeframe': timeframe, 'adjustment': 'raw',
                    'start': START, 'end_exclusive': END}
        # Original sidecars encode SPY in the filename and SIP in the provider.
        if manifest.get('symbol', 'SPY') != 'SPY' or manifest.get('feed', 'sip') != 'sip':
            raise ValueError('Conflicting input provenance')
    if any(manifest.get(key) != value for key, value in expected.items()):
        raise ValueError('Invalid input provenance')


def _bar_timestamps(frame):
    if (not pd.api.types.is_string_dtype(frame.timestamp)
            or not frame.timestamp.str.fullmatch(TIMESTAMP.pattern, na=False).all()):
        raise ValueError('Invalid bar timestamp format')
    # The downloader uses UTC bounds. A New York date comparison would allow
    # the first hours of the reserved UTC interval into the cached evidence.
    index = pd.DatetimeIndex(pd.to_datetime(frame.timestamp, utc=True))
    if (index.hasnans or index.min() < pd.Timestamp(START, tz='UTC')
            or index.max() >= pd.Timestamp(END, tz='UTC')):
        raise ValueError('Bar timestamps outside input provenance')
    return index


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


def positive_prices(series):
    """Booleans, complex values and missing observations are not prices."""
    return (pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series)
            and not pd.api.types.is_complex_dtype(series) and not series.isna().any()
            and np.isfinite(series.to_numpy()).all() and (series > 0).all())


def _price_difference_bps(reference, comparison):
    # Preserve the parsed decimal prices through subtraction. Rounding the
    # ratio first can turn exactly 10 bp into a breach in either direction.
    try:
        ratio = Fraction(str(reference)) / Fraction(str(comparison))
        if float(ratio) > 0:
            return float((ratio - 1) * 10000)
    except (ValueError, ZeroDivisionError, OverflowError):
        raise ValueError('Unrepresentable close discrepancy') from None
    raise ValueError('Unrepresentable close discrepancy')


def difference_bps(reference, comparison):
    """Compute a bounded scalar or aligned series on validated positive prices."""
    if isinstance(reference, pd.Series):
        # Series.combine can narrow a result to the first source's dtype.
        left, right = reference.align(comparison)
        values = [_price_difference_bps(a, b) for a, b in zip(left.array, right.array, strict=True)]
        return pd.Series(values, index=left.index, dtype=float)
    return _price_difference_bps(reference, comparison)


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
                or not positive_prices(series)):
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
    # Both sources can omit the same scheduled close. Count each against
    # the calendar before comparing only jointly observed regular sessions.
    missing_reference = schedule.index.difference(reference_close.index)
    # The reference starts in 2006. Only audit unscheduled rows inside the
    # requested interval, including holidays before or after its sessions.
    dates = reference_close.index
    extra_reference = dates[(dates >= start) & (dates < end)].difference(schedule.index)
    paired = schedule.index.intersection(daily_close.index).intersection(reference_close.index)
    discrepancy = difference_bps(reference_close.loc[paired], daily_close.loc[paired])
    bad = discrepancy[discrepancy.abs() > 10]
    outside = ((minute_index < start.tz_localize(NY)) | (minute_index >= end.tz_localize(NY)))
    # A complete regular grid can still contain spurious holiday or weekend bars.
    # Check the usual New York daytime window only. Retain extended-hours data,
    # including afternoon bars on scheduled early-close dates.
    local = minute_index[~outside].tz_localize(None)
    daytime = local.indexer_between_time('09:30', '16:00', include_end=False)
    daytime_dates = local[daytime].normalize()
    closed = daytime_dates[~daytime_dates.isin(schedule.index)]
    closed_counts = closed.value_counts().sort_index()
    issues = []
    for condition, label in ((len(missing), 'missing_regular_minutes'),
                             (len(closed), 'daytime_minutes_on_closed_dates'),
                             (len(missing_daily), 'missing_daily_sessions'),
                             (len(extra_daily), 'unexpected_daily_sessions'),
                             (len(missing_reference), 'missing_reference_closes'),
                             (len(extra_reference), 'unexpected_reference_closes'),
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
        'daytime_minutes_on_closed_dates': len(closed),
        'daytime_minutes_by_closed_date': {str(k.date()): int(v) for k, v in closed_counts.items()},
        'minute_rows_outside_local_date_interval': int(outside.sum()),
        'missing_daily_sessions': [str(d.date()) for d in missing_daily],
        'unexpected_daily_sessions': [str(d.date()) for d in extra_daily],
        'missing_reference_closes': len(missing_reference),
        'missing_reference_dates': [str(d.date()) for d in missing_reference],
        'unexpected_reference_closes': len(extra_reference),
        'unexpected_reference_dates': [str(d.date()) for d in extra_reference],
        'compared_daily_sessions': len(paired),
        'max_absolute_close_difference_bps': float(discrepancy.abs().max()) if discrepancy.notna().any() else None,
        'close_discrepancies_over_10bps': {str(k.date()): float(v) for k, v in bad.items()},
        'limits': 'Offline diagnostics only, not full OHLC validation or permission to backtest. '
                  'No forward fill, threshold relaxation, missing-session deletion or causal attribution.',
    }


def read_bound_csv(root, baseline, path, **kwargs):
    """Parse only the very bytes bound by the earlier cache inspection."""
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != baseline['source_sha256'][str(path.relative_to(root))]:
        raise ValueError('Historical source changed before analysis')
    return pd.read_csv(io.BytesIO(raw), compression='gzip' if path.suffix == '.gz' else None, **kwargs)


def verify_bindings(root, baseline):
    bindings = {**baseline['source_sha256'], **baseline['manifest_sha256']}
    if any(sha256(root/path) != expected for path, expected in bindings.items()):
        raise ValueError('Historical evidence changed during analysis')


def _check_records(content, compressed):
    """Check the original CSV layout before pandas drops unselected columns."""
    stream = io.BytesIO(content)
    if compressed:
        stream = gzip.GzipFile(fileobj=stream)
    try:
        with io.TextIOWrapper(stream, encoding='utf-8-sig', newline='') as text:
            rows = csv.reader(text, strict=True)
            header = next(rows, [])
            width = len(header)
            if not width or len(set(header)) != width or any('\x00' in key for key in header):
                raise ValueError('Ambiguous cached CSV header')
            for row in rows:
                if len(row) != width or any('\x00' in field for field in row):
                    raise ValueError('Malformed cached CSV row')
    except csv.Error:
        raise ValueError('Invalid cached CSV syntax') from None


def audit_cache(root=ROOT):
    """Verify immutable download hashes before reading the fixed v4 cache."""
    raw = root/'data/raw/intraday'
    frames, sources, manifests = {}, {}, {}

    def read_manifest(path):
        content = path.read_bytes()
        manifests[str(path.relative_to(root))] = hashlib.sha256(content).hexdigest()
        try:
            return json.loads(content, object_pairs_hook=_unique_fields)
        except RecursionError:
            raise ValueError('Invalid input provenance') from None

    def read_csv(path, entry, **kwargs):
        # Parse the bytes that were verified, not a second pathname read that
        # could belong to a different download or an accidental local edit.
        expected = entry['sha256']
        if not isinstance(expected, str) or not re.fullmatch('[0-9a-f]{64}', expected):
            raise ValueError('Invalid cached input hash')
        if type(entry.get('rows')) is not int or entry['rows'] <= 0:
            raise ValueError('Invalid input provenance row count')
        content = path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        if digest != expected:
            raise ValueError('Cached input hash mismatch')
        sources[str(path.relative_to(root))] = digest
        _check_records(content, kwargs.get('compression') == 'gzip')
        frame = pd.read_csv(io.BytesIO(content), **kwargs)
        if len(frame) != entry['rows']:
            raise ValueError('Input provenance row count mismatch')
        return frame

    for timeframe in ('1Min', '1Day'):
        path = raw/f'alpaca_SPY_{timeframe}_{START}_{END}.csv.gz'
        manifest = read_manifest(path.with_suffix('.manifest.json'))
        _check_manifest(manifest, timeframe)
        frames[timeframe] = read_csv(path, manifest, compression='gzip',
                                    usecols=['timestamp'] if timeframe == '1Min' else ['timestamp', 'close'])
    minute_index = _bar_timestamps(frames['1Min'])
    daily = frames['1Day']
    # Preserve the local clock so diagnose can reject any 1Day bar off midnight.
    daily.index = _bar_timestamps(daily).tz_convert(NY).tz_localize(None)
    reference_path = root/'data/raw/SPY.csv'
    reference_manifest = read_manifest(root/'data/manifest.json')
    _check_manifest(reference_manifest)
    entry = reference_manifest['files']['SPY']
    # The downloader writes the exchange date as the first field. Inferring
    # dates here could select a settlement column or truncate subnanoseconds.
    reference = read_csv(reference_path, entry, index_col=0)
    labels = reference.index
    if (labels.name != 'Date' or not pd.api.types.is_string_dtype(labels)
            or not labels.str.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', na=False).all()):
        raise ValueError('Invalid reference session labels')
    reference.index = pd.to_datetime(labels, format='%Y-%m-%d', errors='raise')
    dates = reference.index
    if (dates.min() < pd.Timestamp(REFERENCE_START) or dates.max() >= pd.Timestamp(END)
            or str(dates[0].date()) != entry.get('first') or str(dates[-1].date()) != entry.get('last')):
        raise ValueError('Reference dates conflict with input provenance')
    result = diagnose(minute_index, daily.close, reference.Close, START, END)
    if any(sha256(root/path) != digest for path, digest in {**sources, **manifests}.items()):
        raise ValueError('Cached input evidence changed during audit')
    result['source_sha256'] = sources
    result['manifest_sha256'] = manifests
    return result


def main():
    try:
        result = audit_cache()
        rendered = json.dumps(result, indent=2, allow_nan=False)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, EOFError):
        print(json.dumps({'status': 'review_required', 'issues': ['invalid_or_unreadable_input_evidence']}))
        return 2
    print(rendered)
    return 2 if result['issues'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
