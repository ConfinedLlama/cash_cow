"""Exercise the offline decision CLI with synthetic clocks and no network."""

import json

import pytest

from test_decision_audit import cli_fixture, run_cli, write


def check_cli(root, valid):
    before = {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}
    result = run_cli(root)
    assert result.returncode == (0 if valid else 2)
    assert not result.stderr and 'private-' not in result.stdout
    report = json.loads(result.stdout)
    assert report['status'] == ('integrity_checks_passed' if valid else 'review_required')
    assert before == {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}
    return report


@pytest.mark.parametrize('field', ['received_at', 'at', 'as_of', 'first_observed_at'])
def test_cli_does_not_round_local_times_back_onto_a_boundary(tmp_path, field):
    directory, slot = cli_fixture(tmp_path)
    path = directory/'ai_decisions'/f'{slot}.json'
    record = json.loads(path.read_bytes())
    if field in ('at', 'as_of'):
        events = directory/'events.jsonl'
        event = json.loads(events.read_text().splitlines()[0])
        event[field] = ('2026-11-05T16:00:00.000000001Z' if field == 'at'
                        else '2026-11-05T15:59:00.000000001Z')
        write(events, event)
    elif field == 'received_at':
        record[field] = '2026-11-05T16:00:00.000000001Z'
    else:
        record['context']['news'][0][field] = '2026-11-05T15:59:00.000000001Z'
    write(path, record)
    report = check_cli(tmp_path, False)
    assert report['decision_statuses'] == {'completed': 1}


@pytest.mark.parametrize('published,updated,valid', [
    ('15:58:59.999999998Z', '10:58:59.999999999-05:00', True),
    ('15:58:59.999999999Z', '10:58:59.999999998-05:00', False),
    ('15:58:59.999999999Z', '15:59:00.000000000Z', True),
    ('15:58:59.999999999Z', '15:59:00.000000001Z', False),
])
def test_cli_orders_news_at_provider_precision(tmp_path, published, updated, valid):
    directory, slot = cli_fixture(tmp_path)
    path = directory/'ai_decisions'/f'{slot}.json'
    record = json.loads(path.read_bytes())
    record['context']['news'][0].update(published_at='2026-11-05T'+published,
                                        updated_at='2026-11-05T'+updated)
    write(path, record)
    report = check_cli(tmp_path, valid)
    assert report['errors'] == ({} if valid else {'noncausal_packet_news': 1})


@pytest.mark.parametrize('time,age,valid', [
    ('15:57:59.999999999Z', 60.000000001, False),
    ('15:58:00.000000000Z', 60, True),
    ('15:58:00.000000001Z', 59.999999999, True),
    ('10:59:04.999999999-05:00', -4.999999999, True),
    ('15:59:05.000000000Z', -5, True),
    ('15:59:05.000000001Z', -5.000000001, False),
    ('15:59:04.9999999991Z', None, False),
])
def test_cli_compares_quote_age_before_rendering_seconds(tmp_path, time, age, valid):
    directory, slot = cli_fixture(tmp_path)
    path = directory/'ai_decisions'/f'{slot}.json'
    record = json.loads(path.read_bytes())
    record['context']['quote']['t'] = '2026-11-05T'+time
    write(path, record)
    report = check_cli(tmp_path, valid)
    assert report['packet_quote_age_seconds'] == {'min': age, 'max': age}
    if not valid:
        issue = 'invalid_decision_record' if age is None else 'invalid_packet_quote_age'
        assert report['errors'] == {issue: 1}


@pytest.mark.parametrize('status', ['pending', 'failed'])
@pytest.mark.parametrize('field,issue', [
    ('quote', 'invalid_packet_quote_age'),
    ('news', 'noncausal_packet_news'),
    ('invalid', 'invalid_decision_record'),
    ('valid', None),
])
def test_cli_checks_attempt_inputs_before_a_response_exists(tmp_path, status, field, issue):
    from test_decision_audit import provenance_fixture

    path, record = provenance_fixture(tmp_path, status)
    context = record['context']
    if field == 'quote':
        context['quote']['t'] = '2026-11-05T15:57:59.999999999Z'
    if field == 'news':
        context['news'][0]['updated_at'] = '2026-11-05T15:59:00.000000001Z'
    if field == 'invalid':
        context['news'][0]['first_observed_at'] = 'private-invalid'
    write(path, record)
    report = check_cli(tmp_path, issue is None)
    assert report['errors'] == ({issue: 1} if issue else {})
    assert report['decision_statuses'] == {status: 1}
    assert report['completed_packets_with_news'] == report['completed_proposals_citing_news'] == 0
    assert report['completed_actions'] == {}
    assert report['response_latency_seconds'] == {'min': None, 'max': None}


@pytest.mark.parametrize('status', ['completed', 'failed', 'pending'])
@pytest.mark.parametrize('case,issue', [
    ('exact', None), ('empty', None), ('eight', None),
    ('old', 'packet_news_outside_window'),
    ('too_many', 'invalid_packet_news_selection'),
    ('duplicate', 'invalid_packet_news_selection'),
    ('unordered', 'invalid_packet_news_selection'),
    ('not_list', 'invalid_packet_news_selection'),
])
def test_cli_checks_frozen_news_selection_even_before_completion(tmp_path, status, case, issue):
    from test_decision_audit import provenance_fixture

    path, record = provenance_fixture(tmp_path, status)
    context = record['context']
    rows = context['news']
    rows[0]['published_at'] = '2026-11-05T06:59:00-05:00'  # Exactly four hours before the packet.
    if case == 'old':
        rows[0]['published_at'] = '2026-11-05T11:58:59.999999999Z'
    elif case == 'empty':
        context['news'] = []
    elif case == 'not_list':
        context['news'] = {}
    elif case == 'duplicate':
        rows.append(rows[0].copy())
    elif case == 'unordered':
        rows.insert(0, dict(rows[0], id='private-older', updated_at='2026-11-05T15:58:59Z',
                            first_observed_at='2026-11-05T15:58:59Z'))
    elif case in ('too_many', 'eight'):
        rows.extend(dict(rows[0], id=f'private-{i}') for i in range(8 if case == 'too_many' else 7))
    write(path, record)
    result = check_cli(tmp_path, issue is None)
    assert result['errors'] == ({issue: 1} if issue else {})
    assert result['decision_statuses'] == {status: 1}
    assert result['unique_records'] == 1
