"""Synthetic archive-to-CLI validation; no licensed data or network access."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile

import pandas as pd
import pytest


def write_archive(root, daily_kind):
    raw = root/'data/raw/intraday'
    raw.mkdir(parents=True)
    minutes = pd.date_range('2022-08-01 09:30', periods=390, freq='min').append(
        pd.date_range('2022-08-02 09:30', periods=390, freq='min'))
    prices = [100.]*390+[101.]*390
    minute = pd.DataFrame({'timestamp': minutes, 'open': prices, 'high': prices,
                          'low': prices, 'close': prices, 'volume': 100.})
    daily = pd.DataFrame({'date': pd.to_datetime(['2022-08-01', '2022-08-02']),
                          'close': [100., 101.], 'dividend': 0., 'split': float('nan')})
    reference = daily.set_index('date')['close'].rename('Close')
    if daily_kind == 'reversed':
        daily = daily.iloc[::-1]
    elif daily_kind == 'duplicate':
        daily = pd.concat([daily, daily.iloc[-1:]])
    elif daily_kind == 'nonmidnight':
        daily['date'] += pd.Timedelta(hours=1)
    elif daily_kind == 'nan':
        daily.loc[0, 'close'] = float('nan')
    elif daily_kind == 'nonpositive':
        daily.loc[0, 'close'] = 0.
    elif daily_kind == 'infinite':
        daily.loc[0, 'close'] = float('inf')
    elif daily_kind == 'boolean':
        daily['close'] = [True, False]
    entries = {'minute_by_symbol/SPY_minute.csv': minute.to_csv(index=False).encode(),
               'day_by_symbol/SPY_day.csv': daily.to_csv(index=False).encode()}
    manifest = {'files': [{'name': name, 'sha256': hashlib.sha256(value).hexdigest()}
                          for name, value in entries.items()]}
    with zipfile.ZipFile(raw/'stocks_sample_2022H2.zip', 'w') as archive:
        for name, value in entries.items():
            archive.writestr(name, value)
        archive.writestr('manifest.json', json.dumps(manifest))
        archive.writestr('README.md', 'Synthetic test archive')
        archive.writestr('LICENSE.txt', 'Synthetic test fixture only')
    reference.to_csv(root/'data/raw/SPY.csv')
    return raw/'stocks_sample_2022H2.zip'


CLI = r'''
import runpy, socket, sys
import requests  # Import TLS classes before disabling socket construction.
from pathlib import Path
import cash_cow.data as data
data.ROOT = Path(sys.argv[1])
def no_network(*args, **kwargs):
    raise AssertionError('Cached synthetic validation attempted network access')
socket.socket = no_network
sys.argv = ['cash_cow.intraday.data']
runpy.run_module('cash_cow.intraday.data', run_name='__main__')
'''


def run_cli(root):
    return subprocess.run([sys.executable, '-c', CLI, str(root)],
                          cwd=Path(__file__).resolve().parents[1], capture_output=True,
                          text=True, timeout=15)


@pytest.mark.parametrize('kind', ['reversed', 'duplicate', 'nonmidnight', 'nan',
                                  'nonpositive', 'infinite', 'boolean'])
def test_cli_rejects_invalid_daily_source_before_feature_generation(tmp_path, kind):
    source = write_archive(tmp_path, kind)
    before = source.read_bytes()
    result = run_cli(tmp_path)
    assert result.returncode != 0
    assert 'Invalid daily' in result.stderr
    assert not (tmp_path/'data/manifest_v3.json').exists()
    assert source.read_bytes() == before


def test_cli_retains_valid_archive_and_daily_close_diagnostic(tmp_path):
    source = write_archive(tmp_path, 'valid')
    before = source.read_bytes()
    result = run_cli(tmp_path)
    assert result.returncode == 0, result.stderr
    report = json.loads((tmp_path/'data/manifest_v3.json').read_text())
    assert report['validation']['sessions'] == 2
    assert report['validation']['regular_bars'] == 780
    assert report['validation']['max_daily_vs_last_minute_close_bps'] == 0
    assert report['validation']['yahoo_daily_close_max_difference_bps'] == 0
    assert source.read_bytes() == before
