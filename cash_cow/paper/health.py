"""Read-only local telemetry audit. Never calls a broker, model or service manager.

Run: python -m cash_cow.paper.health --config paper_ai_v1
Exit 2 means an operational issue requires review, not a command to reset state.
"""
import argparse
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
from pathlib import Path

from ..evidence_json import decode_object
from ..packet_research.clocks import timestamp
from .runner import NY, TERMINAL

EVENT_KINDS = {
    'needs_attention', 'flat', 'market_closed', 'warmup', 'stopped',
    'order_submitted', 'submission_uncertain', 'waiting_for_cancel',
    'waiting_for_fill', 'observation', 'ai_waiting_or_unavailable',
    'ai_proposal', 'no_entry', 'entry_blocked', 'holding', 'quote_failure',
}
EVENT_EVIDENCE_ISSUES = frozenset({
    'unreadable:events.jsonl', 'malformed_or_future_events',
    'nonmonotonic_event_times', 'unknown_event_kind',
})


def diagnostic_labels(event):
    """Map private event details to fixed labels; never return free text."""
    kind = event['kind']
    action = event.get('action') if kind == 'ai_proposal' else None
    if not isinstance(action, str) or action not in {'BUY', 'HOLD', 'EXIT'}:
        action = None
    fault = None
    if kind == 'needs_attention':
        if event.get('error_type') == 'TransportError':
            fault = 'transport_error'
        elif event.get('reason') == 'Local/broker clock discrepancy':
            fault = 'clock_discrepancy'
        else:
            fault = 'other_operational_error'
    elif kind == 'quote_failure':
        fault = 'quote_failure'
    elif kind == 'entry_blocked':
        reason = event.get('reason')
        labels = {'stale_or_unavailable_quote': 'quote_unavailable',
                  'quote_expired_before_submission': 'quote_expired',
                  'spread_limit': 'spread_limit', 'shortened_session': 'shortened_session',
                  'insufficient_cash_for_whole_share': 'insufficient_cash',
                  'entry_cutoff_before_submission': 'entry_cutoff',
                  'asset_unavailable': 'asset_unavailable'}
        fault = labels.get(reason, 'other_entry_block') if isinstance(reason, str) else 'other_entry_block'
    elif kind == 'submission_uncertain':
        fault = 'submission_uncertain'
    elif kind in {'flat', 'waiting_for_cancel', 'order_submitted'} and event.get('reason') == 'monitoring_gap':
        fault = 'monitoring_gap'
    return fault, action


def session_timeline(records, opened, end):
    selected = [r for r in records if opened <= r[0] <= end]
    problems = [r for r in selected if r[2] is not None]
    proposals = [r for r in selected if r[1] == 'ai_proposal']
    blocks = [r for r in selected if r[1] == 'entry_blocked']
    monitoring_blocks = [r for r in selected if r[2] == 'monitoring_gap']
    first = problems[0] if problems else None
    return {
        'problem_event_counts': dict(Counter(r[2] for r in problems)),
        'first_problem_event_at': first[0].isoformat() if first else None,
        'first_problem_category': first[2] if first else None,
        'first_entry_block_at': blocks[0][0].isoformat() if blocks else None,
        'first_monitoring_gap_action_at': monitoring_blocks[0][0].isoformat() if monitoring_blocks else None,
        'first_proposal_event_at': proposals[0][0].isoformat() if proposals else None,
        'last_proposal_event_at': proposals[-1][0].isoformat() if proposals else None,
        'proposal_poll_actions': dict(Counter(r[3] for r in proposals)),
        'proposal_poll_events_before_first_problem': sum(r[0] < first[0] for r in proposals) if first else None,
        'proposal_poll_events_at_or_after_first_problem': sum(r[0] >= first[0] for r in proposals) if first else None,
        'limits': 'Logged observations only. Proposal polling repeats are not unique decisions or fills. First problem includes entry filters and is not necessarily a persistent halt or the true onset of downtime. No causal attribution.'
    }


def valid_day(value):
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def age_seconds(value, now):
    try:
        return (now - timestamp(value)).total_seconds()
    except (TypeError, ValueError, AttributeError):
        return None


def _valid_news_status(news, now):
    """A timestamp alone does not verify the collector's last successful poll."""
    try:
        success = timestamp(news['last_success'])
        revisions = news['new_revisions']
        if (success - timestamp(news['window_start']) != timedelta(minutes=15)
                or type(revisions) is not int or revisions < 0
                or type(news['coverage_gap']) is not bool or type(news['truncated']) is not bool
                or news['trading_effect'] != 'none'):
            return False
        # A failure retains the previous poll and adds the failed attempt.
        if news['error'] is None:
            return 'last_attempt' not in news
        return (isinstance(news['error'], str) and bool(news['error'].strip())
                and success <= timestamp(news['last_attempt']) <= now)
    except (KeyError, ValueError, TypeError, OverflowError):
        return False


