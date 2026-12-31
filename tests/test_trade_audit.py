import json

import pytest

from cash_cow.data import sha256
from cash_cow.intraday.trade_audit import audit_snapshot, summarize_response

START, END = '2023-06-05T13:51:00Z', '2023-06-05T13:52:00Z'


def response():
    return {'trades': {'SPY': [{'t': '2023-06-05T13:51:00.000000001Z', 'p': 100., 's': 10}]},
            'next_page_token': None}


def test_empty_success_is_not_proof_of_no_trading_and_partial_is_not_complete():
    assert summarize_response({'trades': None, 'next_page_token': None}, START, END)['status'] == 'no_records_returned'
    body = response()
    body['next_page_token'] = 'another-page'
    assert summarize_response(body, START, END) == {
        'returned_records': 1, 'pagination_complete': False, 'status': 'partial_response',
        'metadata_groups': [{'tape': None, 'conditions': None, 'returned_records': 1}],
        'records_missing_conditions': 1, 'records_missing_tape': 1}
    del body['next_page_token']
    with pytest.raises(KeyError):
        summarize_response(body, START, END)


@pytest.mark.parametrize('at', [END, '2023-06-05T13:50:59.999999999Z', '2023-06-05T13:51:00', 'NaT'])
def test_timestamp_bounds_preserve_nanosecond_and_exclusive_end(at):
    body = response()
    body['trades']['SPY'][0]['t'] = at
    with pytest.raises(ValueError):
        summarize_response(body, START, END)


def test_rejects_holdout_oversized_interval_invalid_numbers_and_wrong_symbol():
    for start, end in [('2025-01-01T00:00Z', '2025-01-01T00:01Z'), (START, '2023-06-05T16:00Z')]:
        with pytest.raises(ValueError):
            summarize_response(response(), start, end)
    for value in (True, float('nan'), 0, -1):
        body = response()
        body['trades']['SPY'][0]['p'] = value
        with pytest.raises(ValueError):
            summarize_response(body, START, END)
    with pytest.raises(ValueError):
        summarize_response({'trades': {'OTHER': []}, 'next_page_token': None}, START, END)


def test_snapshot_rejects_corruption_missing_provenance_and_duplicate_files(tmp_path):
    path = tmp_path/'response.json'
    path.write_text(json.dumps(response()))
    probe = {'start': START, 'end_exclusive': END, 'response_file': path.name,
             'response_sha256': sha256(path), 'http_status': 200, 'observed_at': '2026-11-24T10:00:00Z'}
    manifest = {'endpoint': 'https://data.alpaca.markets/v2/stocks/trades',
                'symbol': 'SPY', 'feed': 'sip', 'probes': [probe]}
    meta = tmp_path/'manifest.json'
    meta.write_text(json.dumps(manifest))
    before = path.read_bytes()
    assert audit_snapshot(meta)['probes'][0]['returned_records'] == 1
    assert path.read_bytes() == before
    manifest['probes'].append(probe)
    meta.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='duplicate'):
        audit_snapshot(meta)
    manifest['probes'].pop()
    manifest['feed'] = 'iex'
    meta.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='source'):
        audit_snapshot(meta)
    manifest['feed'] = 'sip'
    meta.write_text(json.dumps(manifest))
    path.write_text('{}')
    with pytest.raises(ValueError, match='hash'):
        audit_snapshot(meta)


