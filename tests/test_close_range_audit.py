import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pandas as pd
import pytest

from cash_cow.intraday.close_range_audit import compare_ranges


def fixture():
    index = pd.date_range('2023-11-24T14:30:00Z', periods=211, freq='min')
    minute = pd.DataFrame({'low': 100., 'high': 101.}, index=index)
    day = pd.DatetimeIndex(['2023-11-24'])
    daily, reference = pd.Series([100.5], index=day), pd.Series([102.], index=day)
    minute.loc[index[-1], ['low', 'high']] = [101., 103.]
    return minute, daily, reference


def test_early_close_timing_and_boundary_range_do_not_select_a_source():
    minute, daily, reference = fixture()
    before = minute.copy(deep=True)
    result = compare_ranges(minute, daily, reference)
    row = result['original_discrepancy_rows'][0]
    assert row['expected_regular_minutes'] == 210
    assert row['missing_regular_minutes'] == 0
    assert row['daily']['latest_containing_bar_end_minutes_before_close'] == 0
    assert row['daily']['inside_final_regular_minute_range'] is True
    assert row['reference']['observed_regular_envelope_relation'] == 'above'
    assert row['reference']['containing_regular_bars'] == 0
    assert row['reference']['latest_containing_bar_end_minutes_before_close'] is None
    assert row['reference']['inside_close_boundary_minute_range'] is True
    assert row['daily']['inside_close_boundary_minute_range'] is False
    pd.testing.assert_frame_equal(minute, before)


def test_missing_exact_bar_is_unavailable_not_replaced_by_last_observed():
    minute, daily, reference = fixture()
    result = compare_ranges(minute.iloc[:-2], daily, reference)
    row = result['original_discrepancy_rows'][0]
    assert row['missing_regular_minutes'] == 1
    assert row['final_regular_minute_available'] is False
    assert row['daily']['inside_final_regular_minute_range'] is None
    assert row['daily']['latest_containing_bar_end_minutes_before_close'] == 1
    assert row['reference']['inside_close_boundary_minute_range'] is None


def test_no_regular_observations_does_not_invent_an_envelope():
    minute, daily, reference = fixture()
    result = compare_ranges(minute.iloc[-1:], daily, reference)
    row = result['original_discrepancy_rows'][0]
    assert row['missing_regular_minutes'] == 210
    assert row['daily']['inside_any_observed_regular_range'] is None
    assert row['daily']['observed_regular_envelope_relation'] is None
    assert result['summary']['original_discrepancies']['daily']['regular_envelope_unavailable_sessions'] == 1


def test_range_envelope_is_not_same_as_membership_and_boundaries_are_inclusive():
    minute, daily, reference = fixture()
    minute.loc[minute.index[:-1], ['low', 'high']] = [99., 100.]
    minute.loc[minute.index[0], ['low', 'high']] = [101., 102.]
    row = compare_ranges(minute, daily, reference)['original_discrepancy_rows'][0]
    assert row['daily']['observed_regular_envelope_relation'] == 'inside'
    assert row['daily']['inside_any_observed_regular_range'] is False
    assert row['reference']['containing_regular_bars'] == 1
    assert row['reference']['latest_containing_bar_end_minutes_before_close'] == 209


def test_controls_are_retained_and_daylight_saving_close_is_calendar_based():
    index = pd.DatetimeIndex(['2024-03-08T20:59:00Z', '2024-03-11T19:59:00Z'])
    minute = pd.DataFrame({'low': [99., 99.], 'high': [101., 101.]}, index=index)
    days = pd.DatetimeIndex(['2024-03-08', '2024-03-11'])
    daily = pd.Series([100., 100.], index=days)
    result = compare_ranges(minute, daily, daily.copy())
    assert result['sessions'] == 2
    controls = result['summary']['within_threshold_controls']
    assert controls['sessions'] == 2
    assert controls['missing_regular_minutes'] == 778
    assert controls['daily']['inside_final_regular_minute_range_sessions'] == 2
    assert result['summary']['original_discrepancies']['sessions'] == 0


