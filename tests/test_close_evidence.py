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


@pytest.mark.parametrize('which', ['minute', 'daily', 'reference'])
def test_cli_detects_manifest_changes_during_comparison(cache, capsys, monkeypatch, which):
    minute, daily, reference = cache
    manifest = {'minute': minute.with_suffix('.manifest.json'),
                'daily': daily.with_suffix('.manifest.json'),
                'reference': reference.parents[1]/'manifest.json'}[which]
    original = close_audit.compare_closes

    def change_manifest(*args):
        result = original(*args)
        manifest.write_bytes(manifest.read_bytes() + b' ')
        return result

    monkeypatch.setattr(close_audit, 'compare_closes', change_manifest)
    assert_review(close_audit, capsys)


def test_cli_refuses_transient_price_swap_before_comparison(cache, capsys, monkeypatch):
    # A changed file can be restored by the time a final pathname check runs.
    original_audit = close_audit.audit_cache
    original_compare = close_audit.compare_closes
    path = cache[0]
    before = path.read_bytes()
    compared = []

    def swap(root):
        result = original_audit(root)
        frame = pd.read_csv(path)
        frame['close'] *= 2
        frame.to_csv(path, index=False)
        return result

    def restore(*args):
        compared.append(True)
        path.write_bytes(before)
        return original_compare(*args)

    monkeypatch.setattr(close_audit, 'audit_cache', swap)
    monkeypatch.setattr(close_audit, 'compare_closes', restore)
    assert_review(close_audit, capsys)
    assert not compared


def test_cli_retains_all_six_price_and_manifest_digests(cache, tmp_path, capsys):
    assert close_audit.main() == 0
    out = json.loads(capsys.readouterr().out)
    for group in ('source_sha256', 'manifest_sha256'):
        assert len(out[group]) == 3
        assert all(sha256(tmp_path/name) == expected for name, expected in out[group].items())
    assert out['sessions'] == 2


@pytest.mark.parametrize('module', [input_audit, close_audit])
@pytest.mark.parametrize('case', ['wrong_column', 'unnamed', 'slash', 'fraction', 'invalid_day'])
def test_cli_rejects_ambiguous_reference_sessions(cache, module, case, capsys):
    """Verified bytes alone cannot establish which day the vendor row represents."""
    path = cache[2]
    frame = pd.read_csv(path)
    if case == 'wrong_column':
        # The old positional loader used these plausible settlement dates
        # instead of the conflicting actual Date labels in the next column.
        frame.insert(0, 'Settlement', frame.Date.copy())
        frame['Date'] = ['2022-11-22', '2022-11-23']
    elif case == 'unnamed':
        frame = frame.rename(columns={'Date': ''})
    elif case == 'slash':
        frame['Date'] = ['11/23/2022', '11/25/2022']
    elif case == 'fraction':
        frame['Date'] += ' 00:00:00.0000000001'
    else:
        frame.loc[0, 'Date'] = '2022-11-31'
    frame.to_csv(path, index=False)
    manifest = path.parents[1]/'manifest.json'
    payload = json.loads(manifest.read_bytes())
    payload['files']['SPY']['sha256'] = sha256(path)
    manifest.write_text(json.dumps(payload))
    before = (sha256(path), sha256(manifest))
    assert_review(module, capsys)
    assert before == (sha256(path), sha256(manifest))
