"""Full-calendar synthetic CLI validation, without market-data downloads."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd
import pandas_market_calendars as mcal
import pytest
from cash_cow.intraday.multiyear import validate_reference_observations


@pytest.fixture(scope='module')
def complete_cache(tmp_path_factory):
    root = tmp_path_factory.mktemp('synthetic_intraday_cache')
    raw = root/'data/raw/intraday'
    raw.mkdir(parents=True)
    schedule = mcal.get_calendar('NYSE').schedule('2016-01-01', '2024-12-31')
    minute_ns = np.concatenate([np.arange(row.market_open.value, row.market_close.value,
                                         60_000_000_000, dtype=np.int64)
                                for row in schedule.itertuples()])
    for timeframe, timestamps in [('1Min', pd.to_datetime(minute_ns, utc=True)),
                                   ('1Day', schedule.index.tz_localize('America/New_York'))]:
        frame = pd.DataFrame({'timestamp': timestamps, 'open': 100., 'high': 100.,
                              'low': 100., 'close': 100., 'volume': 100.})
        path = raw/f'alpaca_SPY_{timeframe}_2016-01-01_2025-01-01.csv.gz'
        frame.to_csv(path, index=False, compression='gzip')
        path.with_suffix('.manifest.json').write_text(json.dumps({
            'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}))
    pd.DataFrame({'Close': 100., 'Dividends': 0., 'Stock Splits': 0.}, index=schedule.index).to_csv(
        root/'data/raw/SPY.csv')
    return root


def copy_reference_with_shared_readonly_bars(cache, root):
    raw = root/'data/raw/intraday'
    raw.mkdir(parents=True)
    for source in (cache/'data/raw/intraday').iterdir():
        (raw/source.name).symlink_to(source)
    reference_path = root/'data/raw/SPY.csv'
    reference_path.write_bytes((cache/'data/raw/SPY.csv').read_bytes())
    return reference_path


CLI = r'''
import socket, sys
from pathlib import Path
from cash_cow.intraday import multiyear as module
module.ROOT = Path(sys.argv[1])
module.RAW = module.ROOT/'data/raw/intraday'
def no_network(*args, **kwargs):
    raise AssertionError('Offline validation attempted network access')
socket.socket = no_network
sys.argv = ['multiyear', '--validate-only']
module.main()
'''


@pytest.mark.parametrize('field,value', [('Close', float('nan')), ('Dividends', float('inf'))])
def test_cli_rejects_invalid_reference_before_exporting_validation(tmp_path, complete_cache, field, value):
    reference_path = copy_reference_with_shared_readonly_bars(complete_cache, tmp_path)
    reference = pd.read_csv(reference_path, index_col=0)
    reference.loc[reference.index[100], field] = value
    reference.to_csv(reference_path)
    before = reference_path.read_bytes()
    result = subprocess.run([sys.executable, '-c', CLI, str(tmp_path)],
                            cwd=Path(__file__).resolve().parents[1], capture_output=True,
                            text=True, timeout=60)
    assert result.returncode != 0
    assert 'Invalid independent reference observations' in result.stderr
    assert not (tmp_path/'data/manifest_v4.json').exists()
    assert reference_path.read_bytes() == before


def test_cli_accepts_complete_valid_reference_without_mutating_sources(tmp_path, complete_cache):
    reference_path = copy_reference_with_shared_readonly_bars(complete_cache, tmp_path)
    before = reference_path.read_bytes()
    result = subprocess.run([sys.executable, '-c', CLI, str(tmp_path)],
                            cwd=Path(__file__).resolve().parents[1], capture_output=True,
                            text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    audit = json.loads(result.stdout)
    assert audit['sessions'] == len(pd.read_csv(reference_path))
    assert audit['missing_minutes'] == 0
    assert audit['daily_cross_provider_max_difference_bps'] == 0
    assert (tmp_path/'data/manifest_v4.json').exists()
    assert reference_path.read_bytes() == before


@pytest.mark.parametrize('field,value', [
    ('Close', 0), ('Close', -1), ('Close', float('inf')), ('Close', 'bad'),
    ('Close', True), ('Dividends', -1), ('Dividends', float('nan')),
    ('Dividends', False), ('Stock Splits', float('nan')), ('Stock Splits', float('inf')),
])
def test_reference_rejects_malformed_observations(field, value):
    reference = pd.DataFrame({'Close': [100.], 'Dividends': [0.], 'Stock Splits': [0.]})
    reference[field] = value
    with pytest.raises(ValueError, match='Invalid independent reference observations'):
        validate_reference_observations(reference)


def test_reference_rejects_missing_required_field():
    with pytest.raises(ValueError, match='Invalid independent reference observations'):
        validate_reference_observations(pd.DataFrame({'Close': [100.], 'Dividends': [0.]}))
