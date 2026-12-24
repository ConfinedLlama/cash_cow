from copy import deepcopy

import pytest

from cash_cow.intraday.halt_audit import classify_gaps


def gap(start='2020-03-09T09:34:00-04:00', end='2020-03-09T09:51:00-04:00', minutes=17):
    return {'start': start, 'end_exclusive': end, 'minutes': minutes}


def test_partial_trigger_and_reopen_minutes_remain_distinct_and_inputs_unchanged():
    gaps = [gap()]
    halts = [{'start': '2020-03-09T13:34:13Z', 'end_exclusive': '2020-03-09T13:49:13Z'}]
    before = deepcopy((gaps, halts))
    result = classify_gaps(gaps, halts)
    assert result['counts'] == {'fully_contained': 14, 'partially_overlapping': 2, 'outside_known_halts': 1}
    assert result['missing_minutes'] == 17
    assert (gaps, halts) == before


def test_half_open_boundaries_and_adjacent_halts_do_not_double_count():
    gaps = [gap(end='2020-03-09T09:37:00-04:00', minutes=3)]
    halts = [{'start': '2020-03-09T09:35:00-04:00', 'end_exclusive': '2020-03-09T09:35:30-04:00'},
             {'start': '2020-03-09T09:35:30-04:00', 'end_exclusive': '2020-03-09T09:36:00-04:00'}]
    assert classify_gaps(gaps, halts)['counts'] == {
        'fully_contained': 1, 'partially_overlapping': 0, 'outside_known_halts': 2}


@pytest.mark.parametrize('bad', [
    gap(start='2020-03-09T09:34:00'), gap(start='NaT'),
    gap(start='2020-03-09T09:34:01-04:00'), gap(minutes=16), gap(minutes=True),
    gap(end='2020-03-09T09:34:00-04:00'),
])
def test_invalid_gap_evidence_is_rejected(bad):
    with pytest.raises(ValueError):
        classify_gaps([bad], [])


def test_unsorted_or_overlapping_evidence_is_rejected():
    with pytest.raises(ValueError, match='ordered and nonoverlapping'):
        classify_gaps([gap(), gap()], [])
    with pytest.raises(ValueError, match='ordered and nonoverlapping'):
        classify_gaps([gap()], [gap(), gap()])


def test_no_known_halt_is_not_proof_of_tradability():
    assert classify_gaps([gap()], [])['counts']['outside_known_halts'] == 17
    assert classify_gaps([], [])['missing_minutes'] == 0


def test_cli_keeps_original_failure_even_when_all_gaps_overlap(tmp_path, monkeypatch, capsys):
    import json
    from cash_cow.intraday import halt_audit
    from cash_cow.data import sha256
    source = tmp_path/'synthetic.csv'
    source.write_text('synthetic')
    diagnostic = {'status': 'review_required', 'issues': ['missing_regular_minutes'],
                  'missing_intervals': [gap()], 'source_sha256': {source.name: sha256(source)},
                  'manifest_sha256': {}}
    monkeypatch.setattr(halt_audit, 'audit_cache', lambda root: deepcopy(diagnostic))
    path = tmp_path/'configs/historical_mwcb_2020.json'
    path.parent.mkdir()
    path.write_text(json.dumps({'source': 'https://example.test/synthetic', 'published': '2021-03-31',
                                'halts': [gap()]}))
    result = halt_audit.audit_halts(tmp_path)
    assert result['counts']['fully_contained'] == 17
    assert result['status'] == 'review_required'
    assert result['input_source_sha256'] == diagnostic['source_sha256']
    assert result['halt_reference_sha256'] == sha256(path)
    monkeypatch.setattr(halt_audit, 'audit_halts', lambda: result)
    assert halt_audit.main() == 2
    assert json.loads(capsys.readouterr().out)['unchanged_input_issues'] == ['missing_regular_minutes']


@pytest.mark.parametrize('failure', [
    'private_timestamp', 'malformed_json', 'missing_reference', 'duplicate', 'precision', 'offset', 'deep', 'overflow',
])
def test_cli_sanitizes_invalid_halt_reference(tmp_path, failure):
    import json
    import subprocess
    import sys

    marker = 'PRIVATE_SYNTHETIC_HALT_TIMESTAMP'
    path = tmp_path/'configs/historical_mwcb_2020.json'
    path.parent.mkdir()
    reference = {'source': 'https://example.test/synthetic', 'published': '2021-03-31',
                 'halts': [gap(start=marker)]}
    if failure != 'missing_reference':
        raw = json.dumps(reference)
        if failure == 'duplicate':
            raw = raw.replace('"halts":', '"halts": [], "halts":').replace(marker, '2020-03-09T13:34:00Z')
        elif failure == 'precision':
            raw = raw.replace(marker, '2020-03-09T13:34:00.0000000001Z')
        elif failure == 'offset':
            raw = raw.replace(marker, '2020-03-09T14:34:00+00:60')
        elif failure == 'overflow':
            raw = raw.replace(marker, '2020-03-09T13:34:00Z').replace('{', '{"extra": 1e500,', 1)
        elif failure == 'deep':
            raw = '[' * 2000 + ']' * 2000
        path.write_text(marker if failure == 'malformed_json' else raw)
    script = r'''
import socket, sys
from pathlib import Path
from cash_cow.intraday import halt_audit as audit
root = Path(sys.argv[1])
def no_network(*args, **kwargs):
    raise AssertionError('Offline diagnostic attempted network access')
socket.socket = no_network
# The separately tested cache diagnostic is replaced by a synthetic gap;
# reference loading, validation, classification and CLI serialization are real.
audit.audit_cache = lambda root: {
    'status': 'review_required', 'issues': ['missing_regular_minutes'],
    'source_sha256': {}, 'manifest_sha256': {}, 'missing_intervals': [{
        'start': '2020-03-09T13:34:00Z', 'end_exclusive': '2020-03-09T13:35:00Z', 'minutes': 1}]}
original = audit.audit_halts
audit.audit_halts = lambda: original(root)
raise SystemExit(audit.main())
'''
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path)],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 2
    assert json.loads(result.stdout) == {'status': 'review_required',
        'issues': ['invalid_or_unreadable_halt_evidence']}
    assert result.stderr == ''
    assert marker not in result.stdout and str(tmp_path) not in result.stdout
    assert before == {p: p.read_bytes() for p in before}


