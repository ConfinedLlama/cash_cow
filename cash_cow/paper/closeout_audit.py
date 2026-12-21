"""Recompute and compare the retained closed paper trial, entirely offline.

Successful comparison means unchanged evidence, not profitable or ready to trade.
No caller-supplied scorecard summary is accepted and no source is repaired.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from . import scorecard
from cash_cow.evidence_json import decode_object
from cash_cow.packet_research.clocks import timestamp

ROOT = Path(__file__).resolve().parents[2]
CLOSEOUT = 'reports/research/paper_ai_v1_closeout_2026-12-03.json'
REFERENCE = 'data/research/scorecard-20261203T0801.json'
CLOSEOUT_SHA256 = '83ed53a7189bda28c3d2ff8a5bc5c959bf784f9e09c57eda257f644b48fb6742'
MONTHLY_FIELDS = ('compounded_monthly_return', 'profitable_months', 'target_hit_months', 'worst_month')
PARTIAL_FIELDS = ('sessions', 'first_session', 'last_session', 'observed_return',
                  'observed_net_pnl', 'session_close_drawdown', 'fees_already_in_nav', 'cost_basis')


def source_hashes(root, calendar, snapshot, closeout):
    """Track all scorecard inputs, including the complete decision-file set."""
    directory = root/'data/telemetry/paper_ai_v1'
    paths = [calendar, snapshot, closeout, root/'configs/paper_ai_v1.json']
    paths.extend(directory/name for name in ('state.json', 'sessions.json', 'events.jsonl',
                                           'ai_subscription_usage.json', 'news/status.json'))
    paths.extend(sorted((directory/'ai_decisions').glob('*.json')))
    result = {}
    for path in paths:
        if path.is_symlink():
            raise ValueError('symlink_source')
        result[path] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def _bound_object(path, hashes):
    """Require the bytes being decoded to match the initial inventory."""
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != hashes[path]:
        raise ValueError('changed_comparison_input')
    return decode_object(raw)


def compare(current, retained, configuration_hash):
    """Compare fields with stable meanings, ignoring changing freshness clocks."""
    issues = []
    expected_window = {'start': str(scorecard.START), 'end': str(scorecard.END),
                       'scheduled_sessions': 20, 'elapsed_sessions': 20}
    attendance = current['attendance']
    if (retained['schema'] != 'paper_trial_closeout_v1' or retained['trial'] != 'paper_ai_v1'
            or retained['mode'] != 'paper' or retained['window'] != expected_window
            or attendance['trial_start'] != expected_window['start']
            or attendance['trial_last_session'] != expected_window['end']
            or attendance['planned_sessions'] != 20 or attendance['elapsed_sessions'] != 20):
        issues.append('fixed_window_changed')
    rows = current['sessions']
    if len(rows) != 20 or rows != retained['sessions']:
        issues.append('session_rows_changed')
    if dict(Counter(row['coverage'] for row in rows)) != retained['coverage']:
        issues.append('coverage_changed')
    performance, decisions, executions = (current[key] for key in ('paper_performance', 'decisions', 'executions'))
    if performance['mode'] != 'paper' or performance['strategy_id'] != 'paper_ai_v1_cost_stress':
        issues.append('accounting_identity_changed')
    partial = {key: performance[key] for key in PARTIAL_FIELDS}
    if partial != retained['partial_accounting']:
        issues.append('partial_accounting_changed')
    if any(retained['complete_month_metrics'][key] is not None for key in MONTHLY_FIELDS):
        issues.append('unsupported_complete_month_claim')
    if (executions != retained['executions'] or current['order_intents'] != executions['durable_intents']
            or not 0 <= current['nonterminal_order_intents'] <= executions['durable_intents']):
        issues.append('execution_evidence_changed')
    completed = decisions['decision_statuses'].get('completed', 0)
    decision_summary = {'unique_completed': completed, 'actions': decisions['completed_actions'],
                        'proposal_events': decisions['proposal_events'],
                        'repeated_events': decisions['repeated_proposal_events']}
    if decision_summary != retained['decisions']:
        issues.append('decision_counts_changed')
    session_completed = sum(row['ai_decisions']['record_statuses']['completed'] for row in rows
                            if row['ai_decisions']['status'] == 'integrity_checked')
    if (decisions['status'] != 'integrity_checks_passed' or decisions['errors']
            or any(row['ai_decisions']['status'] != 'integrity_checked' for row in rows)
            or completed != session_completed
            or sum(decisions['completed_actions'].values()) != completed
            or sum(decisions['decision_statuses'].values()) != decisions['unique_records']
            or decisions['proposal_events'] != decisions['repeated_proposal_events'] + decisions['unique_decisions_referenced']
            or not 0 <= decisions['unique_decisions_referenced'] <= completed
            or not set(decisions['by_session']) <= {row['session_date'] for row in rows}):
        issues.append('decision_evidence_unverifiable')
    provenance = {
        'reference_sha256': current['reference_source_sha256'],
        'calendar_sha256': current['calendar_source_sha256'],
        'state_sha256': current['execution_state_sha256'],
        'accounting_sha256': performance['sha256'],
        'decision_manifest_sha256': decisions['manifest_sha256'],
        'configuration_sha256': configuration_hash,
    }
    for key, observed in provenance.items():
        if observed != retained['provenance'][key]:
            issues.append(key.removesuffix('_sha256') + '_provenance_changed')
    if retained['provenance']['reference_snapshot'] != REFERENCE:
        issues.append('retained_reference_path_changed')
    return issues


def _stop_suffix(root, before, retained, now):
    """Test a single cutoff against the pinned manifest without altering the journal."""
    directory = root / 'data/telemetry/paper_ai_v1'
    path = directory / 'events.jsonl'
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != before[path]:
        return None
    cutoff = timestamp(retained['recorded_at'])
    prefix = hashlib.sha256()
    last, count = None, 0
    for line in raw.splitlines(keepends=True):
        event = decode_object(line)
        at = timestamp(event['at'])
        if at <= cutoff:
            if last is not None:
                return None
            prefix.update(line)
            continue
        if (not line.endswith(b'\n') or event.get('kind') != 'stopped'
                or set(event) - {'kind', 'at', 'next_open'}
                or at > now or (last is not None and at <= timestamp(last['at']))
                or ('next_open' in event and timestamp(event['next_open']) <= at)):
            return None
        last = event
        count += 1
    if last is None:
        return None
    state_path = directory / 'state.json'
    state = state_path.read_bytes()
    if (hashlib.sha256(state).hexdigest() != before[state_path]
            or decode_object(state).get('last_event') != last):
        return None
    ledger = 'ai_subscription_usage.json'
    manifest = {'events.jsonl': prefix.hexdigest(), ledger: before[directory / ledger]}
    manifest.update({str(p.relative_to(directory)): digest for p, digest in before.items()
                     if p.parent == directory / 'ai_decisions'})
    digest = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    if digest != retained['provenance']['decision_manifest_sha256']:
        return None
    return {'decision_manifest_matches_through_closeout': True,
            'later_stop_events': count, 'original_state_verified': False}


def audit(root, calendar, snapshot=None, closeout=None, now=None):
    root, calendar = Path(root), Path(calendar)
    snapshot, closeout = Path(snapshot or root/REFERENCE), Path(closeout or root/CLOSEOUT)
    now = now or datetime.now(timezone.utc)
    before = source_hashes(root, calendar, snapshot, closeout)
    if before[closeout] != CLOSEOUT_SHA256:
        return {'status': 'review_required', 'issues': ['retained_closeout_changed']}
    retained = _bound_object(closeout, before)
    if timestamp(retained['recorded_at']) > now:
        raise ValueError('closeout_not_yet_observed')
    current = scorecard.build_report(snapshot, calendar, root, now)
    # The retained broker audit hashes canonical configuration content, not file
    # formatting. Raw bytes still participate in the before/after race check.
    configuration = _bound_object(root/'configs/paper_ai_v1.json', before)
    configuration_hash = hashlib.sha256(json.dumps(configuration, sort_keys=True).encode()).hexdigest()
    issues = compare(current, retained, configuration_hash)
    diagnostic = None
    if set(issues) == {'decision_manifest_provenance_changed', 'state_provenance_changed'}:
        diagnostic = _stop_suffix(root, before, retained, now)
    if source_hashes(root, calendar, snapshot, closeout) != before:
        issues.append('evidence_changed_during_audit')
        diagnostic = None
    if issues:
        result = {'status': 'review_required', 'issues': sorted(set(issues))}
        if diagnostic:
            result['journal_diagnostic'] = diagnostic
        return result
    return {'status': 'closed_trial_unchanged', 'issues': [], 'trial': 'paper_ai_v1',
            'as_of': now.isoformat(), 'retained_closeout_sha256': before[closeout],
            'elapsed_sessions': 20, 'coverage': retained['coverage'],
            'accounting_sessions': current['paper_performance']['sessions'],
            'filled_orders': current['executions']['orders_with_fills'],
            'unique_completed_decisions': current['decisions']['decision_statuses'].get('completed', 0),
            'complete_month_metrics': 'unavailable',
            'limits': 'Unchanged closed-trial evidence is not successful attendance, profitability, broker reconciliation or activation approval. Sources were freshly recomputed and sequentially rechecked, not read atomically. Concurrent changes reverted between reads can escape detection. No price fetches, orders, model requests, source repairs or new evaluation dates.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--calendar', type=Path, required=True)
    parser.add_argument('--snapshot', type=Path, help='Existing retained reference only; never fetched')
    parser.add_argument('--closeout', type=Path, help='Retained artifact; its original digest is pinned')
    args = parser.parse_args()
    try:
        result = audit(ROOT, args.calendar, args.snapshot, args.closeout)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RecursionError):
        result = {'status': 'review_required', 'issues': ['invalid_or_unreadable_closeout_evidence']}
    print(json.dumps(result, indent=2, allow_nan=False))
    return 2 if result['issues'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
