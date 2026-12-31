import json
import math
from pathlib import Path
import subprocess
import sys

import pandas as pd
import pytest

from cash_cow.data import sha256
from cash_cow.intraday.input_audit import audit_cache, diagnose, difference_bps


def inputs():
    # Thanksgiving is absent; Friday is a 210-minute early close.
    minutes = pd.date_range('2022-11-23 09:30', periods=390, freq='min', tz='America/New_York')
    minutes = minutes.append(pd.date_range('2022-11-25 09:30', periods=210, freq='min', tz='America/New_York'))
    daily = pd.Series([100., 101.], index=pd.to_datetime(['2022-11-23', '2022-11-25']))
    return minutes, daily, daily.copy()


def test_calendar_diagnostic_accepts_holiday_and_early_close_without_mutation():
    minutes, daily, reference = inputs()
    before = daily.copy()
    result = diagnose(minutes, daily, reference, '2022-11-23', '2022-11-26')
    assert result['issues'] == []
    assert result['expected_regular_minutes'] == 600
    assert result['requested_sessions'] == 2
    pd.testing.assert_series_equal(daily, before)


def test_reports_all_gaps_discrepancies_and_utc_boundary_spillover():
    minutes, daily, reference = inputs()
    minutes = minutes.delete([0, 10, 500])
    minutes = pd.DatetimeIndex(['2022-11-22 19:01'], tz='America/New_York').append(minutes)
    reference *= 1.01
    result = diagnose(minutes, daily, reference, '2022-11-23', '2022-11-26')
    assert result['missing_minutes_by_session'] == {'2022-11-23': 2, '2022-11-25': 1}
    assert result['minute_rows_outside_local_date_interval'] == 1
    assert len(result['close_discrepancies_over_10bps']) == 2
    assert result['max_absolute_close_difference_bps'] == pytest.approx(100)


def test_close_threshold_excludes_exact_boundary_but_flags_next_price_in_both_directions():
    minutes, daily, reference = inputs()
    daily.iloc[:] = [102., 101.]
    reference.iloc[:] = [102.102, 100.899]
    result = diagnose(minutes, daily, reference, '2022-11-23', '2022-11-26')
    assert result['issues'] == []
    assert result['max_absolute_close_difference_bps'] == 10
    assert result['close_discrepancies_over_10bps'] == {}
    assert difference_bps(102.102, 102.) == 10
    assert difference_bps(100.899, 101.) == -10

    reference.iloc[:] = [math.nextafter(102.102, math.inf), math.nextafter(100.899, 0)]
    result = diagnose(minutes, daily, reference, '2022-11-23', '2022-11-26')
    assert result['issues'] == ['daily_close_difference_exceeds_10bps']
    flagged = result['close_discrepancies_over_10bps']
    assert flagged['2022-11-23'] > 10
    assert flagged['2022-11-25'] < -10


def test_close_difference_preserves_alignment_and_precision_across_sources():
    reference = pd.Series([102.102, 100.899], index=['a', 'b'], dtype='float32')
    comparison = pd.Series([101., 101.99999999999], index=['b', 'a'], dtype='float64')
    result = difference_bps(reference, comparison)
    assert result['a'] == difference_bps(reference['a'], comparison['a']) > 10
    assert result['b'] == -10


@pytest.mark.parametrize('a,b', [(1e-300, 1e300), (1e300, 1e-300)])
def test_close_difference_rejects_unrepresentable_ratios(a, b):
    with pytest.raises(ValueError, match='Unrepresentable'):
        difference_bps(a, b)


def test_missing_daily_and_reference_dates_are_explicit():
    minutes, daily, reference = inputs()
    result = diagnose(minutes, daily.iloc[:1], reference.iloc[1:], '2022-11-23', '2022-11-26')
    assert result['missing_daily_sessions'] == ['2022-11-25']
    assert result['missing_reference_closes'] == 1
    assert result['max_absolute_close_difference_bps'] is None


def test_invalid_timestamps_and_reserved_interval_fail_closed():
    minutes, daily, reference = inputs()
    off_grid = minutes.append(pd.DatetimeIndex([minutes[0]+pd.Timedelta(seconds=30)])).sort_values()
    for bad in (minutes.tz_localize(None), minutes.append(minutes[:1]), minutes[::-1], off_grid):
        with pytest.raises(ValueError, match='timestamps'):
            diagnose(bad, daily, reference, '2022-11-23', '2022-11-26')
    with pytest.raises(ValueError, match='interval'):
        diagnose(minutes, daily, reference, '2022-11-23', '2025-01-02')
    with pytest.raises(ValueError, match='daily close'):
        diagnose(minutes, daily.iloc[::-1], reference, '2022-11-23', '2022-11-26')


