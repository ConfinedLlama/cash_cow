from datetime import datetime, timedelta, timezone
import json
import pytest

from cash_cow.paper.health import audit

NOW = datetime(2026, 11, 5, 8, tzinfo=timezone.utc)
OPEN = datetime(2026, 11, 4, 14, 30, tzinfo=timezone.utc)
CLOSE = OPEN + timedelta(hours=6, minutes=30)


def fixture(folder, news_age=0):
    state = {"last_event": {"at": NOW.isoformat(), "kind": "market_closed"}, "orders": {}, "sessions": {}}
    (folder / 'state.json').write_text(json.dumps(state))
    (folder / 'news').mkdir()
    success = NOW - timedelta(seconds=news_age)
    status = dict(last_success=success.isoformat(), window_start=(success-timedelta(minutes=15)).isoformat(),
                  coverage_gap=False, truncated=False, new_revisions=0, trading_effect='none', error=None)
    (folder / 'news/status.json').write_text(json.dumps(status))
    (folder / 'events.jsonl').write_text(json.dumps(state['last_event'])+'\n')
    return state


def test_fresh_process_does_not_hide_stale_news_or_mutate_files(tmp_path):
    fixture(tmp_path,3600)
    before={p:p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    result=audit(tmp_path,NOW)
    assert result['heartbeat_age_seconds']==0
    assert not result['news_fresh'] and result['news_coverage_gap_now']
    assert 'news_unavailable' in result['issues']
    assert before=={p:p.read_bytes() for p in before}


def test_session_endpoints_reveal_missed_open_and_no_invented_returns(tmp_path):
    s=fixture(tmp_path)
    opened, closed = OPEN, CLOSE
    s['sessions']['2026-11-04']={'open':opened.isoformat(),'close':closed.isoformat(),'closed':True,'partial_attendance':True,'blocked':'monitoring_gap'}
    (tmp_path/'state.json').write_text(json.dumps(s))
    (tmp_path/'events.jsonl').write_text(json.dumps({'at':(opened+timedelta(minutes=42)).isoformat(),'kind':'flat'})+'\n')
    r=audit(tmp_path,NOW)
    assert r['sessions']['2026-11-04']['event_gaps_over_120_seconds']==2
    assert r['sessions']['2026-11-04']['max_event_gap_seconds']==348*60
    assert 'return' not in r['sessions']['2026-11-04']
    coverage = r['sessions']['2026-11-04']['event_coverage']
    assert coverage['opening_gap_seconds'] == 42*60
    assert coverage['closing_gap_seconds'] == 348*60
    assert coverage['long_gap_interval_seconds'] == 390*60
    assert coverage['observed_interval_seconds'] == 390*60


@pytest.mark.parametrize('corrupt', [False, True])
def test_no_events_is_missing_coverage_but_corruption_is_unknown(tmp_path, corrupt):
    state = fixture(tmp_path)
    opened = OPEN
    closed = opened+timedelta(hours=3, minutes=30)
    state['sessions']['2026-11-04'] = {'open': opened.isoformat(), 'close': closed.isoformat()}
    (tmp_path/'state.json').write_text(json.dumps(state))
    (tmp_path/'events.jsonl').write_text('private-corrupt' if corrupt else '')
    result = audit(tmp_path, NOW)
    coverage = result['sessions']['2026-11-04']['event_coverage']
    if corrupt:
        assert coverage is None
    else:
        assert coverage['first_event_at'] is None and coverage['last_event_at'] is None
        assert coverage['opening_gap_seconds'] == coverage['closing_gap_seconds'] == 210*60
        # Boundary summaries overlap; the total must count each interval once.
        assert coverage['long_gap_interval_seconds'] == 210*60
    assert 'private-corrupt' not in json.dumps(result)


def test_ongoing_session_has_no_completed_closing_gap(tmp_path):
    state = fixture(tmp_path)
    opened = OPEN.replace(day=5)
    now = opened + timedelta(minutes=3)
    state['sessions']['2026-11-05'] = {'open': opened.isoformat(), 'close': CLOSE.replace(day=5).isoformat()}
    (tmp_path/'state.json').write_text(json.dumps(state))
    (tmp_path/'events.jsonl').write_text(json.dumps({'at': (opened+timedelta(minutes=1)).isoformat(), 'kind': 'flat'}))
    coverage = audit(tmp_path, now)['sessions']['2026-11-05']['event_coverage']
    assert coverage['opening_gap_seconds'] == 60
    assert coverage['closing_gap_seconds'] is None
    assert coverage['long_gap_interval_seconds'] == 0  # exactly 120 seconds is not over threshold


def test_unknown_intent_and_corrupt_tail_fail_closed_without_payloads(tmp_path):
    s = fixture(tmp_path)
    s['orders'] = {'private-id':{'payload':{'account':'private-account'}}}
    (tmp_path/'state.json').write_text(json.dumps(s))
    with (tmp_path/'events.jsonl').open('a') as f:
        f.write('{"private_secret":')
    r=audit(tmp_path,NOW)
    assert r['nonterminal_order_intents']==1 and r['malformed_or_future_events']==1
    assert 'private' not in json.dumps(r)


def test_future_timestamps_are_not_healthy(tmp_path):
    s=fixture(tmp_path,-100)
    s['last_event']['at']=(NOW+timedelta(seconds=30)).isoformat()
    (tmp_path/'state.json').write_text(json.dumps(s))
    r=audit(tmp_path,NOW)
    assert not r['news_fresh']
    assert 'runner_heartbeat_missing_stale_or_future' in r['issues']


def test_missing_state_is_review_required(tmp_path):
    r=audit(tmp_path,NOW)
    assert r['status']=='review_required'
    assert 'unreadable:state.json' in r['issues']


def test_recovered_collector_does_not_erase_reported_coverage_gap(tmp_path):
    fixture(tmp_path)
    path = tmp_path/'news/status.json'
    news = json.loads(path.read_text())
    news['coverage_gap'] = True
    path.write_text(json.dumps(news))
    r=audit(tmp_path,NOW)
    assert r['news_fresh'] and 'news_coverage_gap' in r['issues']
    assert r['status']=='review_required'


@pytest.mark.parametrize('field', ['last_event', 'sessions', 'orders'])
@pytest.mark.parametrize('bad', [None, [], 'private-secret'])
def test_nested_bad_state_fails_review_without_crash_or_disclosure(tmp_path, field, bad):
    state = fixture(tmp_path)
    state[field] = bad
    (tmp_path/'state.json').write_text(json.dumps(state))
    result = audit(tmp_path, NOW)
    assert 'invalid_object:' + field in result['issues']
    assert result['status'] == 'review_required'
    assert 'private-secret' not in json.dumps(result)
    if field == 'orders':
        assert result['order_intents'] is None
        assert result['nonterminal_order_intents'] is None


def test_unknown_order_schemas_are_unresolved_not_zero(tmp_path):
    state = fixture(tmp_path)
    state['orders'] = {'a': None, 'b': {'broker': []}, 'c': {'broker': {'status': []}}}
    (tmp_path/'state.json').write_text(json.dumps(state))
    result = audit(tmp_path, NOW)
    assert result['nonterminal_order_intents'] == 3
    assert 'invalid_order_record' in result['issues']


def test_untrusted_labels_and_nested_usage_are_not_published(tmp_path):
    state = fixture(tmp_path)
    state['last_event']['kind'] = 'private-secret'
    state['sessions'] = {'private-day': {}, '2026-11-04': None}
    (tmp_path/'state.json').write_text(json.dumps(state))
    (tmp_path/'events.jsonl').write_text(json.dumps(state['last_event']))
    (tmp_path/'ai_subscription_usage.json').write_text(json.dumps({
        'private-day': {}, '2026-11-04': [],
        '2026-11-05': {'a': None, 'b': {'status': ['private-secret']}}
    }))
    result = audit(tmp_path, NOW)
    assert result['last_event_kind'] == 'unknown'
    assert result['subscription_attempts']['2026-11-05'] == {'unknown': 2}
    assert 'private-' not in json.dumps(result)
    assert result['status'] == 'review_required'


def test_string_boolean_cannot_establish_closed_session(tmp_path):
    state = fixture(tmp_path)
    state['sessions'] = {'2026-11-04': {'closed': 'true'}}
    (tmp_path/'state.json').write_text(json.dumps(state))
    assert 'invalid_session_interval:2026-11-04' in audit(tmp_path, NOW)['issues']


@pytest.mark.parametrize('change', [
    {'close': '2026-11-04T14:32:00Z'},
    {'open': '2026-11-04T14:29:59.999999Z'},
    {'close': '2026-11-04T21:00:00.0000001Z'},
    {'open': '2026-11-05T14:30:00Z', 'close': '2026-11-05T21:00:00Z'},
    {'blocked': []},
    {'partial_attendance': 0},
    {'closed': False, 'closed_recorded_at': CLOSE.isoformat()},
])
def test_invalid_session_cannot_establish_coverage_from_empty_journal(tmp_path, change):
    state = fixture(tmp_path)
    state['sessions']['2026-11-04'] = {
        'open': OPEN.isoformat(), 'close': CLOSE.isoformat(), 'closed': True,
        'blocked': None, 'partial_attendance': False, **change,
    }
    (tmp_path/'state.json').write_text(json.dumps(state))
    (tmp_path/'events.jsonl').write_text('')
    result = audit(tmp_path, NOW)
    assert result['status'] == 'review_required'
    assert set(result['issues']) == {'heartbeat_journal_mismatch', 'invalid_session_interval:2026-11-04'}
    assert not result['sessions']


@pytest.mark.parametrize('target,original,corrupt,issue', [
    ('news/status.json', '"coverage_gap":', '"coverage_gap":true,"coverage_gap":', 'unreadable:news/status.json'),
    ('state.json', '"orders":', '"private-overflow":1e999,"orders":', 'unreadable:state.json'),
    ('events.jsonl', '"kind":', '"kind":"private-event","kind":', 'malformed_or_future_events'),
    ('news/status.json', '08:00:00+00:00', '09:00:00+00:60', 'news_unavailable'),
    ('state.json', '08:00:00+00:00', '08:00:00.0000001Z', 'runner_heartbeat_missing_stale_or_future'),
])
def test_health_rejects_ambiguous_evidence_without_disclosure(tmp_path, target, original, corrupt, issue):
    fixture(tmp_path)
    path = tmp_path/target
    raw = path.read_text()
    assert original in raw
    path.write_text(raw.replace(original, corrupt, 1))
    result = audit(tmp_path, NOW)
    assert result['status'] == 'review_required'
    assert issue in result['issues']
    assert 'private-' not in json.dumps(result)


def test_session_timeline_separates_hold_polls_from_later_faults(tmp_path):
    state = fixture(tmp_path)
    opened, closed = OPEN, CLOSE
    state['sessions']['2026-11-04']={'open':opened.isoformat(),'close':closed.isoformat(),'blocked':'monitoring_gap'}
    (tmp_path/'state.json').write_text(json.dumps(state))
    events=[{'at':(opened+timedelta(minutes=m)).isoformat(), 'kind':kind, **details}
            for m,kind,details in [
                (35,'ai_proposal',{'action':'HOLD','rationale':'PRIVATE_RATIONALE'}),
                (35.5,'ai_proposal',{'action':'HOLD'}),
                (66,'needs_attention',{'error_type':'TransportError','reason':'PRIVATE_EXCEPTION'}),
                (69,'needs_attention',{'reason':'Local/broker clock discrepancy'}),
                (70,'quote_failure',{}),
                (70,'entry_blocked',{'reason':'stale_or_unavailable_quote'}),
                (80,'flat',{})]]
    (tmp_path/'events.jsonl').write_text('\n'.join(json.dumps(e) for e in events))
    before=(tmp_path/'events.jsonl').read_bytes()
    result = audit(tmp_path, NOW)
    timeline = result['sessions']['2026-11-04']['timeline']
    assert timeline['first_problem_category']=='transport_error'
    assert timeline['first_problem_event_at']==(opened+timedelta(minutes=66)).isoformat()
    assert timeline['proposal_poll_actions']=={'HOLD':2}
    assert timeline['proposal_poll_events_before_first_problem']==2
    assert timeline['proposal_poll_events_at_or_after_first_problem']==0
    assert timeline['problem_event_counts']=={'transport_error':1,'clock_discrepancy':1,'quote_failure':1,'quote_unavailable':1}
    assert 'PRIVATE' not in json.dumps(result)
    assert before==(tmp_path/'events.jsonl').read_bytes()


@pytest.mark.parametrize('corruption', ['tail', 'action', 'order'])
def test_untrustworthy_events_have_unknown_timeline(tmp_path, corruption):
    state = fixture(tmp_path)
    opened = OPEN
    state['sessions']['2026-11-04']={'open':opened.isoformat(),'close':CLOSE.isoformat()}
    (tmp_path/'state.json').write_text(json.dumps(state))
    events=[{'at':(opened+timedelta(minutes=35)).isoformat(),'kind':'ai_proposal','action':'HOLD'},
            {'at':(opened+timedelta(minutes=36)).isoformat(),'kind':'flat'}]
    if corruption == 'action':
        events[0]['action'] = ['PRIVATE_ACTION']
    if corruption == 'order':
        events.reverse()
    raw='\n'.join(json.dumps(e) for e in events)
    if corruption == 'tail':
        raw += '\nPRIVATE_CORRUPT'
    (tmp_path/'events.jsonl').write_text(raw)
    result=audit(tmp_path,NOW)
    assert result['sessions']['2026-11-04']['timeline'] is None
    assert result['status']=='review_required' and 'PRIVATE' not in json.dumps(result)


def test_unknown_problem_reason_never_leaks_and_no_problem_is_not_zero_time(tmp_path):
    state = fixture(tmp_path)
    opened = OPEN
    state['sessions']['2026-11-04']={'open':opened.isoformat(),'close':CLOSE.isoformat()}
    (tmp_path/'state.json').write_text(json.dumps(state))
    (tmp_path/'events.jsonl').write_text(json.dumps({'at':(opened+timedelta(minutes=35)).isoformat(),'kind':'flat'}))
    timeline=audit(tmp_path,NOW)['sessions']['2026-11-04']['timeline']
    assert timeline['first_problem_event_at'] is None
    assert timeline['proposal_poll_events_before_first_problem'] is None
    (tmp_path/'events.jsonl').write_text(json.dumps({'at':(opened+timedelta(minutes=35)).isoformat(),'kind':'entry_blocked','reason':{'PRIVATE':True}}))
    result=audit(tmp_path,NOW)
    assert result['sessions']['2026-11-04']['timeline']['problem_event_counts']=={'other_entry_block':1}
    assert 'PRIVATE' not in json.dumps(result)


@pytest.mark.parametrize('kind', ['flat', 'waiting_for_cancel', 'order_submitted'])
def test_monitoring_gap_actions_are_visible_without_claiming_detection_time(tmp_path, kind):
    state = fixture(tmp_path)
    opened = OPEN
    state['sessions']['2026-11-04']={'open':opened.isoformat(),'close':CLOSE.isoformat(),'blocked':'monitoring_gap'}
    (tmp_path/'state.json').write_text(json.dumps(state))
    at=(opened+timedelta(minutes=41)).isoformat()
    events=[{'at':at,'kind':kind,'reason':'monitoring_gap'},
            {'at':(opened+timedelta(minutes=42)).isoformat(),'kind':'flat','reason':'session_end'}]
    (tmp_path/'events.jsonl').write_text('\n'.join(json.dumps(e) for e in events))
    result=audit(tmp_path,NOW)['sessions']['2026-11-04']['timeline']
    assert result['first_monitoring_gap_action_at']==at
    assert result['first_problem_category']=='monitoring_gap'
    assert result['problem_event_counts']=={'monitoring_gap':1}
    assert result['first_entry_block_at'] is None  # Distinct event, not invented.


@pytest.mark.parametrize("change", ["empty", "older", "fault", "flag", "reordered_keys"])
def test_cli_checks_heartbeat_against_last_physical_event(tmp_path, monkeypatch, capsys, change):
    import sys
    from cash_cow.paper import health

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz)

    directory = tmp_path / "data/telemetry/paper_ai_v1"
    directory.mkdir(parents=True)
    state = fixture(directory)
    last = state["last_event"]
    last["flag"] = True
    (directory / "state.json").write_text(json.dumps(state))
    tail = dict(reversed(list(last.items())))
    if change == "older":
        tail["at"] = (NOW - timedelta(minutes=5)).isoformat()
    elif change == "fault":
        tail.update(kind="needs_attention", reason="private-broker-error")
    elif change == "flag":
        tail["flag"] = 1
    lines = [] if change == "empty" else [tail]
    if change == "fault":
        lines.insert(0, last)  # Same instant, but the journal advanced.
    journal = directory / "events.jsonl"
    journal.write_text("".join(json.dumps(row) + "\n" for row in lines))
    before = {p: p.read_bytes() for p in directory.rglob("*") if p.is_file()}
    monkeypatch.setattr(health, "__file__", str(tmp_path / "cash_cow/paper/health.py"))
    monkeypatch.setattr(health, "datetime", Clock)
    monkeypatch.setattr(sys, "argv", ["health", "--config", "paper_ai_v1"])
    with pytest.raises(SystemExit) as error:
        health.main()
    output = capsys.readouterr()
    assert not output.err and "private-" not in output.out
    result = json.loads(output.out)
    valid = change == "reordered_keys"
    assert error.value.code == (0 if valid else 2)
    assert result["issues"] == ([] if valid else ["heartbeat_journal_mismatch"])
    assert result["heartbeat_age_seconds"] == 0
    assert before == {p: p.read_bytes() for p in before}


