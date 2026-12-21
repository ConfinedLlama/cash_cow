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
        assert report['venue_pairs']['controls']['counts']['not_two_records'] == 1
        assert report['venue_pairs']['flagged']['median_ns'] is None
        assert report['groups']['flagged']['p_reference_only'] == 1
        assert report['groups']['controls']['p_neither'] == 1
        assert report['unchanged_input_issues'] == ['daily_close_difference_exceeds_10bps']
        assert report['probe_manifest_sha256'] == sha256(manifest)
        assert report['sequences']['flagged']['first_reference_only_last_reference_only'] == 1
        assert report['sequences']['controls']['first_neither_last_neither'] == 1
    else:
        assert report == {'status': 'review_required', 'issues': ['invalid_closing_evidence']}


def test_nanosecond_groups_do_not_use_file_order_to_break_ties():
    one = {'t': '2022-11-23T21:00:00.000000001Z', 'c': ['6'], 'p': '100'}
    two = dict(one, t='2022-11-23T21:00:00.000000002Z', p='101')
    tied = dict(two, t='2022-11-23T16:00:00.000000002-05:00', p='100')
    rows = [one, dict(one), two, tied]
    result = module.sequence_counts(rows, 101, 100)
    assert result == module.sequence_counts(reversed(rows), 101, 100)
    assert result['first_reference_only_last_both'] == 1
    assert result['timestamps'] == result['tied_timestamps'] == 2
    assert result['first_tie'] == result['last_tie'] == result['recurrent_price'] == 1
    assert result['first_conflict'] == result['same_endpoint_price'] == 0
    assert result['conflicting_timestamps'] == result['last_conflict'] == 1
    assert module.sequence_counts([one, two], 100, 101)['first_daily_only_last_reference_only'] == 1


def test_no_eligible_record_is_distinct_from_a_price_that_matches_neither_close():
    rows = [{'c': ['M']}, {'c': ['9']}, {}]
    assert module.sequence_counts(rows, 101, 100) == {'sessions': 1, 'no_6': 1}
    rows += [{'t': '2022-11-23T21:00:00Z', 'c': ['6', 'X'], 'p': '105'}]
    result = module.sequence_counts(rows, 101, 100)
    assert result['first_neither_last_neither'] == result['same_endpoint_price'] == 1
    assert result['recurrent_price'] == result['multiple_timestamps'] == 0
    assert module.sequence_counts(rows, 105, 105)['first_both_last_both'] == 1


def test_pair_audit_retains_price_precision_size_direction_and_trade_id_scope():
    from decimal import Decimal

    first = dict(t='2020-03-09T20:00:00.000000001Z', x='P', p=Decimal('100.001'),
                 c=['6', 'X'], z='B', s=100, i=12)
    second = dict(first, t='2020-03-09T16:00:00.000000002-04:00', c=['X', '6'])
    unrelated = [dict(first, c=['M']), dict(first, x='A')]
    assert module.venue_pair([second, *unrelated, first]) == module.venue_pair([first, second])
    pairs = [module.venue_pair([first, row]) for row in [
        second, dict(second, p=Decimal('100.002')), dict(second, s=101), dict(second, i=13, s=99)]]
    result = module.pair_summary(pairs)
    counts = result['counts']
    assert counts['sessions'] == counts['ordered_pairs'] == counts['equal_conditions'] == counts['equal_tape'] == 4
    assert counts['equal_price'] == 3 and counts['equal_size'] == 2
    assert counts['same_id_unchanged'] == counts['different_id'] == 1 and counts['same_id_changed'] == 2
    assert counts['larger_second'] == counts['smaller_second'] == 1
    assert result['median_ns'] == result['min_ns'] == result['max_ns'] == 1


def test_unresolved_pairs_do_not_gain_an_order_from_file_position():
    one = dict(t='2020-03-09T20:00:00Z', x='P', c=['6'], p=10, s=50, i=1)
    two = dict(one, t='2020-03-09T20:00:00.000000002Z')
    cases = [[], [one], [one, one], [one, two, one]]
    summary = module.pair_summary([module.venue_pair(rows) for rows in cases])
    assert summary['counts'] == {'sessions': 4, 'not_two_records': 3, 'tied_records': 1}
    assert summary['min_ns'] is summary['median_ns'] is summary['max_ns'] is None
    for bad in (True, '1', None, -1, 1.0):
        assert module.venue_pair([one, dict(two, i=bad)])[0]['id_unavailable'] == 1
    three = dict(two, t='2020-03-09T20:00:00.000000003Z')
    assert module.pair_summary([module.venue_pair([one, row]) for row in (two, three)])['median_ns'] == 2.5