def test_missing_intervals_preserve_separate_runs_and_calendar_boundaries():
    minutes, daily, reference = inputs()
    # Two consecutive minutes, a later isolated minute, and gaps straddling a holiday.
    removed = [0, 1, 5, 389, 390]
    result = diagnose(minutes.delete(removed), daily, reference, '2022-11-23', '2022-11-26')
    intervals = result['missing_intervals']
    assert [x['minutes'] for x in intervals] == [2, 1, 1, 1]
    rebuilt = pd.DatetimeIndex([], tz=minutes.tz)
    for interval in intervals:
        rebuilt = rebuilt.append(pd.date_range(interval['start'], interval['end_exclusive'],
                                              freq='min', inclusive='left'))
    assert rebuilt.tz_convert(minutes.tz).equals(minutes[removed])
    assert sum(x['minutes'] for x in intervals) == result['missing_regular_minutes']


def write_cache(tmp_path, *, daily_timestamps=None):
    minutes, daily, reference = inputs()
    if daily_timestamps is None:
        daily_timestamps = daily.index.tz_localize('America/New_York')
    raw = tmp_path/'data/raw/intraday'
    raw.mkdir(parents=True)
    paths = []
    for timeframe in ('1Min', '1Day'):
        frame = pd.DataFrame({'timestamp': minutes}) if timeframe == '1Min' else pd.DataFrame({
            'timestamp': daily_timestamps, 'close': daily.to_numpy()})
        path = raw/f'alpaca_SPY_{timeframe}_2016-01-01_2025-01-01.csv.gz'
        frame.to_csv(path, index=False, compression='gzip')
        path.with_suffix('.manifest.json').write_text(json.dumps({
            'sha256': sha256(path), 'provider': 'Alpaca SIP', 'timeframe': timeframe,
            'start': '2016-01-01', 'end_exclusive': '2025-01-01',
            'rows': len(frame), 'adjustment': 'raw'}))
        paths.append(path)
    # Match the downloader's named exchange session index.
    reference.rename_axis('Date').rename('Close').to_csv(tmp_path/'data/raw/SPY.csv')
    (tmp_path/'data/manifest.json').write_text(json.dumps({
        'provider': 'Yahoo Finance via yfinance; unofficial personal research access',
        'start': '2006-01-01', 'end_exclusive': '2025-01-01',
        'files': {'SPY': {'sha256': sha256(tmp_path/'data/raw/SPY.csv'),
                          'rows': 2, 'first': '2022-11-23', 'last': '2022-11-25'}}}))
    return paths


def test_cache_audit_reads_only_verified_inputs_and_never_repairs(tmp_path):
    paths = write_cache(tmp_path)
    before = {str(p): sha256(p) for p in tmp_path.rglob('*') if p.is_file()}
    result = audit_cache(tmp_path)
    assert result['status'] == 'review_required'  # Deliberately incomplete fixed v4 fixture.
    assert result['missing_regular_minutes'] > 0
    assert len(result['source_sha256']) == 3
    assert len(result['manifest_sha256']) == 3
    assert all(before[str(tmp_path/path)] == digest
               for path, digest in result['manifest_sha256'].items())
    assert before == {str(p): sha256(p) for p in tmp_path.rglob('*') if p.is_file()}
    paths[0].write_bytes(b'corrupt')
    with pytest.raises(ValueError, match='hash mismatch'):
        audit_cache(tmp_path)


# Execute the actual CLI on synthetic disk evidence with network disabled.
# Only its fixed checkout root is replaced; no private cache is read or changed.
CLI = r"""
import socket, sys
from pathlib import Path
from cash_cow.intraday import input_audit as audit
root = Path(sys.argv[1])
def no_network(*args, **kwargs):
    raise AssertionError('Historical audit attempted network access')
socket.socket = no_network
original = audit.audit_cache
audit.audit_cache = lambda: original(root)
raise SystemExit(audit.main())
"""


def run_cli(root):
    return subprocess.run([sys.executable, '-c', CLI, str(root)],
                          cwd=Path(__file__).resolve().parents[1], capture_output=True,
                          text=True, timeout=30)


@pytest.mark.parametrize('case', ['wrong_feed', 'wrong_window', 'duplicate_hash',
                                  'duplicate_reference', 'future_minute', 'future_reference',
                                  'nan_pages', 'reference_overflow'])
