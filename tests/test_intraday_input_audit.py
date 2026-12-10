import json
from pathlib import Path
import subprocess
import sys

import pandas as pd
import pytest

from cash_cow.data import sha256
from cash_cow.intraday.input_audit import audit_cache, diagnose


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


def write_cache(tmp_path):
    minutes, daily, reference = inputs()
    raw = tmp_path/'data/raw/intraday'
    raw.mkdir(parents=True)
    paths = []
    for timeframe in ('1Min', '1Day'):
        frame = pd.DataFrame({'timestamp': minutes}) if timeframe == '1Min' else pd.DataFrame({
            'timestamp': daily.index.tz_localize('America/New_York'), 'close': daily.to_numpy()})
        path = raw/f'alpaca_SPY_{timeframe}_2016-01-01_2025-01-01.csv.gz'
        frame.to_csv(path, index=False, compression='gzip')
        path.with_suffix('.manifest.json').write_text(json.dumps({'sha256': sha256(path)}))
        paths.append(path)
    reference.rename('Close').to_csv(tmp_path/'data/raw/SPY.csv')
    (tmp_path/'data/manifest.json').write_text(json.dumps({
        'files': {'SPY': {'sha256': sha256(tmp_path/'data/raw/SPY.csv')}}}))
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
    elif kind == 'missing_reference_hash':
        manifest.write_text('{}')
    elif kind == 'invalid_hash':
        manifest.write_text(json.dumps({'files': {'SPY': {'sha256': 'private-invalid-value'}}}))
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