@pytest.mark.parametrize('change', [
    'missing_coverage_gap', 'missing_truncated', 'missing_error', 'missing_window_start',
    'missing_new_revisions', 'missing_trading_effect',
    {'coverage_gap': 0}, {'truncated': 0}, {'error': False}, {'error': ''},
    {'window_start': 'private-clock'}, {'window_start': NOW.isoformat()},
    {'window_start': '2026-11-05T07:44:59.999999Z'}, {'new_revisions': -1},
    {'new_revisions': False}, {'new_revisions': 1.0}, {'trading_effect': 'private-value'},
    {'last_attempt': NOW.isoformat()}, {},
])
def test_cli_checks_collector_status_against_success_contract(tmp_path, monkeypatch, capsys, change):
    import sys
    from cash_cow.paper import health
    from cash_cow.paper.news import NewsCollector

    class Client:
        def news_page(self, start, end, token):
            return {'news': []}

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz)

    folder = tmp_path / 'data/telemetry/paper_ai_v1'
    folder.mkdir(parents=True)
    fixture(folder)
    status = NewsCollector(Client(), folder).collect(NOW)
    if isinstance(change, str):
        del status[change.removeprefix('missing_')]
    else:
        status.update(change)
    path = folder / 'news/status.json'
    path.write_text(json.dumps(status))
    before = path.read_bytes()
    monkeypatch.setattr(health, '__file__', str(tmp_path / 'cash_cow/paper/health.py'))
    monkeypatch.setattr(health, 'datetime', Clock)
    monkeypatch.setattr(sys, 'argv', ['health', '--config', 'paper_ai_v1'])
    with pytest.raises(SystemExit) as error:
        health.main()
    output = capsys.readouterr()
    assert not output.err and 'private-' not in output.out
    assert path.read_bytes() == before
    result = json.loads(output.out)
    assert error.value.code == (2 if change else 0)
    assert result['news_age_seconds'] == 0
    assert result['news_fresh'] is (not change)
    assert result['news_coverage_gap_now'] is bool(change)
    assert result['issues'] == (['invalid_news_status', 'news_unavailable', 'news_coverage_gap'] if change else [])


def test_collector_failure_preserves_previous_success_and_truncation(tmp_path):
    fixture(tmp_path)
    status_path = tmp_path / 'news/status.json'
    status = json.loads(status_path.read_bytes())
    status.update(window_start='2026-11-05T02:45:00-05:00', truncated=True, new_revisions=1)
    status_path.write_text(json.dumps(status))
    result = audit(tmp_path, NOW)
    assert result['news_fresh'] and result['issues'] == ['news_window_truncated']
    status.update(error='TransportError', last_attempt=(NOW+timedelta(seconds=5)).isoformat())
    status_path.write_text(json.dumps(status))
    result = audit(tmp_path, NOW+timedelta(seconds=6))
    assert not result['news_fresh'] and result['news_age_seconds'] == 6
    assert result['issues'] == ['news_unavailable', 'news_window_truncated']
