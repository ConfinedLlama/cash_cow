"""Offline roster checks for the inactive release-availability pilot.

This validates local assertions, not schedule authorship or activation permission.
It never fetches a document or starts a collector.
"""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from .history import digest

FAMILIES = ('cpi', 'empsit', 'ppi', 'realer')
ROUTES = ('archive', 'rolling')
OFFSETS = (-60, 0, 60, 300, 900, 3600, 86400, 172800)
DEADLINES = (60, 300, 900, 3600, 86400, 172800)
NY = ZoneInfo('America/New_York')
LIMITS = ('Local roster assertions only; manual review must establish the next two '
          'editions and schedule accuracy. No collection, activation or trading permission.')


def timestamp(value):
    """Read a release clock without truncating an instant across a deadline."""
    # datetime.fromisoformat discards fractional digits beyond microseconds.
    # Longer fractions are safe only when those extra digits are all zero.
    if not isinstance(value, str) or not re.fullmatch(
        r'[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}'
        r'(?::[0-9]{2}(?:[.,][0-9]{1,6}0*)?)?(?:Z|[+-][0-9]{2}:?[0-5][0-9])',
        value,
    ):
        raise ValueError('invalid_or_inexact_release_clock')
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def fields(value, expected):
    if not isinstance(value, dict) or set(value) != set(expected.split()):
        raise ValueError('invalid_fields')


def sha256(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('invalid_digest')
    return value


def month_number(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}', value):
        raise ValueError('invalid_month')
    parsed = datetime.strptime(value, '%Y-%m')
    return parsed.year * 12 + parsed.month


def validate_roster(roster, as_of):
    fields(roster, 'schema protocol_id protocol_sha256 code_sha256 frozen_at prospective_start schedule_sources units')
    if roster['schema'] != 'release_roster_v1' or roster['protocol_id'] != 'release_capture_protocol_v1':
        raise ValueError('unsupported_protocol')
    sha256(roster['protocol_sha256'])
    sha256(roster['code_sha256'])
    cutoff, frozen, start = map(timestamp, (as_of, roster['frozen_at'], roster['prospective_start']))
    if not frozen <= cutoff or not frozen < start:
        raise ValueError('invalid_freeze_time')
    sources = roster['schedule_sources']
    if not isinstance(sources, list) or not 1 <= len(sources) <= 2:
        raise ValueError('invalid_schedule_sources')
    source_by_month = {}
    for source in sources:
        fields(source, 'month url sha256 received_at reviewed_at')
        month_number(source['month'])
        sha256(source['sha256'])
        year, month = source['month'].split('-')
        if source['url'] != f'https://www.bls.gov/schedule/{year}/{month}_sched_list.htm':
            raise ValueError('invalid_schedule_url')
        if not timestamp(source['received_at']) <= timestamp(source['reviewed_at']) <= frozen:
            raise ValueError('unreviewed_schedule_at_freeze')
        if source['month'] in source_by_month:
            raise ValueError('duplicate_schedule_month')
        source_by_month[source['month']] = source
    units = roster['units']
    if not isinstance(units, list) or len(units) != 8:
        raise ValueError('eight_units_required')
    families, used_months, unit_ids, releases = {}, set(), set(), []
    for unit in units:
        fields(unit, 'family reference_month scheduled_at eastern_at archive_url rolling_url schedule_sha256')
        family = unit['family']
        if not isinstance(family, str) or family not in FAMILIES:
            raise ValueError('invalid_family')
        period = month_number(unit['reference_month'])
        scheduled, eastern = timestamp(unit['scheduled_at']), timestamp(unit['eastern_at'])
        local = scheduled.astimezone(NY)
        if (scheduled.utcoffset() != timedelta(0) or eastern != scheduled
                or eastern.isoformat() != local.isoformat() or scheduled.microsecond
                or not frozen < scheduled - timedelta(seconds=60) or not start <= scheduled - timedelta(seconds=60)):
            raise ValueError('invalid_release_timing')
        release_month = local.strftime('%Y-%m')
        source = source_by_month.get(release_month)
        if source is None or unit['schedule_sha256'] != source['sha256']:
            raise ValueError('missing_schedule_reference')
        date_suffix = local.strftime('%m%d%Y')
        if (unit['archive_url'] != f'https://www.bls.gov/news.release/archives/{family}_{date_suffix}.htm'
                or unit['rolling_url'] != f'https://www.bls.gov/news.release/{family}.nr0.htm'):
            raise ValueError('invalid_release_route')
        # A reference period cannot include months not yet completed at publication.
        if period >= month_number(release_month):
            raise ValueError('future_reference_month')
        unit_id = f'{family}_{unit["reference_month"]}'
        if unit_id in unit_ids:
            raise ValueError('duplicate_unit')
        unit_ids.add(unit_id)
        used_months.add(release_month)
        families.setdefault(family, []).append((period, scheduled))
        releases.append((unit_id, unit, scheduled))
    if set(families) != set(FAMILIES) or used_months != set(source_by_month):
        raise ValueError('incomplete_or_unused_schedule')
    for editions in families.values():
        editions.sort()
        if len(editions) != 2 or editions[1][0] != editions[0][0] + 1 or editions[1][1] <= editions[0][1]:
            raise ValueError('two_ordered_consecutive_editions_required')
    return sorted(releases, key=lambda row: (row[2], row[0]))


def build_plan(roster, as_of):
    releases = validate_roster(roster, as_of)
    attempts = []
    for unit_id, unit, scheduled in releases:
        for route in ROUTES:
            for offset in OFFSETS:
                attempts.append({'attempt_id': f'{unit_id}:{route}:{offset}',
                                 'unit_id': unit_id, 'route': route, 'offset_seconds': offset,
                                 'scheduled_at': (scheduled + timedelta(seconds=offset)).isoformat(),
                                 'url': unit[f'{route}_url']})
    clusters = Counter(scheduled.isoformat() for _, _, scheduled in releases)
    return {'status': 'roster_checks_passed', 'schema': 'release_plan_v1',
            'roster_sha256': digest(roster), 'protocol_sha256': roster['protocol_sha256'],
            'code_sha256': roster['code_sha256'], 'units': 8, 'planned_attempts': 128,
            'release_time_clusters': dict(sorted(clusters.items())),
            'schedule_recheck_requests': 2 * len(roster['schedule_sources']),
            'attempts': attempts, 'limits': LIMITS}


def read_json(path, *, parse_float=float):
    if path.is_symlink():
        raise ValueError('symlink_input')
    with path.open('rb') as stream:
        raw = stream.read(5_000_001)
    if len(raw) > 5_000_000:
        raise ValueError('oversized_input')
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate_json_key')
            result[key] = value
        return result
    value = json.loads(raw, object_pairs_hook=unique_pairs, parse_float=parse_float)
    return value, hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--roster', type=Path, required=True)
    parser.add_argument('--as-of', required=True)
    args = parser.parse_args()
    try:
        if timestamp(args.as_of) > datetime.now(timezone.utc):
            raise ValueError('future_observation')
        roster, source_hash = read_json(args.roster)
        result = build_plan(roster, args.as_of)
        if read_json(args.roster)[1] != source_hash:
            raise ValueError('roster_changed')
        result['roster_file_sha256'] = source_hash
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        print(json.dumps({'status': 'review_required', 'issues': ['invalid_release_roster']}))
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