def test_cli_rejects_hash_matching_but_conflicting_provenance(tmp_path, case):
    minute, daily = write_cache(tmp_path)
    reference = tmp_path/'data/raw/SPY.csv'
    manifest = tmp_path/'data/manifest.json'
    if case in ('wrong_feed', 'duplicate_hash', 'future_minute', 'nan_pages'):
        manifest = minute.with_suffix('.manifest.json')
    elif case == 'wrong_window':
        manifest = daily.with_suffix('.manifest.json')
    data = json.loads(manifest.read_bytes())
    if case == 'wrong_feed':
        data['provider'] = 'PRIVATE_MARKER'
    elif case == 'wrong_window':
        data['end_exclusive'] = '2025-01-02'
    elif case == 'future_minute':
        frame = pd.read_csv(minute)
        # Within the prior New York date but after the UTC download boundary.
        frame.loc[len(frame)-1, 'timestamp'] = '2024-12-31 19:00:00-05:00'
        frame.to_csv(minute, index=False, compression='gzip')
        data['sha256'] = sha256(minute)
    elif case == 'future_reference':
        frame = pd.read_csv(reference, index_col=0)
        frame.loc['2025-01-02'] = 1.
        frame.to_csv(reference)
        data['files']['SPY'].update(sha256=sha256(reference), rows=3, last='2025-01-02')
    raw = json.dumps(data)
    if case in ('duplicate_hash', 'duplicate_reference'):
        raw = raw.replace('"sha256":', '"sha256": "PRIVATE_MARKER", "sha256":', 1)
    elif case == 'nan_pages':
        raw = raw.replace('"sha256":', '"pages": NaN, "sha256":', 1)
    elif case == 'reference_overflow':
        raw = raw.replace('"sha256":', '"metadata": {"value": 1e999}, "sha256":', 1)
    manifest.write_text(raw)
    before = {p: sha256(p) for p in tmp_path.rglob('*') if p.is_file()}
    result = run_cli(tmp_path)
    assert result.returncode == 2
    assert not result.stderr
    assert json.loads(result.stdout) == {
        'status': 'review_required', 'issues': ['invalid_or_unreadable_input_evidence']}
    assert before == {p: sha256(p) for p in before}


@pytest.mark.parametrize('kind,field,value', [
    ('1Min', 'timeframe', '1Day'), ('1Day', 'adjustment', 'split'),
    ('1Min', 'feed', 'iex'), ('1Day', 'symbol', 'OTHER'),
    ('1Min', 'rows', 601), ('1Day', 'rows', 2.0), ('1Min', 'start', '2015-01-01'),
    ('reference', 'provider', 'other'), ('reference', 'end_exclusive', '2026-01-01'),
    ('SPY', 'rows', True), ('SPY', 'first', '2022-11-22'), ('SPY', 'last', '2022-11-26'),
])
def test_manifest_roles_and_counts_are_checked_before_calendar_work(tmp_path, kind, field, value):
    minute, daily = write_cache(tmp_path)
    path = (tmp_path/'data/manifest.json' if kind in ('reference', 'SPY')
            else (minute if kind == '1Min' else daily).with_suffix('.manifest.json'))
    data = json.loads(path.read_bytes())
    entry = data['files']['SPY'] if kind == 'SPY' else data
    entry[field] = value
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='provenance'):
        audit_cache(tmp_path)


@pytest.mark.parametrize('timestamp', [
    '2022-11-23T21:00:00.000000000Z',  # Session close, same local date.
    '2022-11-23T05:00:00.000000001Z',  # One nanosecond past midnight.
    '2022-07-15T05:00:00.000000000Z',  # 01:00 during daylight saving time.
])
def test_cli_rejects_daily_bars_away_from_new_york_midnight(tmp_path, timestamp):
    write_cache(tmp_path, daily_timestamps=[timestamp, '2022-11-25T05:00:00.000000000Z'])
    result = run_cli(tmp_path)
    assert result.returncode == 2 and result.stderr == ''
    assert json.loads(result.stdout) == {
        'status': 'review_required', 'issues': ['invalid_or_unreadable_input_evidence']}


def test_cli_recognizes_new_york_midnight_in_both_utc_offsets(tmp_path):
    write_cache(tmp_path, daily_timestamps=['2022-07-15T04:00:00Z', '2022-11-25T05:00:00Z'])
    result = run_cli(tmp_path)
    assert result.returncode == 2 and result.stderr == ''
    report = json.loads(result.stdout)
    # The first daily bar has moved to July. Only November 25 still has a reference.
    assert report['compared_daily_sessions'] == 1
    assert '2022-07-15' not in report['missing_daily_sessions']
    assert '2022-11-23' in report['missing_daily_sessions']


