"""Exercise the inactive release journal with synthetic clocks and bodies only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json

import pytest

from cash_cow.packet_research.release_availability import evaluate
from cash_cow.packet_research.release_journal import capture, snapshot
from test_release_plan import roster_fixture


AS_OF = '2026-04-01T00:00:00Z'
SLOT = datetime(2026, 2, 10, 13, 30, tzinfo=timezone.utc)
KEY = 'cpi_2026-01:archive:'
BODY = b'SYNTHETIC_PRIVATE_EDITION'


def collect(root, offset=0, *, delay=0, duration=1, wall=1, body=BODY, status=200,
            error=None, restricted=False, calls=None, before=0):
    base = SLOT+timedelta(seconds=offset)
    times = iter((before, before, delay, delay+wall))
    ticks = iter((0, duration))

    def transport(url, **kwargs):
        assert kwargs == dict(timeout=10, max_bytes=5_000_000, allow_redirects=False)
        assert url == 'https://www.bls.gov/news.release/archives/cpi_02102026.htm'
        if calls is not None:
            calls.append(url)
        if error:
            raise error
        return status, url, body

    return capture(root, roster_fixture(), KEY+str(offset),
                   clock=lambda: (base+timedelta(seconds=next(times))).isoformat(),
                   monotonic=lambda: next(ticks), transport=transport, restricted=restricted)


def results(root, review_month=None):
    manifest, gaps = snapshot(root, roster_fixture(), AS_OF)
    directory = root/manifest['roster_sha256']
    if review_month:
        for row in manifest['records']:
            row['identity_review'] = dict(family='cpi', reference_month=review_month,
                                          scheduled_at=SLOT.isoformat(), reviewed_at=AS_OF)
    audit = evaluate(roster_fixture(), manifest, directory, AS_OF)
    return audit['routes']['archive'], gaps


def test_reviews_are_separate_and_completion_determines_availability(tmp_path):
    collect(tmp_path, 60)
    collect(tmp_path, 300)
    collect(tmp_path, 900, body=b'updated')
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    assert len(list(tmp_path.rglob('*.bin'))) == 2
    assert all(p.stat().st_mode & 0o077 == 0 for p in before)
    assert all(BODY not in raw for p, raw in before.items() if p.suffix != '.bin')
    assert results(tmp_path)[0]['outcomes'] == {'identity_unreviewed': 3, 'missing': 61}
    assert results(tmp_path, '2025-12')[0]['outcomes']['identity_rejected'] == 3
    deadlines = results(tmp_path, '2026-01')[0]['availability_by_deadline_seconds']
    assert deadlines['60'] == {'available': 0, 'denominator': 8}
    assert deadlines['300'] == {'available': 1, 'denominator': 8}
    assert before == {p: p.read_bytes() for p in before}


@pytest.mark.parametrize('kwargs,reason', [
    ({'status': 302}, 'redirect'), ({'status': 429}, 'http_error'),
    ({'body': b''}, 'identity_unreviewed'), ({'body': b'x'*5_000_001}, 'oversized_body'),
    ({'error': TimeoutError('PRIVATE')}, 'timeout'),
    ({'error': OSError('PRIVATE')}, 'network_error'),
    ({'wall': -1}, 'timing_unverified'), ({'wall': 2.01}, 'timing_unverified'),
    ({'wall': 11, 'duration': 11}, 'timing_unverified'),
    ({'delay': 10, 'wall': 2}, 'identity_unreviewed'), ({'restricted': True}, 'access_restricted'),
])
def test_errors_delays_and_clock_discontinuity_do_not_count(tmp_path, kwargs, reason):
    calls = []
    receipt = collect(tmp_path, calls=calls, **kwargs)
    assert len(calls) == (0 if kwargs.get('restricted') else 1)
    assert 'PRIVATE' not in json.dumps(receipt)
    route, _ = results(tmp_path)
    assert route['attempted'] == len(calls)
    assert route['outcomes'] == {'missing': 63, reason: 1}
    with pytest.raises(ValueError, match='already_reserved'):
        collect(tmp_path, calls=calls)
    assert len(calls) <= 1


def test_recheck_after_claim_keeps_late_slot_missing_without_transport(tmp_path):
    calls = []
    with pytest.raises(ValueError, match='not_due'):
        collect(tmp_path, before=-1, calls=calls)
    assert not list(tmp_path.iterdir())
    collect(tmp_path, delay=10.001, calls=calls)
    route, gaps = results(tmp_path)
    assert not calls and gaps['missed'] == [KEY+'0']
    assert route['outcomes'] == {'missing': 64}


def test_interrupted_claim_cannot_be_retried(tmp_path):
    calls = []
    with pytest.raises(KeyboardInterrupt):
        collect(tmp_path, error=KeyboardInterrupt(), calls=calls)
    with pytest.raises(ValueError, match='already_reserved'):
        collect(tmp_path, calls=calls)
    route, gaps = results(tmp_path)
    assert len(calls) == 1 and route['attempted'] == 0
    assert gaps['interrupted'] == [KEY+'0']


def test_concurrent_workers_share_one_durable_claim(tmp_path):
    calls = []

    def worker(_):
        try:
            return collect(tmp_path, calls=calls)['record']['outcome']
        except ValueError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(worker, range(4)))
    assert responses.count('response') == len(calls) == 1
    assert responses.count('attempt_already_reserved') == 3


def test_body_corruption_does_not_get_repaired_by_a_later_attempt(tmp_path):
    collect(tmp_path)
    path = next(tmp_path.rglob(hashlib.sha256(BODY).hexdigest()+'.bin'))
    path.write_bytes(b'corrupt')
    with pytest.raises(ValueError, match='body_collision'):
        collect(tmp_path, 60)
    with pytest.raises(ValueError, match='body_evidence_mismatch'):
        results(tmp_path)
    assert path.read_bytes() == b'corrupt'


def test_private_directory_and_journal_identity_required(tmp_path):
    tmp_path.chmod(0o755)
    with pytest.raises(ValueError, match='private_directory'):
        collect(tmp_path)
    tmp_path.chmod(0o700)
    collect(tmp_path)
    path = next(tmp_path.rglob('*.claim'))
    path.write_text('{}')
    with pytest.raises(ValueError, match='claim_mismatch'):
        results(tmp_path)


def test_changed_clock_evidence_or_future_receipt_requires_review(tmp_path):
    collect(tmp_path)
    with pytest.raises(ValueError, match='invalid_journal_record'):
        snapshot(tmp_path, roster_fixture(), SLOT.isoformat())
    path = next(tmp_path.rglob('*.json'))
    record = json.loads(path.read_text())
    record['record']['monotonic_seconds'] = 0
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match='clock_evidence'):
        results(tmp_path)


def test_transport_that_follows_a_redirect_cannot_record_a_success(tmp_path):
    def wrong_url(*args, **kwargs):
        return 200, 'https://example.invalid/PRIVATE', b'PRIVATE'

    with pytest.raises(ValueError, match='transport_contract_violation'):
        capture(tmp_path, roster_fixture(), KEY+'0', clock=SLOT.isoformat,
                monotonic=lambda: 0, transport=wrong_url)
    assert results(tmp_path)[1]['interrupted'] == [KEY+'0']
    assert all(b'PRIVATE' not in p.read_bytes() for p in tmp_path.rglob('*') if p.is_file())
