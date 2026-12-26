import copy
import json
from pathlib import Path
import subprocess
import sys

import pytest

from cash_cow.intraday.incident_audit import compare_incidents


NOW = '2026-12-13T09:00:00Z'


def incident(identity='restart', start='2021-05-05T15:26:56Z', end='2021-05-05T15:32:21Z',
             kind='reported_unavailability'):
    return {'id': identity, 'kind': kind, 'start': start, 'end_exclusive': end,
            'affected_data': ['trades', 'quotes'], 'symbol_scope': 'all_cta_symbols',
            'bounds_precision': 'reported_approximate',
            'source': {'url': 'https://example.test/notice', 'published_at': '2021-05-06T18:44:17Z',
                       'first_observed_at': '2026-12-13T08:00:00Z', 'response_sha256': 'a'*64}}


def reference(*items):
    return {'schema_version': 1, 'incidents': list(items or [incident()])}


def gap(start='2021-05-05T11:27:00-04:00', end='2021-05-05T11:32:00-04:00', minutes=5):
    return {'start': start, 'end_exclusive': end, 'minutes': minutes}


def test_reported_approximate_bounds_and_missing_minutes_remain_distinct():
    gaps, records = [gap()], reference()
    before = copy.deepcopy((gaps, records))
    result = compare_incidents(gaps, records, NOW)
    assert result['missing_minutes'] == 5
    assert result['unique_minute_categories']['reported_unavailability_full_minute'] == 5
    assert result['incidents'][0]['bounds_precision'] == 'reported_approximate'
    assert (gaps, records) == before


def test_partial_boundaries_and_boundary_touches_do_not_become_full_minutes():
    result = compare_incidents([gap('2021-05-05T15:26:00Z', '2021-05-05T15:34:00Z', 8)], reference(), NOW)
    assert result['unique_minute_categories'] == {
        'reported_unavailability_full_minute': 5, 'reported_unavailability_partial_minute': 2,
        'intermittent_incident_context': 0, 'unknown_end_same_session_context': 0,
        'no_recorded_incident_context': 1}
    touching = reference(incident(start='2021-05-05T15:25:00Z', end='2021-05-05T15:27:00Z'))
    assert compare_incidents([gap()], touching, NOW)['unique_minute_categories']['no_recorded_incident_context'] == 5


def test_unknown_end_is_same_local_session_context_never_containment():
    records = reference(incident(start='2021-05-05T15:12:00Z', end=None, kind='intermittent_disruption'))
    gaps = [gap(), gap('2021-05-06T15:27:00Z', '2021-05-06T15:32:00Z', 5)]
    result = compare_incidents(gaps, records, NOW)
    assert result['unique_minute_categories']['unknown_end_same_session_context'] == 5
    assert result['unique_minute_categories']['no_recorded_incident_context'] == 5
    assert result['incidents'][0]['fully_overlapping_missing_minutes'] == 0
    assert result['incidents'][0]['end_exclusive'] is None


def test_intermittent_span_is_not_reported_as_continuous_unavailability():
    result = compare_incidents([gap()], reference(incident(kind='intermittent_disruption')), NOW)
    assert result['unique_minute_categories']['intermittent_incident_context'] == 5
    assert result['unique_minute_categories']['reported_unavailability_full_minute'] == 0


def test_unknown_end_uses_new_york_date_across_utc_midnight():
    records = reference(incident(start='2021-05-05T23:59:00Z', end=None))
    gaps = [gap('2021-05-06T00:00:00Z', '2021-05-06T00:01:00Z', 1),
            gap('2021-05-06T04:00:00Z', '2021-05-06T04:01:00Z', 1)]
    result = compare_incidents(gaps, records, NOW)
    assert result['unique_minute_categories']['unknown_end_same_session_context'] == 1
    assert result['unique_minute_categories']['no_recorded_incident_context'] == 1


def test_overlapping_references_do_not_double_count_and_specific_bounds_win():
    records = reference(incident(), incident('context', end=None, kind='intermittent_disruption'),
                        incident('duplicate_span'))
    result = compare_incidents([gap()], records, NOW)
    assert sum(result['unique_minute_categories'].values()) == 5
    assert result['unique_minute_categories']['reported_unavailability_full_minute'] == 5


@pytest.mark.parametrize('change', ['future_observed', 'before_publication', 'naive', 'reserved',
                                   'bad_hash', 'bad_kind', 'duplicate', 'bad_precision',
                                   'quote_only', 'unknown_symbol_scope'])
def test_invalid_or_out_of_protocol_reference_is_rejected(change):
    record = incident()
    if change == 'future_observed':
        record['source']['first_observed_at'] = '2026-12-14T00:00:00Z'
    elif change == 'before_publication':
        record['source']['first_observed_at'] = '2021-05-05T00:00:00Z'
    elif change == 'naive':
        record['start'] = '2021-05-05T15:26:56'
    elif change == 'reserved':
        record['end_exclusive'] = '2025-01-01T00:01:00Z'
    elif change == 'bad_hash':
        record['source']['response_sha256'] = 'bad'
    elif change == 'bad_kind':
        record['kind'] = 'trading_halt'
    elif change == 'bad_precision':
        record['bounds_precision'] = 'exact_enough'
    elif change == 'quote_only':
        record['affected_data'] = ['quotes']
    elif change == 'unknown_symbol_scope':
        record['symbol_scope'] = 'network_context_only'
    records = reference(record, copy.deepcopy(record)) if change == 'duplicate' else reference(record)
    with pytest.raises(ValueError):
        compare_incidents([gap()], records, NOW)