@pytest.mark.parametrize('failure', ['future', 'private_timestamp', 'malformed_body', 'missing_file', 'private_condition'])
def test_cli_rejects_invalid_evidence_without_echoing_private_payload(tmp_path, failure):
    import subprocess
    import sys

    marker = 'PRIVATE_SYNTHETIC_TIMESTAMP_MARKER'
    path = tmp_path/'response.json'
    body = response() if failure != 'malformed_body' else {'trades': {'SPY': [None]}, 'next_page_token': None}
    if failure == 'private_condition':
        body['trades']['SPY'][0]['c'] = [marker]
    path.write_text(json.dumps(body))
    probe = {'start': START, 'end_exclusive': END, 'response_file': path.name,
             'response_sha256': sha256(path), 'http_status': 200,
             'observed_at': '2099-01-01T00:00:00Z' if failure == 'future' else
                            marker if failure == 'private_timestamp' else '2023-06-06T00:00:00Z'}
    meta = tmp_path/'manifest.json'
    meta.write_text(json.dumps({'endpoint': 'https://data.alpaca.markets/v2/stocks/trades',
                               'symbol': 'SPY', 'feed': 'sip', 'probes': [probe]}))
    if failure == 'missing_file':
        path.unlink()
    before = meta.read_bytes()
    result = subprocess.run([sys.executable, '-m', 'cash_cow.intraday.trade_audit', str(meta)],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 2
    assert json.loads(result.stdout) == {'status': 'review_required',
                                         'issues': ['invalid_or_unreadable_probe_evidence']}
    assert result.stderr == ''
    assert marker not in result.stdout and str(tmp_path) not in result.stdout
    assert meta.read_bytes() == before


def test_condition_groups_preserve_joint_tape_context_and_unknowns():
    import copy

    body = response()
    template = body['trades']['SPY'][0]
    body['trades']['SPY'] = [
        dict(template, c=[' ', 'F', 'I'], z='A'),
        dict(template, c=['I', 'F', ' '], z='A'),
        dict(template, c=[' ', 'F'], z='A'),
        dict(template, c=[' ', 'F'], z='B'),
        dict(template, c=[' '], z='A'),
        dict(template),
    ]
    before = copy.deepcopy(body)
    result = summarize_response(body, START, END)
    assert result['returned_records'] == 6
    assert result['metadata_groups'] == [
        {'tape': None, 'conditions': None, 'returned_records': 1},
        {'tape': 'A', 'conditions': [' '], 'returned_records': 1},
        {'tape': 'A', 'conditions': [' ', 'F'], 'returned_records': 1},
        {'tape': 'A', 'conditions': [' ', 'F', 'I'], 'returned_records': 2},
        {'tape': 'B', 'conditions': [' ', 'F'], 'returned_records': 1},
    ]
    assert result['records_missing_conditions'] == result['records_missing_tape'] == 1
    assert body == before


@pytest.mark.parametrize('field,value', [
    ('c', []), ('c', 'I'), ('c', [None]), ('c', ['PRIVATE_PAYLOAD']),
    ('c', ['\n']), ('c', ['é']), ('z', 'PRIVATE_TAPE'), ('z', []),
])
def test_rejects_malformed_condition_or_tape_metadata(field, value):
    body = response()
    body['trades']['SPY'][0][field] = value
    with pytest.raises(ValueError, match='metadata'):
        summarize_response(body, START, END)


def test_empty_response_has_no_invented_metadata():
    result = summarize_response({'trades': {}, 'next_page_token': None}, START, END)
    assert result['metadata_groups'] == []
    assert result['records_missing_conditions'] == result['records_missing_tape'] == 0


@pytest.mark.parametrize('changed', ['response.json', 'manifest.json', ''])
def test_cli_refuses_evidence_changed_after_analysis(tmp_path, changed):
    import subprocess
    import sys

    path = tmp_path/'response.json'
    path.write_text(json.dumps(response()))
    meta = tmp_path/'manifest.json'
    meta.write_text(json.dumps({'endpoint': 'https://data.alpaca.markets/v2/stocks/trades',
        'symbol': 'SPY', 'feed': 'sip', 'probes': [{
            'start': START, 'end_exclusive': END, 'response_file': path.name,
            'response_sha256': sha256(path), 'http_status': 200,
            'observed_at': '2023-06-06T00:00:00Z'}]}))
    script = r'''
import socket, sys
from pathlib import Path
from cash_cow.intraday import trade_audit as audit
manifest, changed = Path(sys.argv[1]), sys.argv[2]
def no_network(*args, **kwargs):
    raise AssertionError('Offline diagnostic attempted network access')
socket.socket = no_network
original = audit.summarize_response
def summarize(*args, **kwargs):
    result = original(*args, **kwargs)
    if changed:
        path = manifest.parent/changed
        path.write_bytes(path.read_bytes()+b'\n')
    return result
audit.summarize_response = summarize
sys.argv = ['trade_audit', str(manifest)]
raise SystemExit(audit.main())
'''
    result = subprocess.run([sys.executable, '-c', script, str(meta), changed],
                            capture_output=True, text=True, timeout=10)
    if changed:
        assert result.returncode == 2
        assert json.loads(result.stdout) == {'status': 'review_required',
            'issues': ['invalid_or_unreadable_probe_evidence']}
    else:
        assert result.returncode == 0
        report = json.loads(result.stdout)
        assert report['manifest_sha256'] == sha256(meta)
        assert report['probes'][0]['response_sha256'] == sha256(path)
        assert report['probes'][0]['returned_records'] == 1
    assert result.stderr == ''


# Some JSON decoders stop at a nesting limit, others reach the duplicate key.
# Both routes must produce the same sanitized CLI failure.
NESTED = '[' * 10000 + '{"id":1,"id":2}' + ']' * 10000


@pytest.mark.parametrize('target,old,new', [
    ('manifest', '"feed":', '"feed":"iex","feed":'),
    ('manifest', '"http_status":', '"http_status":429,"http_status":'),
    ('manifest', '"start":', '"nested":' + NESTED + ',"start":'),
    ('manifest', START, START.replace('Z', '.0000000001Z')),
    ('manifest', END, END.replace('Z', '.0000000001Z')),
    ('manifest', '00:00:00Z', '00:00:00.0000000001Z'),
    ('response', '"next_page_token":', '"next_page_token":"PRIVATE_MARKER","next_page_token":'),
    ('response', '"next_page_token":', '"trades":null,"next_page_token":'),
    ('response', ']},', r'], "\u0053PY":[]},'),
    ('response', '"t":', '"t":"PRIVATE_MARKER","t":'),
    ('response', '"trades":', '"nested":' + NESTED + ',"trades":'),
    ('response', '.000000001Z', '.0000000011Z'),
    ('manifest', '"start":', '"latency": -Infinity, "start":'),
    ('response', '"t":', '"i": Infinity, "t":'),
    ('response', '"t":', '"metadata": [1e999], "t":'),
], ids=['feed', 'http_status', 'nested_manifest', 'start', 'end', 'observed', 'pagination',
        'trades', 'escaped_symbol', 'timestamp', 'nested_response', 'trade_precision',
        'nonfinite_manifest', 'nonfinite_trade', 'nested_overflow'])
def test_cli_rejects_ambiguous_evidence_even_when_hashes_match(tmp_path, target, old, new):
    """Reject ambiguous or invalid JSON even in fields outside the summary."""
    import subprocess
    import sys

    def encode(part, value):
        raw = json.dumps(value)
        if part == target:
            assert raw.count(old) == 1
            return raw.replace(old, new)
        return raw

    path = tmp_path/'response.json'
    meta = tmp_path/'manifest.json'
    payload = encode('response', response())
    path.write_text(payload)
    probe = {'start': START, 'end_exclusive': END, 'response_file': path.name,
             'response_sha256': sha256(path), 'http_status': 200, 'observed_at': '2023-06-06T00:00:00Z'}
    manifest = encode('manifest', {'endpoint': 'https://data.alpaca.markets/v2/stocks/trades',
                                   'symbol': 'SPY', 'feed': 'sip', 'probes': [probe]})
    meta.write_text(manifest)
    result = subprocess.run([sys.executable, '-B', '-m', 'cash_cow.intraday.trade_audit', str(meta)],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 2
    assert json.loads(result.stdout) == {'status': 'review_required',
                                         'issues': ['invalid_or_unreadable_probe_evidence']}
    assert result.stderr == ''
    assert 'PRIVATE_MARKER' not in result.stdout
    assert path.read_text() == payload and meta.read_text() == manifest


@pytest.mark.parametrize('invalid', [
    {'start': '2025-01-02T10:00:00Z', 'end_exclusive': '2025-01-02T10:01:00Z'},
    {'start': '2023-06-05T12:51:00Z'},
    {'http_status': 429}, {'http_status': 200.0},
    {'observed_at': '2023-06-05T13:51:59Z'},
    {'observed_at': '2099-01-01T00:00:00Z'},
    {'response_sha256': 'bad-digest'}, {'response_file': 'first.json'},
    {'response_file': 'manifest.json'}, {'response_file': 'a\x00b'},
])
def test_check_all_probe_requests_before_reading_any_response(tmp_path, monkeypatch, invalid):
    from cash_cow.intraday import trade_audit

    meta = tmp_path/'manifest.json'
    valid = {'start': START, 'end_exclusive': END, 'response_file': 'first.json',
             'response_sha256': 'a'*64, 'http_status': 200, 'observed_at': '2026-01-01T00:00:00Z'}
    bad = {**valid, 'response_file': 'second.json', **invalid}
    meta.write_text(json.dumps({'endpoint': 'https://data.alpaca.markets/v2/stocks/trades',
                               'symbol': 'SPY', 'feed': 'sip', 'probes': [valid, bad]}))
    original = trade_audit.read_evidence

    def manifest_only(path, seen):
        assert path == meta, 'Opened a response before validating the whole manifest'
        return original(path, seen)

    monkeypatch.setattr(trade_audit, 'read_evidence', manifest_only)
    with pytest.raises(ValueError):
        audit_snapshot(meta, now='2026-01-02T00:00:00Z')


def test_valid_probe_with_offset_and_nanoseconds_keeps_all_trades_in_half_open_interval():
    body = response()
    last = dict(body['trades']['SPY'][0], t='2023-06-05T13:51:59.999999999Z')
    body['trades']['SPY'].append(last)
    start = '2023-06-05T09:51:00.000000001-04:00'
    assert summarize_response(body, start, END)['returned_records'] == 2
    with pytest.raises(ValueError):
        summarize_response(body, start, last['t'])


@pytest.mark.parametrize('source', ['manifest', 'response', 'alias', 'distinct'])
def test_cli_requires_distinct_regular_probe_files(tmp_path, source):
    import subprocess
    import sys

    path = tmp_path/'response.json'
    path.write_text(json.dumps(response()))
    probe = {'start': START, 'end_exclusive': END, 'response_file': path.name,
             'response_sha256': sha256(path), 'http_status': 200,
             'observed_at': '2023-06-06T00:00:00Z'}
    probes = [probe]
    if source in {'alias', 'distinct'}:
        second = tmp_path/'retry.json'
        if source == 'alias':
            second.hardlink_to(path)
        else:
            second.write_bytes(path.read_bytes())
        probes.append(dict(probe, response_file=second.name, observed_at='2023-06-06T00:10:00Z'))
    manifest = tmp_path/'manifest.json'
    manifest.write_text(json.dumps({'endpoint': 'https://data.alpaca.markets/v2/stocks/trades',
                                    'symbol': 'SPY', 'feed': 'sip', 'probes': probes}))
    if source in {'manifest', 'response'}:
        target = manifest if source == 'manifest' else path
        stored = target.rename(tmp_path/'private-original.json')
        target.symlink_to(stored)
    result = subprocess.run([sys.executable, '-B', '-m', 'cash_cow.intraday.trade_audit', str(manifest)],
                            capture_output=True, text=True, timeout=15)
    assert not result.stderr and str(tmp_path) not in result.stdout
    if source == 'distinct':
        # Independent retrievals can be byte-identical, especially empty responses.
        assert result.returncode == 0 and len(json.loads(result.stdout)['probes']) == 2
    else:
        assert result.returncode == 2
        assert json.loads(result.stdout)['issues'] == ['invalid_or_unreadable_probe_evidence']