def test_cli_rejects_reference_drift_against_original_manifest(tmp_path):
    write_cache(tmp_path)
    reference_path = tmp_path/'data/raw/SPY.csv'
    reference = pd.read_csv(reference_path, index_col=0)
    reference['Close'] *= 1.10
    reference.to_csv(reference_path)
    before = {str(p): sha256(p) for p in tmp_path.rglob('*') if p.is_file()}
    result = run_cli(tmp_path)
    assert result.returncode == 2
    report = json.loads(result.stdout)
    assert report['issues'] == ['invalid_or_unreadable_input_evidence']
    assert 'close_discrepancies_over_10bps' not in report
    assert result.stderr == ''
    assert before == {str(p): sha256(p) for p in tmp_path.rglob('*') if p.is_file()}


@pytest.mark.parametrize('kind', ['missing_manifest', 'missing_reference_hash',
                                  'invalid_hash', 'minute_drift', 'daily_drift'])
def test_cli_sanitizes_unverifiable_cache_without_diagnostics(tmp_path, kind):
    paths = write_cache(tmp_path)
    manifest = tmp_path/'data/manifest.json'
    if kind == 'missing_manifest':
        manifest.unlink()
    elif kind in ('missing_reference_hash', 'invalid_hash'):
        data = json.loads(manifest.read_bytes())
        entry = data['files']['SPY']
        if kind == 'missing_reference_hash':
            entry.pop('sha256')
        else:
            entry['sha256'] = 'private-invalid-value'
        manifest.write_text(json.dumps(data))
    else:
        path = paths[0 if kind == 'minute_drift' else 1]
        path.write_bytes(path.read_bytes()+b'changed')
    result = run_cli(tmp_path)
    assert result.returncode == 2
    assert json.loads(result.stdout) == {
        'status': 'review_required', 'issues': ['invalid_or_unreadable_input_evidence']}
    assert result.stderr == ''
    assert 'private-invalid-value' not in result.stdout


@pytest.mark.parametrize('name', ['data/raw/SPY.csv', 'data/manifest.json',
    'data/raw/intraday/alpaca_SPY_1Min_2016-01-01_2025-01-01.csv.gz',
    'data/raw/intraday/alpaca_SPY_1Day_2016-01-01_2025-01-01.csv.manifest.json'])
def test_source_or_manifest_changes_during_analysis_are_refused(tmp_path, monkeypatch, name):
    from cash_cow.intraday import input_audit
    write_cache(tmp_path)
    # Avoid repeating the nine-year calendar calculation; only the final
    # integrity guard is under test here, after the real CSV loaders ran.
    def analyze(*args):
        path = tmp_path/name
        path.write_bytes(path.read_bytes()+b'changed')
        return {'issues': []}
    monkeypatch.setattr(input_audit, 'diagnose', analyze)
    with pytest.raises(ValueError, match='evidence changed'):
        audit_cache(tmp_path)


def test_cli_reports_absences_shared_by_both_sources(tmp_path):
    write_cache(tmp_path)
    result = run_cli(tmp_path)
    assert result.returncode == 2 and result.stderr == ''
    report = json.loads(result.stdout)
    # Only Nov 23 and 25 exist in this nine-year synthetic cache.
    assert report['missing_reference_closes'] == report['requested_sessions'] - 2
    assert report['missing_reference_dates'] == report['missing_daily_sessions']
    assert report['compared_daily_sessions'] == 2
    assert 'missing_reference_closes' in report['issues']


def test_off_calendar_rows_do_not_inflate_reference_gaps_or_discrepancies():
    minutes, daily, reference = inputs()
    extra = pd.Timestamp('2022-11-24')
    daily.loc[extra] = 500.
    for include_extra in (False, True):
        if include_extra:
            reference.loc[extra] = 100.
        result = diagnose(minutes, daily.sort_index(), reference.sort_index(), '2022-11-23', '2022-11-26')
        expected = ['unexpected_daily_sessions']
        if include_extra:
            expected.append('unexpected_reference_closes')
        assert result['issues'] == expected
        assert result['unexpected_reference_dates'] == (['2022-11-24'] if include_extra else [])
        assert result['missing_reference_dates'] == []
        assert result['compared_daily_sessions'] == 2
        assert result['max_absolute_close_difference_bps'] == 0


