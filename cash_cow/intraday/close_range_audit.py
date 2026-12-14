"""Compare daily closes with observed minute ranges without inferring trades."""
import hashlib
import io
import json

import numpy as np
import pandas as pd
import pandas_market_calendars as mcal

from cash_cow.data import ROOT, sha256
from .data import NY
from .input_audit import audit_cache


def _positive_numeric(series):
    return (pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series)
            and not pd.api.types.is_complex_dtype(series)
            and np.isfinite(series.to_numpy()).all() and (series > 0).all())


def _daily_index(index):
    return (isinstance(index, pd.DatetimeIndex) and len(index) > 0 and index.tz is None
            and not index.hasnans and not index.has_duplicates and index.is_monotonic_increasing
            and index.equals(index.normalize()) and index.min() >= pd.Timestamp('2016-01-01')
            and index.max() < pd.Timestamp('2025-01-01'))


def _membership(price, regular, final_bar, boundary_bar, close):
    containing = regular[(regular.low <= price) & (regular.high >= price)]
    envelope = None if regular.empty else (
        'below' if price < regular.low.min() else 'above' if price > regular.high.max() else 'inside')
    return {
        'inside_any_observed_regular_range': None if regular.empty else not containing.empty,
        'containing_regular_bars': len(containing),
        'observed_regular_envelope_relation': envelope,
        'latest_containing_bar_end_minutes_before_close': None if containing.empty else int(
            (close-containing.index[-1]-pd.Timedelta(minutes=1))/pd.Timedelta(minutes=1)),
        'inside_final_regular_minute_range': None if final_bar is None else bool(
            final_bar.low <= price <= final_bar.high),
        'inside_close_boundary_minute_range': None if boundary_bar is None else bool(
            boundary_bar.low <= price <= boundary_bar.high),
    }


def compare_ranges(minute, daily, reference):
    """Use exact scheduled bars and include every passing date as a control."""
    index = minute.index
    if (minute.empty or not isinstance(index, pd.DatetimeIndex) or index.tz is None
            or index.hasnans or index.has_duplicates or not index.is_monotonic_increasing
            or not index.equals(index.floor('min'))
            or index.min() < pd.Timestamp('2016-01-01', tz='UTC')
            or index.max() >= pd.Timestamp('2025-01-01', tz='UTC')):
        raise ValueError('Invalid historical minute evidence')
    if (not {'low', 'high'} <= set(minute.columns)
            or not all(_positive_numeric(minute[column]) for column in ('low', 'high'))
            or (minute.low > minute.high).any()):
        raise ValueError('Invalid minute range observations')
    if (not all(_daily_index(series.index) and _positive_numeric(series) for series in (daily, reference))
            or not daily.index.equals(reference.index)):
        raise ValueError('Invalid daily comparison observations')
    schedule = mcal.get_calendar('NYSE').schedule(daily.index.min(), daily.index.max())
    if not daily.index.equals(schedule.index):
        raise ValueError('Missing daily sessions')
    with np.errstate(over='ignore', divide='ignore', invalid='ignore'):
        discrepancy = (reference/daily-1).abs()*10000
    if not np.isfinite(discrepancy.to_numpy()).all():
        raise ValueError('Unrepresentable close discrepancy')
    minute = minute.copy()
    minute.index = minute.index.tz_convert(NY)
    groups = minute.groupby(minute.index.tz_localize(None).normalize()).indices
    buckets = {name: [] for name in ('original_discrepancies', 'within_threshold_controls')}
    for day, session in schedule.iterrows():
        observed = minute.iloc[groups.get(day, [])]
        regular = observed[(observed.index >= session.market_open) & (observed.index < session.market_close)]
        final_at = session.market_close-pd.Timedelta(minutes=1)
        final_bar = observed.loc[final_at] if final_at in observed.index else None
        boundary_bar = observed.loc[session.market_close] if session.market_close in observed.index else None
        expected = int((session.market_close-session.market_open)/pd.Timedelta(minutes=1))
        row = {'session_date': str(day.date()), 'expected_regular_minutes': expected,
               'observed_regular_minutes': len(regular), 'missing_regular_minutes': expected-len(regular),
               'scheduled_close': session.market_close.isoformat(),
               'final_regular_minute_available': final_bar is not None,
               'close_boundary_minute_available': boundary_bar is not None,
               'daily': _membership(daily.loc[day], regular, final_bar, boundary_bar, session.market_close),
               'reference': _membership(reference.loc[day], regular, final_bar, boundary_bar, session.market_close)}
        bucket = 'original_discrepancies' if discrepancy.loc[day] > 10 else 'within_threshold_controls'
        buckets[bucket].append(row)
    summaries = {}
    for name, rows in buckets.items():
        summary = {'sessions': len(rows), 'complete_regular_sessions': sum(row['missing_regular_minutes'] == 0 for row in rows),
                   'missing_regular_minutes': sum(row['missing_regular_minutes'] for row in rows),
                   'final_regular_minute_available_sessions': sum(row['final_regular_minute_available'] for row in rows),
                   'close_boundary_minute_available_sessions': sum(row['close_boundary_minute_available'] for row in rows)}
        for source in ('daily', 'reference'):
            summary[source] = {
                'inside_any_observed_regular_range_sessions': sum(row[source]['inside_any_observed_regular_range'] is True for row in rows),
                'outside_observed_regular_envelope_sessions': sum(row[source]['observed_regular_envelope_relation'] in ('above', 'below') for row in rows),
                'regular_envelope_unavailable_sessions': sum(row[source]['observed_regular_envelope_relation'] is None for row in rows),
                'inside_final_regular_minute_range_sessions': sum(row[source]['inside_final_regular_minute_range'] is True for row in rows),
                'inside_close_boundary_minute_range_sessions': sum(row[source]['inside_close_boundary_minute_range'] is True for row in rows),
                'latest_containing_range_before_final_minute_sessions': sum(
                    row[source]['latest_containing_bar_end_minutes_before_close'] is not None
                    and row[source]['latest_containing_bar_end_minutes_before_close'] > 0 for row in rows),
            }
        summaries[name] = summary
    return {'sessions': len(schedule), 'comparison_threshold_bps': 10,
            'summary': summaries, 'original_discrepancy_rows': buckets['original_discrepancies'],
            'limits': 'Inclusive low <= close <= high on observed bars only, with no price tolerance or replacement. '
                      'Range membership does not prove an execution at that price. Latest containing bar end is '
                      'not the time of an eligible closing trade and does not establish staleness. Missing bars '
                      'remain unavailable. The bar beginning at the scheduled close can include auction and '
                      'post-session trades and is not an official closing record. All within-threshold dates '
                      'are descriptive controls, not independent validation. No source adjudication, '
                      'strategy evaluation, data repair or change to the frozen 10 bp gate.'}