def session_bounds(day):
    """Return the SPY open and possible close instants for a New York trading date."""
    trading_day = date.fromisoformat(day)
    opened = datetime.combine(trading_day, time(9, 30), NY)
    closes = {label: datetime.combine(trading_day, time.fromisoformat(label), NY)
              for label in ('13:00', '16:00')}
    return opened, closes


def _session_interval(day, session, now):
    """Check the runner's flags and any recorded observation clocks before aggregation."""
    if not isinstance(session, dict) or any(
        key in session and not isinstance(session[key], bool)
        for key in ('closed', 'partial_attendance', 'unresolved_at_close')
    ):
        raise ValueError('Invalid session shape')
    blocked = session.get('blocked')
    if blocked is not None and (not isinstance(blocked, str) or not blocked.strip()):
        raise ValueError('Invalid block reason')
    opened, closed = timestamp(session['open']), timestamp(session['close'])
    expected_open, possible_closes = session_bounds(day)
    if opened != expected_open or opened > now or closed not in possible_closes.values():
        raise ValueError('Invalid session interval')
    if session.get('closed') and (now < closed or 'partial_attendance' not in session or 'blocked' not in session):
        raise ValueError('Invalid closed session')

    first_seen = timestamp(session['first_seen']) if 'first_seen' in session else opened
    if not opened <= first_seen < closed or first_seen > now:
        raise ValueError('Invalid observation time')
    if 'first_seen' in session and session.get('partial_attendance') != (first_seen > opened + timedelta(minutes=1)):
        raise ValueError('Inconsistent attendance flag')
    if 'monitoring_gap_detected_at' in session:
        detected = timestamp(session['monitoring_gap_detected_at'])
        if not blocked or not first_seen <= detected < closed or detected > now:
            raise ValueError('Inconsistent monitoring gap')
    if 'closed_recorded_at' in session:
        if not session.get('closed') or not closed <= timestamp(session['closed_recorded_at']) <= now:
            raise ValueError('Invalid close observation')
    return opened, closed


