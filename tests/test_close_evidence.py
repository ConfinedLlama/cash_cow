"""End-to-end historical CLI checks on small synthetic, hash-bound files."""
import json

import pandas as pd
import pytest

from cash_cow.data import sha256
from cash_cow.intraday import close_audit, input_audit
from test_intraday_input_audit import write_cache


def update_frame(path, column, value):
    frame = pd.read_csv(path)
    frame[column] = value
    frame.to_csv(path, index=False)
    if path.suffix == '.gz':
        manifest = path.with_suffix('.manifest.json')
    else:
        manifest = path.parents[1]/'manifest.json'
    payload = json.loads(manifest.read_bytes())
    entry = payload if path.suffix == '.gz' else payload['files']['SPY']
    entry['sha256'] = sha256(path)
    manifest.write_text(json.dumps(payload))


@pytest.fixture
def cache(tmp_path, monkeypatch):
    minute, daily = write_cache(tmp_path)
    update_frame(minute, 'close', 100.)
    # Keep the downloader contract and exercise real calendar generation,
    # limiting the synthetic diagnostic to Thanksgiving week.
    original = input_audit.diagnose
    monkeypatch.setattr(input_audit, 'diagnose', lambda m, d, r, *_:
                        original(m, d, r, '2022-11-23', '2022-11-26'))
    for module, name in ((input_audit, 'audit_cache'), (close_audit, 'audit')):
        run = getattr(module, name)
        monkeypatch.setattr(module, name, lambda run=run: run(tmp_path))
    return minute, daily, tmp_path/'data/raw/SPY.csv'


def assert_review(module, capsys):
    assert module.main() == 2
    output = capsys.readouterr()
    assert not output.err
    name = 'input' if module is input_audit else 'close'
    assert json.loads(output.out) == {
        'status': 'review_required', 'issues': [f'invalid_or_unreadable_{name}_evidence']}


@pytest.mark.parametrize('module', [input_audit, close_audit])
@pytest.mark.parametrize('case', ['boolean_daily', 'boolean_reference', 'overflow', 'underflow'])
def test_cli_invalid_price_math_is_sanitized(cache, module, case, capsys):
    _, daily, reference = cache
    if case == 'boolean_daily':
        update_frame(daily, 'close', True)
    elif case == 'boolean_reference':
        update_frame(reference, 'Close', True)
    else:
        large, small = 1e300, 1e-100
        update_frame(daily, 'close', small if case == 'overflow' else large)
        update_frame(reference, 'Close', large if case == 'overflow' else small)
    assert_review(module, capsys)


@pytest.mark.parametrize('price', [True, 1e-307])
def test_cli_rejects_invalid_minute_only_comparison(cache, price, capsys):
    update_frame(cache[0], 'close', price)
    assert_review(close_audit, capsys)