@pytest.mark.parametrize('kind', ['duplicate', 'offgrid', 'unordered', 'nan', 'inverted_range',
                                  'bool', 'holdout', 'daily_duplicate', 'missing_day', 'overflow'])
def test_invalid_or_out_of_protocol_evidence_is_rejected(kind):
    minute, daily, reference = fixture()
    if kind == 'duplicate': minute = pd.concat([minute, minute.iloc[-1:]])
    elif kind == 'offgrid': minute.index += pd.Timedelta(seconds=1)
    elif kind == 'unordered': minute = minute.iloc[::-1]
    elif kind == 'nan': minute.iloc[0, 0] = float('nan')
    elif kind == 'inverted_range': minute.iloc[0, 0] = 999.
    elif kind == 'bool': minute['low'] = True
    elif kind == 'holdout': minute.index += pd.Timedelta(days=500)
    elif kind == 'daily_duplicate':
        daily = pd.concat([daily, daily])
        reference = pd.concat([reference, reference])
    elif kind == 'missing_day':
        daily.loc[pd.Timestamp('2023-11-28')] = 100.
        reference = daily.copy()
    elif kind == 'overflow':
        daily.iloc[0] = 1e-300
        reference.iloc[0] = 1e300
    with pytest.raises(ValueError):
        compare_ranges(minute, daily, reference)


def write_cache(root, malformed=False):
    raw = root/'data/raw/intraday'
    raw.mkdir(parents=True)
    minute, daily, reference = fixture()
    if malformed: minute.iloc[0, 0] = float('nan')
    frames = {'1Min': minute.rename_axis('timestamp').reset_index(),
              '1Day': pd.DataFrame({'timestamp': ['2023-11-24T05:00:00Z'], 'close': daily.to_numpy()})}
    sources = {}
    for timeframe, frame in frames.items():
        path = raw/f'alpaca_SPY_{timeframe}_2016-01-01_2025-01-01.csv.gz'
        frame.to_csv(path, index=False, compression='gzip')
        sources[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    path = root/'data/raw/SPY.csv'
    reference.rename('Close').to_csv(path)
    sources[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    baseline = {'status': 'review_required', 'issues': ['daily_close_difference_exceeds_10bps'],
                'source_sha256': sources, 'manifest_sha256': {}}
    (root/'baseline.json').write_text(json.dumps(baseline))
    return sources


CLI = r'''
import json, socket, sys
from pathlib import Path
import cash_cow.data as data
data.ROOT = Path(sys.argv[1])
from cash_cow.intraday import close_range_audit as module
def no_network(*args, **kwargs):
    raise AssertionError('Offline range audit attempted networking')
socket.socket = no_network
# Existing input auditing is independently tested. This subprocess exercises
# actual verified-byte CSV loading, range analysis and the CLI consumer.
module.audit_cache = lambda root: json.loads((root/'baseline.json').read_text())
raise SystemExit(module.main())
'''


@pytest.mark.parametrize('malformed', [False, True])
def test_cli_loads_bound_bytes_preserves_review_and_emits_no_prices(tmp_path, malformed):
    sources = write_cache(tmp_path, malformed)
    result = subprocess.run([sys.executable, '-c', CLI, str(tmp_path)], capture_output=True, text=True,
                            cwd=Path(__file__).resolve().parents[1], timeout=15)
    assert result.returncode == 2
    assert not result.stderr
    parsed = json.loads(result.stdout)
    assert str(tmp_path) not in result.stdout
    assert '100.5' not in result.stdout
    if malformed:
        assert parsed['issues'] == ['invalid_or_unreadable_close_range_evidence']
        assert 'summary' not in parsed
    else:
        assert parsed['unchanged_input_issues'] == ['daily_close_difference_exceeds_10bps']
        assert parsed['summary']['original_discrepancies']['sessions'] == 1
        assert parsed['source_sha256'] == sources
    for path, digest in sources.items():
        assert hashlib.sha256((tmp_path/path).read_bytes()).hexdigest() == digest