def audit(directory, now=None):
    """Return sanitized aggregates; source hashes identify each read, not a transaction."""
    directory = Path(directory)
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Audit time must include timezone")
    issues, hashes = [], {}

    def object_value(value, label):
        if not isinstance(value, dict):
            issues.append('invalid_object:' + label)
            return {}
        return value

    def event_kind(value):
        if not isinstance(value, str) or value not in EVENT_KINDS:
            issues.append('unknown_event_kind')
            return 'unknown'
        return value

    def read(name, optional=False):
        path = directory / name
        if optional and not path.exists():
            return {}
        try:
            raw = path.read_bytes()
            hashes[name] = hashlib.sha256(raw).hexdigest()
            return decode_object(raw)
        except (OSError, ValueError, RecursionError):
            issues.append("unreadable:" + name)
            return {}

    state = read("state.json")
    news = read("news/status.json")
    last = object_value(state.get("last_event"), 'last_event')
    last_kind = event_kind(last.get('kind')) if last else None
    age = age_seconds(last.get("at"), now)
    if age is None or age < 0 or age > 120:
        issues.append("runner_heartbeat_missing_stale_or_future")
    if last_kind == "needs_attention":
        issues.append("runner_needs_attention")
    if state.get("halt"):
        issues.append("runner_halted")
    if (directory / "STOP").exists():
        issues.append("stop_requested")
    news_age = age_seconds(news.get("last_success"), now)
    valid_status = _valid_news_status(news, now)
    if not valid_status and "last_success" in news:
        issues.append("invalid_news_status")
    news_fresh = valid_status and news_age is not None and 0 <= news_age <= 600 and news["error"] is None
    if not news_fresh:
        issues.append("news_unavailable")
    if news.get("truncated") is True:
        issues.append("news_window_truncated")
    # The last saved gap flag cannot establish present coverage after an outage.
    news_gap = not valid_status or news_age is None or not 0 <= news_age <= 900 or news["coverage_gap"]
    if news_gap:
        issues.append("news_coverage_gap")

    tail = None
    events, diagnostics, malformed = [], [], 0
    try:
        raw = (directory / "events.jsonl").read_bytes()
        hashes["events.jsonl"] = hashlib.sha256(raw).hexdigest()
        for line in raw.splitlines():
            tail = None
            try:
                event = decode_object(line)
                at = timestamp(event["at"])
                if not isinstance(event["kind"], str) or at > now:
                    raise ValueError("Invalid event")
                kind = event_kind(event['kind'])
                events.append((at, kind))
                fault, action = diagnostic_labels(event)
                if kind == 'ai_proposal' and action is None:
                    issues.append('invalid_proposal_action')
                diagnostics.append((at, kind, fault, action))
                tail = event
            except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                malformed += 1
    except OSError:
        issues.append("unreadable:events.jsonl")
    # The runner appends the same event before saving state. Compare the last
    # physical line before sorting, including details and JSON scalar types.
    # Separate reads can race a writer, so report a mismatch without rewriting
    # either file or discarding the independently observed historical gaps.
    try:
        if last and json.dumps(last, sort_keys=True) != json.dumps(tail, sort_keys=True):
            issues.append("heartbeat_journal_mismatch")
    except (ValueError, RecursionError):
        issues.append("heartbeat_journal_mismatch")
    if malformed:
        issues.append("malformed_or_future_events")
    if any(a[0] > b[0] for a, b in zip(events, events[1:])):
        issues.append("nonmonotonic_event_times")
    events.sort(key=lambda row: row[0])
    diagnostics.sort(key=lambda row: row[0])

    trustworthy_events = EVENT_EVIDENCE_ISSUES.isdisjoint(issues)
    sessions = {}
    for day, session in object_value(state.get("sessions"), 'sessions').items():
        if not valid_day(day):
            issues.append('invalid_session_date')
            continue
        try:
            opened, closed = _session_interval(day, session, now)
            end = min(closed, now)
            session_times = [at for at, _ in events if opened <= at <= end]
            times = [opened] + session_times + [end]
            gaps = [(b-a).total_seconds() for a,b in zip(times,times[1:])]
            # These are gaps between log events, not measured process downtime or
            # missing price bars. Keep boundary gaps even when no events exist.
            coverage = {
                'first_event_at': session_times[0].isoformat() if session_times else None,
                'last_event_at': session_times[-1].isoformat() if session_times else None,
                'opening_gap_seconds': ((session_times[0] if session_times else end)-opened).total_seconds(),
                'closing_gap_seconds': (closed-(session_times[-1] if session_times else opened)).total_seconds() if now >= closed else None,
                'long_gap_interval_seconds': sum(g for g in gaps if g > 120),
                'observed_interval_seconds': (end-opened).total_seconds(),
            } if trustworthy_events else None
            blocked = bool(session.get("blocked"))
            sessions[day] = {
                "blocked": blocked, "partial_attendance": bool(session.get("partial_attendance")),
                "closed": bool(session.get("closed")),
                "unresolved_at_close": bool(session.get("unresolved_at_close")),
                "max_event_gap_seconds": max(gaps, default=0),
                "event_gaps_over_120_seconds": sum(g > 120 for g in gaps),
                "events": dict(Counter(kind for at,kind in events if opened <= at <= end)),
                "event_coverage": coverage,
                "timeline": session_timeline(diagnostics, opened, end)
                    if trustworthy_events and 'invalid_proposal_action' not in issues else None,
            }
            if (blocked or session.get("partial_attendance") or session.get("unresolved_at_close")
                    or (now >= closed and not session.get("closed")) or any(g > 120 for g in gaps)):
                issues.append("session_requires_coverage_review:" + day)
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
            issues.append("invalid_session_interval:" + day)
    raw_orders = state.get('orders')
    orders = object_value(raw_orders, 'orders')
    pending = 0 if isinstance(raw_orders, dict) else None
    for order in orders.values():
        if not isinstance(order, dict) or not isinstance(order.get('broker', {}), dict):
            issues.append('invalid_order_record')
            pending += 1
            continue
        status = order.get('broker', {}).get('status')
        pending += not isinstance(status, str) or status not in TERMINAL
    if pending:
        issues.append("nonterminal_order_intents")
    usage = read("ai_subscription_usage.json", optional=True)
    usage_counts = {}
    for day, attempts in usage.items():
        if not valid_day(day):
            issues.append('invalid_usage_date')
            continue
        counts = Counter()
        for value in object_value(attempts, 'usage_attempts').values():
            status = value.get('status') if isinstance(value, dict) else None
            if not isinstance(status, str) or status not in {'pending', 'failed', 'completed'}:
                issues.append('invalid_usage_status')
                status = 'unknown'
            counts[status] += 1
        usage_counts[day] = dict(counts)
    issues = list(dict.fromkeys(issues))
    return {"as_of": now.isoformat(), "status": "review_required" if issues else "no_local_issue_detected",
            "issues": issues, "heartbeat_age_seconds": age, "last_event_kind": last_kind,
            "news_age_seconds": news_age, "news_fresh": news_fresh, "news_coverage_gap_now": news_gap,
            "order_intents": len(orders) if isinstance(raw_orders, dict) else None, "nonterminal_order_intents": pending,
            "sessions": sessions, "subscription_attempts": usage_counts,
            "malformed_or_future_events": malformed, "source_sha256": hashes,
            "limits": "Local files only; broker reconciliation, process ownership and power assertions require separate checks. Event density is not successful market-data or signal coverage. Files are read separately while the service may write."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", choices=("paper_v1", "paper_ai_v1"), default="paper_ai_v1")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    result = audit(root / "data/telemetry" / args.config)
    print(json.dumps(result, indent=2))
    raise SystemExit(2 if result["issues"] else 0)


if __name__ == "__main__":
    main()
