"""Offline post-window availability accounting; never retrieves releases.

Identity reviews are local human assertions bound to saved body hashes.
This does not parse economic values or feed a trading/model packet.
"""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path

from .release_plan import (DEADLINES, ROUTES, build_plan, fields, read_json,
                           sha256, timestamp, validate_roster)

OUTCOMES = {'response', 'network_error', 'timeout', 'access_restricted', 'oversized_body'}


def body_digest(path):
    if path.is_symlink():
        raise ValueError('symlink_body')
    with path.open('rb') as stream:
        raw = stream.read(5_000_001)
    if not raw or len(raw) > 5_000_000:
        raise ValueError('invalid_body_size')
    return hashlib.sha256(raw).hexdigest(), len(raw)


def _timing_verified(wall, duration):
    if not timedelta(0) <= wall <= timedelta(seconds=10) or duration > 10:
        return False
    # Build the inclusive bounds from whole wall microseconds. Subtracting
    # floats can misclassify exactly one second of skew (e.g. 2.22 - 1.22).
    one_second = timedelta(seconds=1)
    lower = Decimal(str((wall - one_second).total_seconds()))
    upper = Decimal(str((wall + one_second).total_seconds()))
    return lower <= duration <= upper


def evaluate(roster, receipts, directory, as_of):
    plan = build_plan(roster, as_of)
    releases = {key: (unit, scheduled) for key, unit, scheduled in validate_roster(roster, as_of)}
    attempts = {a['attempt_id']: a for a in plan['attempts']}
    cutoff = timestamp(as_of)
    # Last slot permits ten seconds to start and ten seconds to finish.
    end = max(timestamp(a['scheduled_at']) for a in attempts.values()) + timedelta(seconds=20)
    if cutoff < end:
        raise ValueError('window_not_complete')
    fields(receipts, 'schema roster_sha256 records schedule_changes')
    if (receipts['schema'] != 'release_receipts_v1' or receipts['roster_sha256'] != plan['roster_sha256']
            or not isinstance(receipts['records'], list) or len(receipts['records']) > 128
            or not isinstance(receipts['schedule_changes'], list)):
        raise ValueError('invalid_receipt_manifest')
    changes = {}
    for change in receipts['schedule_changes']:
        fields(change, 'unit_id observed_at kind')
        key = change['unit_id']
        if (not isinstance(key, str) or key not in releases or key in changes
                or change['kind'] not in ('rescheduled', 'cancelled')
                or not timestamp(roster['frozen_at']) <= timestamp(change['observed_at']) <= cutoff):
            raise ValueError('invalid_schedule_change')
        changes[key] = {'observed_at': change['observed_at'], 'kind': change['kind']}
    records, verified_bodies, body_identities = {}, {}, {}
    restricted = Counter()
    valid = {(unit_id, route): [] for unit_id in releases for route in ROUTES}
    for record in receipts['records']:
        fields(record, 'attempt_id started_at completed_at monotonic_seconds outcome http_status received_url body_size body_sha256 identity_review')
        key = record['attempt_id']
        if not isinstance(key, str) or key not in attempts or key in records:
            raise ValueError('invalid_or_repeated_attempt')
        attempt = attempts[key]
        started, completed = timestamp(record['started_at']), timestamp(record['completed_at'])
        duration, size, outcome = record['monotonic_seconds'], record['body_size'], record['outcome']
        if type(duration) not in (int, float, Decimal):
            raise ValueError('invalid_receipt_duration')
        # Direct callers can supply the same numbers as the journal's JSON encoder.
        duration = Decimal(str(duration))
        if (not duration.is_finite() or duration < 0
                or type(size) is not int or size < 0 or not isinstance(outcome, str) or outcome not in OUTCOMES
                or started > cutoff or completed > cutoff):
            raise ValueError('invalid_receipt_timing_or_outcome')
        status = record['http_status']
        if outcome == 'response':
            if type(status) is not int or not 100 <= status <= 599 or not isinstance(record['received_url'], str):
                raise ValueError('invalid_http_receipt')
        elif status is not None or record['received_url'] is not None:
            raise ValueError('invalid_error_receipt')
        body_hash = record['body_sha256']
        if body_hash is not None:
            sha256(body_hash)
            if outcome != 'response':
                raise ValueError('unexpected_error_body')
            path = Path(directory)/'bodies'/f'{body_hash}.bin'
            if path.parent.is_symlink() or body_digest(path) != (body_hash, size):
                raise ValueError('body_evidence_mismatch')
            verified_bodies[path] = (body_hash, size)
        elif size and outcome != 'oversized_body':
            raise ValueError('missing_body')
        review = record['identity_review']
        if review is not None:
            fields(review, 'family reference_month scheduled_at reviewed_at')
            if body_hash is None or not completed <= timestamp(review['reviewed_at']) <= cutoff:
                raise ValueError('invalid_identity_review')
            identity = (review['family'], review['reference_month'], timestamp(review['scheduled_at']))
            if body_hash in body_identities and body_identities[body_hash] != identity:
                raise ValueError('conflicting_body_identity')
            body_identities[body_hash] = identity
        unit, release = releases[attempt['unit_id']]
        # Access rules can prevent transport entirely, even if the slot also
        # failed a higher-priority timing check. Count skips independently.
        if outcome == 'access_restricted':
            restricted[attempt['route']] += 1
        start_delay = (started-timestamp(attempt['scheduled_at'])).total_seconds()
        if not 0 <= start_delay <= 10:
            reason = 'missed_slot_started_early_or_late'
        elif not _timing_verified(completed - started, duration):
            reason = 'timing_unverified'
        elif outcome != 'response':
            reason = outcome
        elif record['received_url'] != attempt['url']:
            reason = 'unexpected_route'
        elif 300 <= status < 400:
            reason = 'redirect'
        elif status != 200:
            reason = 'http_error'
        elif body_hash is None or review is None:
            reason = 'identity_unreviewed'
        elif (review['family'] != unit['family'] or review['reference_month'] != unit['reference_month']
              or timestamp(review['scheduled_at']) != release):
            reason = 'identity_rejected'
        elif completed < release:
            reason = 'premature_matching_document'
        else:
            reason = 'valid_matching'
            valid[(attempt['unit_id'], attempt['route'])].append((completed, body_hash))
        records[key] = reason
    for path, expected in verified_bodies.items():
        if body_digest(path) != expected or path.parent.is_symlink():
            raise ValueError('body_changed_during_audit')
    by_route, units = {}, []
    for route in ROUTES:
        counts = Counter(records.get(a['attempt_id'], 'missing') for a in attempts.values() if a['route']==route)
        availability = {}
        for deadline in DEADLINES:
            observed = sum(any((completed-release).total_seconds() <= deadline for completed, _ in valid[(unit_id, route)])
                           for unit_id, (_, release) in releases.items())
            availability[str(deadline)] = {'available': observed, 'denominator': 8}
        recorded = 64-counts['missing']
        by_route[route] = {'planned': 64, 'recorded_slots': recorded,
                           'attempted': recorded-restricted[route], 'restricted_skips': restricted[route],
                           'unrecorded_slots': counts['missing'], 'outcomes': dict(counts),
                           'availability_by_deadline_seconds': availability}
    for unit_id, (unit, release) in releases.items():
        row = {'unit_id': unit_id, 'scheduled_at': release.isoformat(), 'schedule_change': changes.get(unit_id)}
        for route in ROUTES:
            seen = sorted(valid[(unit_id, route)])
            delay = (seen[0][0]-release).total_seconds() if seen else None
            row[route] = {'first_matching_delay_seconds': delay,
                          'distinct_matching_bodies': len({sha for _, sha in seen}),
                          'candidate_body_changes': sum(a[1] != b[1] for a, b in zip(seen, seen[1:])),
                          'confirmed_value_revisions': None}
        row['route_disagreement_by_deadline_seconds'] = [deadline for deadline in DEADLINES
            if (row['archive']['first_matching_delay_seconds'] is not None and row['archive']['first_matching_delay_seconds'] <= deadline)
            != (row['rolling']['first_matching_delay_seconds'] is not None and row['rolling']['first_matching_delay_seconds'] <= deadline)]
        units.append(row)
    return {'status': 'availability_accounted', 'schema': 'release_availability_v1.1', 'as_of': as_of,
            'roster_sha256': plan['roster_sha256'], 'protocol_sha256': plan['protocol_sha256'],
            'code_sha256': plan['code_sha256'], 'planned_attempts': 128,
            'release_time_clusters': plan['release_time_clusters'], 'routes': by_route, 'units': units,
            'schedule_changed_units': len(changes),
            'limits': 'Offline local evidence only; missing and changed-schedule units retain the original denominator. Identity reviews and clocks are supplied assertions, not authenticated source facts. Matching receipt time is retrospective document availability, not numeric review or decision time. Polling delays are local upper bounds, not publisher latency. Body changes are not confirmed value revisions. No acquisition, strategy, model or trading activation.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--roster', type=Path, required=True)
    parser.add_argument('--receipts', type=Path, required=True)
    parser.add_argument('--as-of', required=True)
    args = parser.parse_args()
    try:
        if timestamp(args.as_of) > datetime.now(timezone.utc):
            raise ValueError('future_observation')
        roster, roster_hash = read_json(args.roster)
        receipts, receipt_hash = read_json(args.receipts, parse_float=Decimal)
        result = evaluate(roster, receipts, args.receipts.parent, args.as_of)
        if read_json(args.roster)[1] != roster_hash or read_json(args.receipts, parse_float=Decimal)[1] != receipt_hash:
            raise ValueError('inputs_changed')
        result.update(roster_file_sha256=roster_hash, receipts_file_sha256=receipt_hash)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, InvalidOperation):
        print(json.dumps({'status':'review_required', 'issues':['invalid_release_availability_evidence']}))
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
