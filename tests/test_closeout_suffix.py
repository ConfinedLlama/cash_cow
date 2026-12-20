"""Synthetic post-close lifecycle events must never clear an integrity warning."""
import json

import pytest

from test_closeout_audit import cli, make_fixture


@pytest.mark.parametrize('case', [
    'one', 'two', 'changed_prefix', 'changed_ledger', 'too_early', 'nested_field',
    'other_event', 'future', 'mismatch', 'unordered', 'no_newline', 'race',
])
def test_only_an_exact_stop_suffix_can_explain_a_changed_manifest(tmp_path, case):
    pin = make_fixture(tmp_path)
    folder = tmp_path / 'data/telemetry/paper_ai_v1'
    journal = folder / 'events.jsonl'
    state = folder / 'state.json'
    item = {'kind': 'stopped', 'at': '2026-12-04T00:00:00Z', 'next_open': '2026-12-04T14:30:00Z'}
    if case == 'changed_prefix':
        journal.write_bytes(b' ' + journal.read_bytes())
    if case == 'changed_ledger':
        (folder / 'ai_subscription_usage.json').write_text('{}\n')
    if case == 'too_early':
        item['at'] = '2026-12-03T08:00:00Z'
    if case == 'other_event':
        item['kind'] = 'market_closed'
    if case == 'nested_field':
        item['details'] = {'private': 'PRIVATE_MARKER'}
    if case == 'future':
        item['at'] = '2026-12-15T12:00:00Z'
    with journal.open('a') as stream:
        if case in ('two', 'unordered'):
            first = '2026-12-03T23:00:00Z' if case == 'two' else '2026-12-04T00:00:01Z'
            stream.write(json.dumps({'kind': 'stopped', 'at': first}) + '\n')
        stream.write(json.dumps(item) + ('' if case == 'no_newline' else '\n'))
    if case != 'mismatch':
        data = json.loads(state.read_bytes())
        data['last_event'] = item
        state.write_text(json.dumps(data))
    before = {p: p.read_bytes() for p in folder.rglob('*') if p.is_file()}
    result = cli(tmp_path, pin, race='reference' if case == 'race' else 'none')
    assert result.returncode == 2 and not result.stderr
    assert 'PRIVATE_MARKER' not in result.stdout and str(tmp_path) not in result.stdout
    assert before == {p: p.read_bytes() for p in before}
    report = json.loads(result.stdout)
    assert report['status'] == 'review_required'
    if case in ('one', 'two'):
        assert report['issues'] == ['decision_manifest_provenance_changed', 'state_provenance_changed']
        assert report['journal_diagnostic'] == {
            'decision_manifest_matches_through_closeout': True,
            'later_stop_events': 1 if case == 'one' else 2,
            'original_state_verified': False,
        }
    else:
        assert 'journal_diagnostic' not in report
