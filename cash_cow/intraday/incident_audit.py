"""Join historical missing minutes to reported dissemination incidents offline."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

import pandas as pd

from cash_cow.data import ROOT, sha256
from cash_cow.evidence_json import decode_object
from .data import NY
from .evidence_clock import instant
from .halt_audit import _intervals
from .input_audit import audit_cache


START = pd.Timestamp('2016-01-01', tz='UTC')
END = pd.Timestamp('2025-01-01', tz='UTC')
CATEGORIES = ('reported_unavailability_full_minute', 'reported_unavailability_partial_minute',
              'intermittent_incident_context', 'unknown_end_same_session_context',
              'no_recorded_incident_context')


def _timestamp(value):
    return instant(value).tz_convert('UTC')


def compare_incidents(gaps, reference, now=None):
    """Report temporal alignment only, preserving unknown ends and all gaps."""
    now = pd.Timestamp.now(tz='UTC') if now is None else _timestamp(now)
    if type(reference['schema_version']) is not int or reference['schema_version'] != 1:
        raise ValueError('Invalid incident reference version')
    incidents = reference['incidents']
    if not isinstance(incidents, list) or not incidents:
        raise ValueError('No incident references')
    ranges = _intervals(gaps, minute_grid=True)
    minutes = pd.DatetimeIndex([], tz='UTC')
    for start, end in ranges:
        if not START <= start < end <= END:
            raise ValueError('Gap outside historical diagnostic interval')
        minutes = minutes.append(pd.date_range(start, end, freq='min', inclusive='left'))
    ends = minutes+pd.Timedelta(minutes=1)
    # Smaller ranks win, so overlapping notices cannot inflate unique minutes.
    ranks = pd.Series(len(CATEGORIES)-1, index=minutes)
    rows, identifiers = [], set()
    for item in incidents:
        identity = item['id']
        if not isinstance(identity, str) or not re.fullmatch('[a-z0-9_]{1,80}', identity) or identity in identifiers:
            raise ValueError('Invalid or duplicate incident identity')
        identifiers.add(identity)
        kind = item['kind']
        if kind not in ('reported_unavailability', 'intermittent_disruption'):
            raise ValueError('Invalid incident kind')
        affected = item['affected_data']
        if (not isinstance(affected, list) or not affected or
                any(value not in ('trades', 'quotes') for value in affected) or
                len(set(affected)) != len(affected) or 'trades' not in affected):
            raise ValueError('Reference must explicitly concern trade dissemination')
        scope = item['symbol_scope']
        if (scope not in ('all_cta_symbols', 'SPY', 'network_context_only') or
                (kind == 'reported_unavailability' and scope == 'network_context_only')):
            raise ValueError('Invalid incident symbol scope')
        start = _timestamp(item['start'])
        end = None if item['end_exclusive'] is None else _timestamp(item['end_exclusive'])
        if not START <= start < END or (end is not None and not start < end <= END):
            raise ValueError('Incident outside historical diagnostic interval')
        if item['bounds_precision'] not in ('reported_exact', 'reported_approximate'):
            raise ValueError('Invalid incident precision')
        source = item['source']
        published, observed = _timestamp(source['published_at']), _timestamp(source['first_observed_at'])
        # An earlier bulletin may be updated. The observed source version
        # cannot establish a future endpoint as a completed incident.
        if end is not None and end > observed:
            raise ValueError('Incident end follows source observation')
        url = urlsplit(source['url'])
        if (not start <= published <= observed <= now or url.scheme != 'https' or not url.netloc
                or url.username is not None or url.password is not None
                or not isinstance(source['response_sha256'], str)
                or not re.fullmatch('[0-9a-f]{64}', source['response_sha256'])):
            raise ValueError('Invalid incident source metadata')
        full = (minutes >= start) & (ends <= end) if end is not None else minutes.isna()
        overlap = (ends > start) & (minutes < end) if end is not None else minutes.isna()
        unknown = ((minutes.tz_convert(NY).normalize() == start.tz_convert(NY).normalize())
                   & (ends > start)) if end is None else minutes.isna()
        if end is None:
            ranks.loc[unknown] = ranks.loc[unknown].clip(upper=3)
        elif kind == 'intermittent_disruption':
            ranks.loc[overlap] = ranks.loc[overlap].clip(upper=2)
        else:
            ranks.loc[full] = 0
            ranks.loc[overlap & ~full] = ranks.loc[overlap & ~full].clip(upper=1)
        rows.append({'id': identity, 'kind': kind, 'start': start.isoformat(),
                     'affected_data': affected, 'symbol_scope': scope,
                     'end_exclusive': None if end is None else end.isoformat(),
                     'bounds_precision': item['bounds_precision'],
                     'fully_overlapping_missing_minutes': int(full.sum()),
                     'partially_overlapping_missing_minutes': int((overlap & ~full).sum()),
                     'same_session_after_start_minutes_when_end_unknown': int(unknown.sum()),
                     'source': {key: source[key] for key in
                                ('url', 'published_at', 'first_observed_at', 'response_sha256')}})
    return {'missing_minutes': len(minutes),
            'unique_minute_categories': {label: int((ranks == rank).sum())
                                         for rank, label in enumerate(CATEGORIES)},
            'incidents': rows,
            'limits': 'Temporal context only, not proof of causation, continuous disruption, a trading halt '
                      'or absence of executions. Approximate bounds remain approximate. Unknown ends '
                      'give same-session context only and never establish full containment. Overlapping '
                      'references count each missing minute once in aggregate. No price repair, '
                      'validation exemption, strategy evaluation or historical decision input.'}


def audit(reference_path, root=ROOT, now=None):
    reference_path = Path(reference_path)
    raw = reference_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    baseline = audit_cache(root)
    result = compare_incidents(baseline['missing_intervals'], decode_object(raw), now)
    bindings = {**baseline['source_sha256'], **baseline['manifest_sha256']}
    if (sha256(reference_path) != digest or
            any(sha256(root/path) != expected for path, expected in bindings.items())):
        raise ValueError('Incident evidence changed during audit')
    return {'audit_version': '1.0', 'status': baseline['status'],
            'unchanged_input_issues': baseline['issues'], 'input_source_sha256': baseline['source_sha256'],
            'input_manifest_sha256': baseline['manifest_sha256'], 'incident_reference_sha256': digest,
            **result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    args = parser.parse_args()
    try:
        result = audit(args.reference)
        rendered = json.dumps(result, indent=2, allow_nan=False)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, EOFError, RecursionError):
        print(json.dumps({'status': 'review_required', 'issues': ['invalid_or_unreadable_incident_evidence']}))
        return 2
    print(rendered)
    return 2 if result['unchanged_input_issues'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
