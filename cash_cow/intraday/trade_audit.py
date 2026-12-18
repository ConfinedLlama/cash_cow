"""Offline audit of bounded historical SPY trade probes, not gap exemptions."""
import argparse
from collections import Counter
import hashlib
import json
import math
import os
import re
import stat
from datetime import datetime
from pathlib import Path

import pandas as pd

from .input_audit import _unique_fields

# pandas can silently discard digits beyond nanoseconds, moving a request
# boundary or a trade onto the wrong side of an inclusive start.
_TIMESTAMP = re.compile(
    r'[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}'
    r'(?::[0-9]{2}(?:\.[0-9]{1,9})?)?(?:Z|[+-](?:[01][0-9]|2[0-3]):?[0-5][0-9])'
)


def _instant(value):
    if not isinstance(value, datetime) and (not isinstance(value, str) or not _TIMESTAMP.fullmatch(value)):
        raise ValueError('Invalid probe timestamp')
    at = pd.Timestamp(value)
    if pd.isna(at) or at.tz is None:
        raise ValueError('Probe timestamp requires a timezone')
    return at


def _interval(start, end):
    start, end = _instant(start), _instant(end)
    if (not pd.Timestamp('2016-01-01', tz='UTC') <= start < end
            or end > pd.Timestamp('2025-01-01', tz='UTC')
            or end-start > pd.Timedelta(hours=1)):
        raise ValueError('Outside bounded historical probe interval')
    return start, end


def summarize_response(body, start, end):
    """Empty successful responses mean no returned records, not no trading."""
    start, end = _interval(start, end)
    token = body['next_page_token']
    if token is not None and (not isinstance(token, str) or not token):
        raise ValueError('Invalid pagination evidence')
    trades = body['trades']
    if trades is None:
        trades = {}
    if not isinstance(trades, dict) or not trades.keys() <= {'SPY'}:
        raise ValueError('Unexpected trade symbols')
    rows = trades.get('SPY', [])
    if not isinstance(rows, list):
        raise ValueError('Invalid trade records')
    previous = None
    metadata_groups = Counter()
    for row in rows:
        at = _instant(row['t'])
        if not start <= at < end or (previous is not None and at < previous):
            raise ValueError('Trade timestamp outside interval or unordered')
        for field in ('p', 's'):
            value = row[field]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError('Invalid trade price or size')
        conditions = row.get('c')
        if conditions is not None:
            if (not isinstance(conditions, list) or not conditions
                    or any(not isinstance(code, str) or len(code) != 1
                           or not 32 <= ord(code) <= 126 for code in conditions)):
                raise ValueError('Invalid trade condition metadata')
            conditions = tuple(sorted(set(conditions)))
        tape = row.get('z')
        if tape is not None and (not isinstance(tape, str) or tape not in {'A', 'B', 'C', 'O'}):
            raise ValueError('Invalid trade tape metadata')
        metadata_groups[(tape, conditions)] += 1
        previous = at
    return {'returned_records': len(rows), 'pagination_complete': token is None,
            'status': 'partial_response' if token is not None else
                      'records_returned' if rows else 'no_records_returned',
            'metadata_groups': [
                {'tape': tape, 'conditions': list(conditions) if conditions is not None else None,
                 'returned_records': count}
                for (tape, conditions), count in sorted(
                    metadata_groups.items(), key=lambda item: (item[0][0] or '', item[0][1] or ()))],
            'records_missing_conditions': sum(count for (_, conditions), count in metadata_groups.items()
                                              if conditions is None),
            'records_missing_tape': sum(count for (tape, _), count in metadata_groups.items()
                                        if tape is None)}


def read_evidence(path, seen=None):
    """Read regular, distinct source files without following a final symlink."""
    def opener(name, flags):
        return os.open(name, flags | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))

    if path.is_symlink() or not path.is_file():
        raise ValueError('Invalid probe source file')
    with open(path, 'rb', opener=opener) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError('Invalid probe source file')
        if seen is not None:
            identity = info.st_dev, info.st_ino
            if identity in seen:
                raise ValueError('Duplicate probe source file')
            seen.add(identity)
        return stream.read()


def audit_snapshot(manifest_path, now=None):
    """Verify private response hashes and request metadata without networking."""
    manifest_path = Path(manifest_path)
    now = pd.Timestamp.now(tz='UTC') if now is None else _instant(now)
    identities = set()
    manifest_raw = read_evidence(manifest_path, identities)
    manifest_hash = hashlib.sha256(manifest_raw).hexdigest()
    manifest = json.loads(manifest_raw, object_pairs_hook=_unique_fields)
    if (manifest['endpoint'] != 'https://data.alpaca.markets/v2/stocks/trades'
            or manifest['symbol'] != 'SPY' or manifest['feed'] != 'sip'):
        raise ValueError('Unrecognized historical probe source')
    # Check the entire request set before opening even the first response.
    probes = manifest['probes']
    if not isinstance(probes, list) or not probes:
        raise ValueError('No probe evidence')
    seen = set()
    for probe in probes:
        name = probe['response_file']
        if (not isinstance(name, str) or '\x00' in name or name in ('', '..', manifest_path.name)
                or Path(name).name != name or name in seen):
            raise ValueError('Invalid or duplicate response file')
        seen.add(name)
        if type(probe['http_status']) is not int or probe['http_status'] != 200:
            raise ValueError('Probe response was not successful')
        _, end = _interval(probe['start'], probe['end_exclusive'])
        if not end <= _instant(probe['observed_at']) <= now:
            raise ValueError('Invalid observation timestamp')
        if not re.fullmatch('[0-9a-f]{64}', probe['response_sha256']):
            raise ValueError('Invalid probe response hash')

    results, response_hashes = [], {}
    for probe in probes:
        path = manifest_path.parent/probe['response_file']
        response_raw = read_evidence(path, identities)
        digest = hashlib.sha256(response_raw).hexdigest()
        if digest != probe['response_sha256']:
            raise ValueError('Probe response hash mismatch')
        response_hashes[path] = digest
        body = json.loads(response_raw, object_pairs_hook=_unique_fields)
        summary = summarize_response(body, probe['start'], probe['end_exclusive'])
        results.append({'start': probe['start'], 'end_exclusive': probe['end_exclusive'],
                        'response_sha256': probe['response_sha256'], **summary})
    identities = set()
    for path, digest in {manifest_path: manifest_hash, **response_hashes}.items():
        if hashlib.sha256(read_evidence(path, identities)).hexdigest() != digest:
            raise ValueError('Probe evidence changed during audit')
    return {'audit_version': '1.3', 'manifest_sha256': manifest_hash, 'probes': results,
            'limits': 'Returned records from one provider only. Empty responses do not prove a halt '
                      'or absence of trading. Partial responses are lower bounds. No OHLC reconstruction, '
                      'bar eligibility classification, source repair or permission to run a strategy. '
                      'Metadata groups count returned records, not distinct trades or eligible closing prices; '
                      'missing metadata stays unknown. Condition labels are vendor data, not instructions. '
                      'Parsed bytes match recorded hashes; final checks are not an atomic filesystem snapshot.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    args = parser.parse_args()
    try:
        result = audit_snapshot(args.manifest)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        # Parser exceptions can embed private payload values or local paths.
        print(json.dumps({'status': 'review_required',
                          'issues': ['invalid_or_unreadable_probe_evidence']}))
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return 2 if any(not row['pagination_complete'] for row in result['probes']) else 0


if __name__ == '__main__':
    raise SystemExit(main())
