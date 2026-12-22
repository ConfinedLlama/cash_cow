"""Synthetic CSVs with matching hashes, exercised through the offline input CLI."""
import gzip
import json

import pandas as pd
import pytest

from cash_cow.data import sha256
from cash_cow.intraday.input_audit import _bar_timestamps, _check_records
from test_intraday_input_audit import run_cli, write_cache


@pytest.mark.parametrize('source,case', [
    ('minute', 'extra'),
    ('daily', 'extra'),
    ('reference', 'extra'),
    ('minute', 'short'),
    ('daily', 'short'),
    ('reference', 'short'),
    ('daily', 'nul'),
    ('reference', 'blank'),
    ('minute', 'duplicate'),
    ('daily', 'duplicate'),
    ('reference', 'duplicate'),
    ('minute', 'rollover'),
    ('daily', 'rollover'),
    ('minute', 'naive'),
    ('daily', 'naive'),
    ('minute', 'subnanosecond'),
    ('daily', 'subnanosecond'),
])
def test_cli_rejects_ambiguous_csv_before_publishing_diagnostics(tmp_path, source, case):
    minute, daily = write_cache(tmp_path)
    if source == 'reference':
        path = tmp_path/'data/raw/SPY.csv'
        manifest = tmp_path/'data/manifest.json'
        lines = path.read_text().splitlines()
    else:
        path = minute if source == 'minute' else daily
        manifest = path.with_suffix('.manifest.json')
        lines = gzip.decompress(path.read_bytes()).decode().splitlines()

    if case == 'extra':
        lines[-1] += ',PRIVATE_MARKER'
    elif case == 'short':
        # The projected fields still exist. The last row lacks a trailing field.
        lines[0] += ',other'
        lines[1:-1] = [line + ',"text, with a comma"' for line in lines[1:-1]]
    elif case == 'nul':
        lines[-1] += '\x00PRIVATE_MARKER'
    elif case == 'blank':
        lines.insert(2, '')
    elif case == 'duplicate':
        # A quoted duplicate would silently become timestamp.1, close.1 or Close.1.
        field = {'minute': 'timestamp', 'daily': 'close', 'reference': 'Close'}[source]
        lines = [lines[0] + f',"{field}"'] + [line + ',PRIVATE_MARKER' for line in lines[1:]]
    elif case == 'rollover':
        # A valid first row lets pandas infer a format. Later :60 values
        # can then become a valid minute or the next day's midnight.
        if source == 'minute':
            lines[2] = '2022-11-23 09:30:60-05:00'
        else:
            lines[2] = lines[2].replace('2022-11-25 00:00:00', '2022-11-24 23:59:60')
    elif case == 'naive':
        lines = [line.replace('-05:00', '') for line in lines]
    else:
        lines = [line.replace('-05:00', '.0000000001-05:00') for line in lines]

    content = ('\n'.join(lines) + '\n').encode()
    path.write_bytes(content if source == 'reference' else gzip.compress(content))
    metadata = json.loads(manifest.read_bytes())
    entry = metadata['files']['SPY'] if source == 'reference' else metadata
    entry['sha256'] = sha256(path)
    manifest.write_text(json.dumps(metadata))
    before = {p: sha256(p) for p in tmp_path.rglob('*') if p.is_file()}
    result = run_cli(tmp_path)
    assert result.returncode == 2
    assert result.stderr == ''
    assert json.loads(result.stdout) == {
        'status': 'review_required', 'issues': ['invalid_or_unreadable_input_evidence']}
    assert before == {p: sha256(p) for p in before}


@pytest.mark.parametrize('value', [
    '2022-11-23T14:30:00Z',
    '2022-11-23 09:30:00-05:00',
    '2022-11-23T20:00:00.000000001+0530',
])
def test_bar_timestamps_preserve_explicit_offsets_and_nanoseconds(value):
    index = _bar_timestamps(pd.DataFrame({'timestamp': [value]}))
    assert index[0] == pd.Timestamp(value).tz_convert('UTC')


@pytest.mark.parametrize('value', [
    '2022-11-23T24:00:00Z',
    '2022-11-23T14:60Z',
    '2022-11-23T14:30:60Z',
    '2022-11-23T14:30:00+00:60',
    '2022-11-23T14:30:00.0000000000Z',
    1669213800000000000,
    None,
])
def test_invalid_clocks_cannot_acquire_an_inferred_timezone_or_precision(value):
    with pytest.raises(ValueError):
        _bar_timestamps(pd.DataFrame({'timestamp': [value]}))


@pytest.mark.parametrize('compressed', [True, False])
def test_record_check_accepts_embedded_commas_and_newlines_but_not_unclosed_quotes(compressed):
    data = b'\xef\xbb\xbfdate,comment\r\n2022-11-23,"a,b\r\nc"\r\n'
    _check_records(gzip.compress(data) if compressed else data, compressed)
    broken = data[:-3]
    with pytest.raises(ValueError, match="Invalid cached CSV syntax"):
        _check_records(gzip.compress(broken) if compressed else broken, compressed)
