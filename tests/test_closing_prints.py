"""Synthetic paired controls, trade corrections and early close evidence."""
import json
import socket
import sys

import pandas as pd
import pytest

from cash_cow.data import sha256
from cash_cow.intraday import closing_prints as module, input_audit
from test_close_evidence import update_frame
from test_intraday_input_audit import write_cache


def test_pairs_are_chronological_distinct_and_same_year():
    days = ['2018-12-27', '2018-12-28', '2018-12-31', '2019-01-02', '2019-01-03']
    assert module.controls(days, [days[3], days[0]]) == {days[0]: days[1], days[3]: days[4]}
    with pytest.raises(ValueError):
        module.controls(days, days[:2])
    with pytest.raises(ValueError):
        module.controls(days, ['2018-12-24'])


def test_rounding_venue_and_multilabel_records_are_kept_separate():
    rows = [{'p': '100.005', 'c': ['6', 'X'], 'x': 'P'},
            {'p': '100.006', 'c': ['6'], 'x': 'P'},
            {'p': '101', 'c': ['6'], 'x': 'A'},
            {'p': '102', 'c': ['6']},
            {'p': '103', 'c': ['M']}, {'p': '104', 'c': ['9']}, {'p': '105'}]
    result = module.classify(rows, module.cents('101'), module.cents('100.01'))
    assert result['condition_6_records'] == 4 and result['p_condition_6_records'] == 2
    assert result['both'] == result['multiple'] == result['p_reference_only'] == 1
    assert result['p_multiple'] == 0
    assert result['missing_conditions'] == result['unknown_venue'] == 1
    assert result['official_labels'] == result['correction_labels'] == 1
    assert module.classify([], 1, 1)['no_6'] == 1
    assert module.classify(rows, 102, 103)['daily_only'] == 1
    assert module.classify(rows, 103, 104)['neither'] == 1
    assert module.classify(rows, 101, 101)['coincident'] == 1


@pytest.mark.parametrize('case', ['ok', 'partial', 'late', 'repeated', 'missing', 'changed',
                                  'update', 'bad_hash', 'wrong_duration', 'unpaired'])
def test_offline_cli_preserves_early_close_and_refuses_incomplete_comparisons(
        tmp_path, monkeypatch, capsys, case):
    monkeypatch.setattr(socket, 'socket', lambda *a, **kw: pytest.fail('Network access'))
    write_cache(tmp_path)
    update_frame(tmp_path/'data/raw/SPY.csv', 'Close', [102., 101.])
    original = input_audit.diagnose
    monkeypatch.setattr(input_audit, 'diagnose', lambda m, d, r, *_:
                        original(m, d, r, '2022-11-23', '2022-11-26'))
    baseline = input_audit.audit_cache(tmp_path)
    if case == 'unpaired':
        baseline['compared_daily_sessions'] -= 1
    probes = []
    for idx, start in enumerate(['2022-11-23T21:00:00Z', '2022-11-25T18:00:00Z']):
        if idx and case == 'late':
            start = '2022-11-25T21:00:00Z'
        if idx and case == 'repeated':
            start = probes[0]['start']
        end = pd.Timestamp(start) + pd.Timedelta(seconds=2 if case == 'wrong_duration' else 1)
        row = {'t': start, 'p': 102.0, 's': 3, 'x': 'P', 'c': ['6'], 'i': 'private'}
        if case == 'update':
            row['u'] = 'canceled'
        body = {'trades': {'SPY': [row]}, 'next_page_token': 'private' if case == 'partial' else None}
        path = tmp_path/f'private-{idx}.json'
        path.write_text(json.dumps(body))
        probes.append({'start': start, 'end_exclusive': end.isoformat(), 'response_file': path.name,
                       'response_sha256': sha256(path), 'http_status': 200, 'observed_at': '2023-01-01T00:00:00Z'})
    if case == 'missing':
        probes.pop()
    if case == 'bad_hash':
        path.write_text('{}')
    manifest = tmp_path/'manifest.json'
    manifest.write_text(json.dumps({'endpoint': 'https://data.alpaca.markets/v2/stocks/trades',
                                    'feed': 'sip', 'symbol': 'SPY', 'probes': probes}))
    if case == 'changed':
        read = module.read_evidence
        monkeypatch.setattr(module, 'read_evidence', lambda p: read(p) + (b' ' if p == path else b''))
    run = module.audit
    monkeypatch.setattr(module, 'audit_cache', lambda root: baseline)
    monkeypatch.setattr(module, 'audit', lambda path: run(path, tmp_path))
    monkeypatch.setattr(sys, 'argv', ['closing_prints', str(manifest)])
    assert module.main() == 2
    output = capsys.readouterr()
    assert not output.err and 'private' not in output.out and str(tmp_path) not in output.out
    report = json.loads(output.out)
    if case == 'ok':
        assert report['groups']['flagged']['p_reference_only'] == 1
        assert report['groups']['controls']['p_neither'] == 1
        assert report['unchanged_input_issues'] == ['daily_close_difference_exceeds_10bps']
        assert report['probe_manifest_sha256'] == sha256(manifest)
    else:
        assert report == {'status': 'review_required', 'issues': ['invalid_closing_evidence']}