def audit(root=ROOT):
    baseline = audit_cache(root)
    sources = baseline['source_sha256']

    def read(path, **kwargs):
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != sources[str(path.relative_to(root))]:
            raise ValueError('Historical source changed before range comparison')
        return pd.read_csv(io.BytesIO(raw), **kwargs)

    raw = root/'data/raw/intraday'
    minute = read(raw/'alpaca_SPY_1Min_2016-01-01_2025-01-01.csv.gz', compression='gzip',
                  usecols=['timestamp', 'low', 'high'])
    minute.index = pd.DatetimeIndex(pd.to_datetime(minute.pop('timestamp'), utc=True))
    daily = read(raw/'alpaca_SPY_1Day_2016-01-01_2025-01-01.csv.gz', compression='gzip',
                 usecols=['timestamp', 'close'])
    daily.index = pd.DatetimeIndex(pd.to_datetime(daily.pop('timestamp'), utc=True)).tz_convert(NY).tz_localize(None).normalize()
    reference = read(root/'data/raw/SPY.csv', index_col=0, parse_dates=True).Close.reindex(daily.index)
    result = compare_ranges(minute, daily.close, reference)
    bindings = {**sources, **baseline['manifest_sha256']}
    if any(sha256(root/path) != expected for path, expected in bindings.items()):
        raise ValueError('Historical evidence changed during range comparison')
    return {'audit_version': '1.0', 'status': baseline['status'], 'unchanged_input_issues': baseline['issues'],
            'source_sha256': sources, 'manifest_sha256': baseline['manifest_sha256'], **result}


def main():
    try:
        rendered_result = audit()
        rendered = json.dumps(rendered_result, indent=2, allow_nan=False)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, EOFError):
        print(json.dumps({'status': 'review_required', 'issues': ['invalid_or_unreadable_close_range_evidence']}))
        return 2
    print(rendered)
    return 2 if rendered_result['unchanged_input_issues'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
