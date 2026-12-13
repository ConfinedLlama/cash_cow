"""Private single-attempt journal for synthetic release capture rehearsals.

No default transport, scheduler, network client or automatic identity review.
"""
from datetime import timezone
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile

from cash_cow.paper.client import timestamp
from .release_plan import build_plan, read_json


LIMIT = 5_000_000


def _sync(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _private(directory, create=False):
    if create:
        try:
            directory.mkdir(mode=0o700)
        except FileExistsError:
            pass
        else:
            _sync(directory.parent)
    if directory.is_symlink() or not directory.is_dir() or directory.stat().st_mode & 0o077:
        raise ValueError('private_directory_required')


def _publish(path, data, *, reuse=False):
    """Publish a fully written file without replacing a competing writer."""
    with tempfile.NamedTemporaryFile(dir=path.parent) as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
        try:
            os.link(stream.name, path)
        except FileExistsError:
            if not reuse:
                raise ValueError('attempt_already_reserved') from None
            if (path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077
                    or path.stat().st_size != len(data) or path.read_bytes() != data):
                raise ValueError('body_collision') from None
        _sync(path.parent)


def _encode(value):
    return json.dumps(value, sort_keys=True, allow_nan=False).encode()


def _key(attempt):
    return hashlib.sha256(attempt['attempt_id'].encode()).hexdigest()


def _request(attempt, transport):
    url = attempt['url']
    try:
        status, received, body = transport(url, timeout=10, max_bytes=LIMIT, allow_redirects=False)
    except TimeoutError:
        return 'timeout', None, None, b''
    except OSError:
        return 'network_error', None, None, b''
    if (type(status) is not int or not 100 <= status <= 599
            or type(body) is not bytes or type(received) is not str or received != url):
        raise ValueError('transport_contract_violation')
    if len(body) > LIMIT:
        return 'oversized_body', None, None, body
    return 'response', status, received, body


def capture(root, roster, attempt_id, *, clock, monotonic, transport, restricted=False):
    """Use injected UTC ISO and monotonic clocks, and an injected decoded response."""
    plan = build_plan(roster, clock())
    attempt = next((a for a in plan['attempts'] if a['attempt_id'] == attempt_id), None)
    if type(attempt_id) is not str or attempt is None or type(restricted) is not bool:
        raise ValueError('invalid_attempt')
    slot = timestamp(attempt['scheduled_at'])
    if timestamp(clock()) < slot:
        raise ValueError('slot_not_due')
    directory = Path(root)/plan['roster_sha256']
    _private(directory.parent)
    _private(directory, create=True)
    _private(directory/'bodies', create=True)
    key = _key(attempt)
    _publish(directory/f'{key}.claim', _encode(attempt))
    # Filesystem synchronization can itself consume the start allowance.
    started = timestamp(clock()).astimezone(timezone.utc)
    if not 0 <= (started-slot).total_seconds() <= 10:
        result = {'missed_at': started.isoformat(), 'record': None}
    else:
        begin = monotonic()
        if restricted:
            outcome, status, url, body = 'access_restricted', None, None, b''
        else:
            outcome, status, url, body = _request(attempt, transport)
        completed = timestamp(clock()).astimezone(timezone.utc)
        duration = monotonic() - begin
        if not math.isfinite(duration) or duration < 0:
            raise ValueError('invalid_monotonic_clock')
        digest = None
        if outcome == 'response' and body:
            digest = hashlib.sha256(body).hexdigest()
            _publish(directory/'bodies'/f'{digest}.bin', body, reuse=True)
        record = dict(attempt_id=attempt_id, started_at=started.isoformat(),
                      completed_at=completed.isoformat(), monotonic_seconds=duration,
                      outcome=outcome, http_status=status, received_url=url,
                      body_size=len(body), body_sha256=digest, identity_review=None)
        result = {'wall_minus_monotonic_seconds': (completed-started).total_seconds()-duration,
                  'record': record}
    _publish(directory/f'{key}.json', _encode(result))
    return result


def snapshot(root, roster, as_of):
    """Read a quiescent private journal. Missing and interrupted claims stay missing."""
    plan = build_plan(roster, as_of)
    directory = Path(root)/plan['roster_sha256']
    _private(directory.parent)
    _private(directory)
    _private(directory/'bodies')
    records, interruptions, missed = [], [], []
    for attempt in plan['attempts']:
        key = _key(attempt)
        claim, result = directory/f'{key}.claim', directory/f'{key}.json'
        if claim.is_symlink() or result.is_symlink():
            raise ValueError('symlink_record')
        if not claim.exists() and not result.exists():
            continue
        if not claim.exists() or read_json(claim)[0] != attempt:
            raise ValueError('claim_mismatch')
        if not result.exists():
            interruptions.append(attempt['attempt_id'])
            continue
        data = read_json(result)[0]
        record = data['record']
        if record is None:
            checked_at = timestamp(data['missed_at'])
            delay = (checked_at-timestamp(attempt['scheduled_at'])).total_seconds()
            if checked_at > timestamp(as_of) or 0 <= delay <= 10:
                raise ValueError('invalid_miss')
            missed.append(attempt['attempt_id'])
        elif (record['attempt_id'] != attempt['attempt_id'] or record['identity_review'] is not None
              or max(timestamp(record[k]) for k in ('started_at', 'completed_at')) > timestamp(as_of)):
            raise ValueError('invalid_journal_record')
        else:
            wall = (timestamp(record['completed_at'])-timestamp(record['started_at'])).total_seconds()
            if wall-record['monotonic_seconds'] != data['wall_minus_monotonic_seconds']:
                raise ValueError('inconsistent_clock_evidence')
            records.append(record)
    return {'schema': 'release_receipts_v1', 'roster_sha256': plan['roster_sha256'],
            'records': records, 'schedule_changes': []}, {'interrupted': interruptions, 'missed': missed}