def test_reserved_gap_is_rejected_and_empty_gaps_stay_empty():
    with pytest.raises(ValueError, match='historical'):
        compare_incidents([gap('2025-01-02T15:27:00Z', '2025-01-02T15:32:00Z', 5)], reference(), NOW)
    assert compare_incidents([], reference(), NOW)['missing_minutes'] == 0


CLI = r'''
import json, socket, sys
from pathlib import Path
from cash_cow.intraday import incident_audit as module
def no_network(*args, **kwargs):
    raise AssertionError('Offline incident audit attempted networking')
socket.socket = no_network
original_audit = module.audit
module.audit = lambda path: original_audit(path, now='2026-12-13T09:00:00Z')
# The CLI consumer receives a synthetic already-verified input audit.
# The retained real-cache integration is run separately without this substitution.
module.audit_cache = lambda root: {
    'status': 'review_required', 'issues': ['missing_regular_minutes'],
    'source_sha256': {}, 'manifest_sha256': {},
    'missing_intervals': [{'start':'2021-05-05T15:27:00Z', 'end_exclusive':'2021-05-05T15:32:00Z', 'minutes':5}]}
sys.argv = ['incident_audit', sys.argv[1]]
raise SystemExit(module.main())
'''


@pytest.mark.parametrize('malformed', [False, True])
def test_cli_keeps_input_failure_and_sanitizes_invalid_reference(tmp_path, malformed):
    records = reference()
    if malformed:
        records['incidents'][0]['start'] = 'PRIVATE_NOT_A_TIMESTAMP'
    path = tmp_path/'reference.json'
    path.write_text(json.dumps(records))
    before = path.read_bytes()
    result = subprocess.run([sys.executable, '-c', CLI, str(path)], capture_output=True, text=True,
                            cwd=Path(__file__).resolve().parents[1], timeout=15)
    assert result.returncode == 2
    assert not result.stderr
    assert 'PRIVATE_NOT_A_TIMESTAMP' not in result.stdout
    parsed = json.loads(result.stdout)
    if malformed:
        assert parsed['issues'] == ['invalid_or_unreadable_incident_evidence']
        assert 'missing_minutes' not in parsed
    else:
        assert parsed['unchanged_input_issues'] == ['missing_regular_minutes']
        assert parsed['missing_minutes'] == 5
    assert path.read_bytes() == before


@pytest.mark.parametrize('defect', ['duplicate', 'offset', 'precision', 'future', 'deep', 'overflow'])
def test_cli_rejects_ambiguous_or_inexact_dissemination_evidence(tmp_path, defect):
    raw = json.dumps(reference())
    if defect == 'duplicate':
        raw = raw.replace('"start":', '"start": "PRIVATE", "start":')
    elif defect == 'offset':
        raw = raw.replace('15:26:56Z', '16:26:56+00:60')
    elif defect == 'precision':
        raw = raw.replace('15:26:56Z', '15:27:00.0000000001Z')
    elif defect == 'future':
        raw = raw.replace('08:00:00Z', '09:00:00.0000000001Z')
    elif defect == 'deep':
        raw = '[' * 2000 + ']' * 2000
    else:
        raw = raw.replace('{', '{"extra": 1e500,', 1)
    path = tmp_path / 'reference.json'
    path.write_text(raw)
    result = subprocess.run([sys.executable, '-c', CLI, str(path)],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 2 and not result.stderr
    assert json.loads(result.stdout) == {
        'status': 'review_required', 'issues': ['invalid_or_unreadable_incident_evidence']}
    assert path.read_text() == raw


def test_one_nanosecond_inside_first_minute_remains_partial():
    rows = reference(incident(start='2021-05-05T15:27:00.000000001Z'))
    result = compare_incidents([gap()], rows, NOW)['unique_minute_categories']
    assert result['reported_unavailability_full_minute'] == 4
    assert result['reported_unavailability_partial_minute'] == 1


@pytest.mark.parametrize('kind,observed,end,category', [
    ('reported_unavailability', '2021-05-05T15:27:01Z', '2021-05-05T15:32:21Z', None),
    ('intermittent_disruption', '2021-05-05T11:32:20.999999999-04:00', '2021-05-05T15:32:21Z', None),
    ('reported_unavailability', '2021-05-05T11:32:21-04:00', '2021-05-05T15:32:21Z',
     'reported_unavailability_full_minute'),
    ('intermittent_disruption', '2021-05-05T15:27:01Z', None, 'unknown_end_same_session_context'),
])
def test_cli_requires_restoration_by_source_observation(tmp_path, kind, observed, end, category):
    # A bulletin can precede restoration. Its captured version cannot confirm
    # a restoration that was still in the future when the version was seen.
    record = incident(kind=kind, end=end)
    record['source'].update(published_at='2021-05-05T15:27:00Z', first_observed_at=observed)
    path = tmp_path / 'reference.json'
    raw = json.dumps(reference(record))
    path.write_text(raw)
    result = subprocess.run([sys.executable, '-B', '-c', CLI, str(path)], capture_output=True,
                            text=True, cwd=Path(__file__).resolve().parents[1], timeout=15)
    assert result.returncode == 2 and not result.stderr
    assert path.read_text() == raw
    parsed = json.loads(result.stdout)
    if category is None:
        assert parsed == {'status': 'review_required', 'issues': ['invalid_or_unreadable_incident_evidence']}
    else:
        assert parsed['unchanged_input_issues'] == ['missing_regular_minutes']
        assert parsed['unique_minute_categories'][category] == 5
