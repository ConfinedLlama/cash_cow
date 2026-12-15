"""Boundary checks for the inactive pilot with synthetic local receipts."""
import json

import pytest

from cash_cow.packet_research.release_journal import capture, snapshot
from cash_cow.packet_research.release_plan import timestamp
from test_release_availability import AS_OF, cli, fixture, receipt
from test_release_journal import KEY, SLOT
from test_release_plan import roster_fixture, run_cli
import test_release_schedule as schedule


def test_schedule_checker_rejects_imprecise_observation_cutoff(tmp_path):
    roster, pages = schedule.fixture()
    args = schedule.files(tmp_path, roster, pages)
    args[args.index('--as-of') + 1] = '2026-04-01T00:00:00.0000001Z'
    schedule.assert_rejected(schedule.run_cli(args))


def test_review_after_freeze_cannot_be_truncated_back_to_freeze(tmp_path):
    roster = roster_fixture()
    roster['schedule_sources'][0]['reviewed_at'] = '2026-01-01T01:00:00.0000001Z'
    result = run_cli(tmp_path, roster)
    assert result.returncode == 2 and not result.stderr
    assert json.loads(result.stdout) == {'status': 'review_required', 'issues': ['invalid_release_roster']}


@pytest.mark.parametrize('field', ['completed_at', 'started_at', 'reviewed_at', 'scheduled_at'])
def test_unrepresentable_receipt_clocks_fail_without_availability_credit(tmp_path, field):
    roster, records = fixture(tmp_path)
    record = receipt(tmp_path, roster, KEY + '60', delay=0)
    record['monotonic_seconds'] = 1e-7
    target = record if field in record else record['identity_review']
    target[field] = target[field].replace('+00:00', '.0000001+00:00')
    records['records'] = [record]
    result = cli(tmp_path, roster, records)
    assert result.returncode == 2 and not result.stderr
    assert json.loads(result.stdout) == {
        'status': 'review_required', 'issues': ['invalid_release_availability_evidence'],
    }


@pytest.mark.parametrize('fraction,credit', [('000000000', 1), ('000001000', 0)])
def test_exact_deadline_and_one_microsecond_late_remain_distinct(tmp_path, fraction, credit):
    roster, records = fixture(tmp_path)
    record = receipt(tmp_path, roster, KEY + '60', delay=0)
    record['completed_at'] = f'2026-02-10T08:31:00.{fraction}-05:00'
    record['monotonic_seconds'] = float('0.' + fraction)
    records['records'] = [record]
    result = cli(tmp_path, roster, records)
    assert result.returncode == 0, result.stderr
    deadlines = json.loads(result.stdout)['routes']['archive']['availability_by_deadline_seconds']
    assert deadlines['60'] == {'available': credit, 'denominator': 8}
    assert deadlines['300'] == {'available': 1, 'denominator': 8}


@pytest.mark.parametrize('phase', ['start', 'completion'])
def test_journal_preserves_interrupted_claim_on_inexact_clock(tmp_path, phase):
    before = SLOT.isoformat()
    late = '2026-02-10T13:30:10.0000001Z'
    times = iter([before, before, late if phase == 'start' else before, late])
    calls = []

    def transport(url, **kwargs):
        calls.append(url)
        return 200, url, b'SYNTHETIC'

    roster = roster_fixture()
    with pytest.raises(ValueError, match='inexact_release_clock'):
        capture(tmp_path, roster, KEY + '0', clock=lambda: next(times),
                monotonic=lambda: 0., transport=transport)
    manifest, gaps = snapshot(tmp_path, roster, AS_OF)
    assert not manifest['records']
    assert gaps == {'interrupted': [KEY + '0'], 'missed': []}
    with pytest.raises(ValueError, match='already_reserved'):
        capture(tmp_path, roster, KEY + '0', clock=lambda: before,
                monotonic=lambda: 0., transport=transport)
    assert len(calls) == (0 if phase == 'start' else 1)


@pytest.mark.parametrize('value', [
    '2026-01-01T01:00:00,123456789Z',
    '2026-01-01T01:00:00+00:00:00.1',
    '2026-01-01T01:00:00+00:60',
    '2026-01-01T01:00:00',
])
def test_ambiguous_clock_or_offset_rejected(value):
    with pytest.raises(ValueError):
        timestamp(value)
