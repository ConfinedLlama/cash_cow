"""Offline comparison of daily SPY price fields on the retained v4 calendar."""
from fractions import Fraction
import json

import pandas as pd
import pandas_market_calendars as mcal

from cash_cow.data import ROOT
from .data import NY
from .input_audit import (
    END, START, audit_cache, difference_bps, positive_prices, read_bound_csv, verify_bindings,
)

FIELDS = ['open', 'high', 'low', 'close']
THRESHOLD_BPS = 10


def overnight_differences(daily, reference, flagged):
    """Pair each validated prior close with the next scheduled open, including holiday gaps."""
    groups = {name: {variant: dict(pairs=0, strict_reversals=0, one_zero=0,
                                      change_over_10bps=0, max_absolute_change_bps=None)
                     for variant in ('both_fields', 'prior_close_only')}
              for name in ('flagged', 'controls')}
    # Exact ratios of decimal representations avoid rounding a flat gap into
    # a directional reversal or counting exactly ten basis points as over ten.
    for i in range(1, len(daily)):
        group = groups['flagged' if flagged.iloc[i - 1] else 'controls']
        prices = [Fraction(str(value)) for value in (
            daily.close.iloc[i - 1], reference.close.iloc[i - 1],
            daily.open.iloc[i], reference.open.iloc[i])]
        a_close, y_close, a_open, y_open = prices
        baseline = a_open / a_close - 1
        for name, opening in [('both_fields', y_open), ('prior_close_only', a_open)]:
            other = opening / y_close - 1
            delta = abs(baseline - other) * 10000
            counts = group[name]
            counts['pairs'] += 1
            counts['strict_reversals'] += baseline * other < 0
            counts['one_zero'] += (baseline == 0) != (other == 0)
            counts['change_over_10bps'] += delta > THRESHOLD_BPS
            counts['max_absolute_change_bps'] = max(counts['max_absolute_change_bps'] or 0, float(delta))
    return groups


def compare_fields(daily, reference):
    """Compare every session, splitting only on the original daily close gate."""
    for frame in (daily, reference):
        index = frame.index
        if (not isinstance(index, pd.DatetimeIndex) or index.empty or index.tz is not None
                or index.has_duplicates or index.hasnans or not index.is_monotonic_increasing
                or index[0] < pd.Timestamp(START) or index[-1] >= pd.Timestamp(END)
                or not index.equals(index.normalize()) or frame.columns.has_duplicates
                or any(key not in frame or not positive_prices(frame[key]) for key in FIELDS)):
            raise ValueError('Invalid historical daily fields')
        if not (frame.open.between(frame.low, frame.high) & frame.close.between(frame.low, frame.high)).all():
            raise ValueError('Invalid daily range')
    schedule = mcal.get_calendar('NYSE').schedule(daily.index[0], daily.index[-1])
    if not daily.index.equals(reference.index) or not daily.index.equals(schedule.index):
        raise ValueError('Unpaired daily sessions')

    differences = pd.DataFrame({key: difference_bps(reference[key], daily[key]) for key in FIELDS})
    flags = differences.abs() > THRESHOLD_BPS
    other_count = flags[['open', 'high', 'low']].sum(axis=1)
    common_direction = ((differences > THRESHOLD_BPS).all(axis=1)
                        | (differences < -THRESHOLD_BPS).all(axis=1))
    reference_outside = ~reference.close.between(daily.low, daily.high)
    daily_outside = ~daily.close.between(reference.low, reference.high)
    groups = {}
    for name, mask in (('flagged', flags.close), ('controls', ~flags.close)):
        groups[name] = {
            'sessions': int(mask.sum()),
            'over_threshold': {key: int(flags.loc[mask, key].sum()) for key in FIELDS},
            'other_fields_over_threshold': {
                str(n): int((other_count[mask] == n).sum()) for n in range(4)
            },
            'all_four_same_direction_over_threshold': int(common_direction[mask].sum()),
            'reference_close_outside_daily_range': int(reference_outside[mask].sum()),
            'daily_close_outside_reference_range': int(daily_outside[mask].sum()),
        }
    return {
        'groups': groups,
        'overnight_by_prior_close': overnight_differences(daily, reference, flags.close),
        'flagged_dates': [str(day.date()) for day in flags.index[flags.close]],
        'threshold_bps': THRESHOLD_BPS,
        'limits': 'Raw next-open gaps are price comparisons before costs. The final date has no successor. '
                  'No price repair, trade inference, '
                  'strategy selection or authorization to run the historical trial.',
    }


def audit(root=ROOT):
    baseline = audit_cache(root)
    if baseline['compared_daily_sessions'] != baseline['requested_sessions']:
        raise ValueError('Missing scheduled pairs')
    path = root/'data/raw/intraday'/f'alpaca_SPY_1Day_{START}_{END}.csv.gz'
    daily = read_bound_csv(root, baseline, path, usecols=['timestamp', *FIELDS])
    dates = pd.DatetimeIndex(pd.to_datetime(daily.pop('timestamp'), utc=True))
    daily.index = dates.tz_convert(NY).tz_localize(None).normalize()
    reference = read_bound_csv(root, baseline, root/'data/raw/SPY.csv', index_col=0, parse_dates=True)
    # The reference starts in 2006. Select unadjusted columns on the paired dates.
    reference = reference.loc[daily.index, [name.title() for name in FIELDS]]
    reference.columns = FIELDS
    result = compare_fields(daily, reference)
    if (len(daily) != baseline['requested_sessions']
            or result['flagged_dates'] != sorted(baseline['close_discrepancies_over_10bps'])):
        raise ValueError('Close denominator changed')
    verify_bindings(root, baseline)
    return {
        'audit_version': 'daily_field_audit_v2',
        'status': baseline['status'],
        'unchanged_input_issues': baseline['issues'],
        'source_sha256': baseline['source_sha256'],
        'manifest_sha256': baseline['manifest_sha256'],
        **result,
    }


def main():
    try:
        result = audit()
        rendered = json.dumps(result, indent=2, allow_nan=False)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, EOFError):
        print(json.dumps({'status': 'review_required', 'issues': ['invalid_daily_field_evidence']}))
        return 2
    print(rendered)
    return 2 if result['unchanged_input_issues'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