def test_changed_halt_notice_cannot_supply_a_different_digest(tmp_path, monkeypatch, capsys):
    import json
    from cash_cow.intraday import halt_audit
    path = tmp_path/'configs/historical_mwcb_2020.json'
    path.parent.mkdir()
    path.write_text(json.dumps({'source': 'https://example.test', 'published': '2021-03-31', 'halts': [gap()]}))
    diagnostic = {'status': 'review_required', 'issues': ['missing_regular_minutes'],
                  'missing_intervals': [gap()], 'source_sha256': {}, 'manifest_sha256': {}}
    monkeypatch.setattr(halt_audit, 'audit_cache', lambda root: diagnostic)
    original_audit = halt_audit.audit_halts
    monkeypatch.setattr(halt_audit, 'audit_halts', lambda: original_audit(tmp_path))

    def race(gaps, halts):
        path.write_text('PRIVATE_CHANGED')
        return classify_gaps(gaps, halts)

    monkeypatch.setattr(halt_audit, 'classify_gaps', race)
    assert halt_audit.main() == 2
    assert json.loads(capsys.readouterr().out)['issues'] == ['invalid_or_unreadable_halt_evidence']


@pytest.mark.parametrize('change', ['stable', 'minute', 'manifest', 'missing_reference'])
@pytest.mark.parametrize('with_gap', [False, True])
def test_cli_rechecks_cache_after_halt_classification(tmp_path, monkeypatch, capsys, change, with_gap):
    import json
    import socket
    from cash_cow.data import sha256
    from cash_cow.intraday import halt_audit, input_audit
    from test_intraday_input_audit import write_cache

    monkeypatch.setattr(socket.socket, 'connect', lambda *_: pytest.fail('unexpected network access'))
    minute, daily = write_cache(tmp_path)
    notice = tmp_path/'configs/historical_mwcb_2020.json'
    notice.parent.mkdir()
    notice.write_text(json.dumps({
        'source': 'https://example.test', 'published': '2022-11-26',
        'halts': [{'start': '2022-11-22T09:34:00-05:00', 'end_exclusive': '2022-11-22T09:49:00-05:00'}],
    }))
    before = {p: sha256(p) for p in tmp_path.rglob('*') if p.is_file()}
    # Use the fixture's two sessions, optionally including a missing prior day.
    diagnose = input_audit.diagnose
    start = '2022-11-22' if with_gap else '2022-11-23'
    monkeypatch.setattr(input_audit, 'diagnose', lambda m, d, r, *_: diagnose(m, d, r, start, '2022-11-26'))

    def classify(gaps, halts):
        result = classify_gaps(gaps, halts)
        if change == 'minute':
            minute.write_bytes(b'PRIVATE_CHANGED')
        elif change == 'manifest':
            daily.with_suffix('.manifest.json').write_bytes(b'PRIVATE_CHANGED')
        elif change == 'missing_reference':
            (tmp_path/'data/raw/SPY.csv').unlink()
        return result

    audit = halt_audit.audit_halts
    monkeypatch.setattr(halt_audit, 'audit_halts', lambda: audit(tmp_path))
    monkeypatch.setattr(halt_audit, 'classify_gaps', classify)
    code = halt_audit.main()
    output = capsys.readouterr()
    assert not output.err and 'PRIVATE' not in output.out and str(tmp_path) not in output.out
    report = json.loads(output.out)
    if change != 'stable':
        assert code == 2
        assert report == {'status': 'review_required', 'issues': ['invalid_or_unreadable_halt_evidence']}
    else:
        assert code == (2 if with_gap else 0)
        assert report['counts']['fully_contained'] == (15 if with_gap else 0)
        assert report['missing_minutes'] == (390 if with_gap else 0)
        for key in ('input_source_sha256', 'input_manifest_sha256'):
            assert len(report[key]) == 3
            assert all(before[tmp_path/name] == value for name, value in report[key].items())
        assert before == {p: sha256(p) for p in tmp_path.rglob('*') if p.is_file()}