def test_reference_only_holiday_and_weekend_fail_without_counting_wider_history():
    minutes, daily, reference = inputs()
    # Both outer rows are outside the requested half-open interval.
    for date in ('2015-12-31', '2022-11-24', '2022-11-26', '2022-11-27'):
        reference.loc[pd.Timestamp(date)] = 500.
    result = diagnose(minutes, daily, reference.sort_index(), '2022-11-23', '2022-11-27')
    assert result['status'] == 'review_required'
    assert result['issues'] == ['unexpected_reference_closes']
    assert result['unexpected_reference_closes'] == 2
    assert result['unexpected_reference_dates'] == ['2022-11-24', '2022-11-26']
    assert result['missing_reference_closes'] == 0
    assert result['compared_daily_sessions'] == result['requested_sessions'] == 2
    assert result['close_discrepancies_over_10bps'] == {}


def test_cli_exposes_unscheduled_reference_even_when_scheduled_pairs_match(tmp_path):
    write_cache(tmp_path)
    path = tmp_path/'data/raw/SPY.csv'
    frame = pd.read_csv(path, index_col=0)
    frame.loc['2022-11-24'] = 500.
    frame.loc['2015-12-31'] = 100.
    frame.sort_index().to_csv(path)
    manifest = tmp_path/'data/manifest.json'
    data = json.loads(manifest.read_bytes())
    data['files']['SPY'].update(sha256=sha256(path), rows=len(frame), first='2015-12-31')
    manifest.write_text(json.dumps(data))
    result = run_cli(tmp_path)
    assert result.returncode == 2 and result.stderr == ''
    report = json.loads(result.stdout)
    assert 'unexpected_reference_closes' in report['issues']
    assert report['unexpected_reference_dates'] == ['2022-11-24']
    assert report['unexpected_daily_sessions'] == []
    assert report['compared_daily_sessions'] == 2
    assert report['missing_reference_closes'] == report['requested_sessions'] - 2


def test_closed_date_minutes_require_review_even_with_a_complete_grid():
    minutes, daily, reference = inputs()
    # UTC inputs straddle the 09:30 inclusive and 16:00 exclusive NY boundaries.
    extra = pd.DatetimeIndex(['2022-11-24 14:29', '2022-11-24 14:30', '2022-11-24 20:59',
                              '2022-11-24 21:00', '2022-11-26 17:00'], tz='UTC')
    observed = minutes.tz_convert('UTC').union(extra)
    result = diagnose(observed, daily, reference, '2022-11-23', '2022-11-27')
    assert result['status'] == 'review_required'
    assert result['issues'] == ['daytime_minutes_on_closed_dates']
    assert result['daytime_minutes_on_closed_dates'] == 3
    assert result['daytime_minutes_by_closed_date'] == {'2022-11-24': 2, '2022-11-26': 1}
    assert result['expected_regular_minutes'] == 600
    assert result['missing_regular_minutes'] == 0
    assert result['compared_daily_sessions'] == 2


def test_extended_hours_and_outside_rows_stay_separate_from_closed_dates():
    minutes, daily, reference = inputs()
    extra = pd.DatetimeIndex(['2022-11-23 07:59', '2022-11-23 16:00',
                              '2022-11-25 13:00', '2022-11-25 15:59'], tz=minutes.tz)
    observed = minutes.union(extra)
    result = diagnose(observed, daily, reference, '2022-11-23', '2022-11-26')
    assert result['issues'] == []
    outside = pd.DatetimeIndex(['2022-11-26 12:00'], tz=minutes.tz)
    result = diagnose(observed.union(outside), daily, reference, '2022-11-23', '2022-11-26')
    assert result['issues'] == ['minute_rows_outside_local_date_interval']
    assert result['daytime_minutes_on_closed_dates'] == 0
    assert result['daytime_minutes_by_closed_date'] == {}


def test_cli_reports_digest_matched_holiday_minutes_alongside_gaps(tmp_path):
    minute, _ = write_cache(tmp_path)
    frame = pd.read_csv(minute)
    frame.loc[len(frame), 'timestamp'] = '2022-11-24 12:00:00-05:00'
    frame.sort_values('timestamp').to_csv(minute, index=False, compression='gzip')
    manifest = minute.with_suffix('.manifest.json')
    data = json.loads(manifest.read_bytes())
    data.update(sha256=sha256(minute), rows=len(frame))
    manifest.write_text(json.dumps(data))
    result = run_cli(tmp_path)
    assert result.returncode == 2 and result.stderr == ''
    report = json.loads(result.stdout)
    assert 'daytime_minutes_on_closed_dates' in report['issues']
    assert report['daytime_minutes_by_closed_date'] == {'2022-11-24': 1}
    assert report['missing_regular_minutes'] == report['expected_regular_minutes'] - 600
