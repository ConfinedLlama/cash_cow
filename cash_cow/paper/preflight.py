"""Combined read-only operational checks. Does not submit, restart or clear state."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import stat
from typing import NamedTuple
from zoneinfo import ZoneInfo

from ..evidence_json import decode_object
from ..packet_research.clocks import provider_timestamp, timestamp
from . import broker_audit, decision_audit, health, readiness
from .ai import require_model_preflight
from .client import PaperClient
from .runner import validate_config

NY = ZoneInfo('America/New_York')


def _subscription_limit(config):
    ai = config['ai']
    limit = ai['daily_request_limit']
    if ai['backend'] != 'codex_subscription' or type(limit) is not int or not 1 <= limit <= 80:
        raise ValueError('invalid_subscription_limit')
    return limit


def _observed_at(item, now, started_at):
    """Require fresh evidence from this invocation, including both ends of a broker audit."""
    try:
        observed = timestamp(item['as_of'])
        earliest = now - timedelta(seconds=120)
        if started_at is not None:
            earliest = max(earliest, started_at)
        first = timestamp(item['started_at']) if 'started_at' in item else observed
        if earliest <= first <= observed <= now:
            return observed
    except (KeyError, TypeError, ValueError, OverflowError):
        pass
    return None


def local_allowance(decisions, config, now, *, started_at=None):
    """Local persisted request cap only; never claim provider subscription quota."""
    day = str(now.astimezone(NY).date())
    result = {'status': 'unverified', 'session_date': day, 'used': None,
              'limit': None, 'remaining': None}
    try:
        limit = _subscription_limit(config)
        if decisions['status'] != 'integrity_checks_passed' or decisions['errors'] != {}:
            return result
        observed = _observed_at(decisions, now, started_at)
        # A snapshot just before midnight cannot prove an empty next-day ledger.
        if observed is None or str(observed.astimezone(NY).date()) != day:
            return result
        counts = decisions['subscription_attempts'].get(day, {})
        if not isinstance(counts, dict) or not counts.keys() <= {'pending', 'failed', 'completed'}:
            return result
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in counts.values()):
            return result
        used = sum(counts.values())
        result.update(status='available' if used < limit else 'exhausted',
                      used=used, limit=limit, remaining=max(0, limit-used))
    except (KeyError, TypeError, ValueError, AttributeError):
        pass
    return result


def summarize(local, broker, telemetry, clock, model_matches, started_at, now, allowance, *, control_issues=()):
    """Fail closed on incomplete checks; retain prior session incidents separately."""
    issues, past = list(control_issues), []

    if not 0 <= (now-started_at).total_seconds() <= 30:
        issues.append('check_window_exceeded_30_seconds')
    if (local.get('status') != 'local_checks_passed' or local.get('issues') != []
            or _observed_at(local, now, started_at) is None):
        issues.append('service_or_power_requires_review')
    if (broker.get('status') != 'reconciliation_checks_passed' or broker.get('issues') != []
            or _observed_at(broker, now, started_at) is None):
        issues.append('broker_reconciliation_requires_review')
    if model_matches is not True:
        issues.append('frozen_model_preflight_not_verified')
    if allowance.get('status') != 'available' or allowance.get('session_date') != str(now.astimezone(NY).date()):
        issues.append('local_model_allowance_not_available')

    observed = _observed_at(telemetry, now, started_at)

    def current_age(field):
        age = telemetry.get(field)
        if observed is None or type(age) not in (int, float) or age < 0:
            return None
        try:
            adjusted = age + (now - observed).total_seconds()
        except OverflowError:
            return None
        return adjusted if math.isfinite(adjusted) else None

    heartbeat, news_age = current_age('heartbeat_age_seconds'), current_age('news_age_seconds')
    if heartbeat is None or heartbeat > 120:
        issues.append('heartbeat_not_fresh')
    if (news_age is None or news_age > 600 or telemetry.get('news_fresh') is not True
            or telemetry.get('news_coverage_gap_now') is not False):
        issues.append('news_not_fresh_or_coverage_gap')
    remaining = []
    today = str(now.astimezone(NY).date())
    raw_issues = telemetry.get('issues')
    expected_status = 'review_required' if raw_issues else 'no_local_issue_detected'
    if not isinstance(raw_issues, list) or telemetry.get('status') != expected_status:
        remaining.append('invalid_telemetry')
    else:
        for label in raw_issues:
            # Past blocked days remain visible; they must not permanently make
            # all later preflights fail. Exposure is independently reconciled.
            prefix = 'session_requires_coverage_review:'
            if isinstance(label, str) and label.startswith(prefix):
                day = label[len(prefix):]
                session = telemetry.get('sessions', {}).get(day, {})
                if (health.valid_day(day) and day < today and session.get('closed') is True
                        and session.get('unresolved_at_close') is False):
                    past.append(day)
                    continue
            remaining.append('current_telemetry_issue')
    if remaining:
        issues.append('telemetry_requires_review')
    market_open, next_open = None, None
    try:
        market_open = clock['is_open']
        broker_time, tail_ns = provider_timestamp(clock['timestamp'])
        limit = timedelta(seconds=30)
        # The broker can supply nanoseconds while the local clock is on a microsecond grid.
        if (not isinstance(market_open, bool)
                or not (now - limit, 0) <= (broker_time, tail_ns) <= (now + limit, 0)):
            raise ValueError()
        if not market_open:
            opened, closed = timestamp(clock['next_open']), timestamp(clock['next_close'])
            if not max(now, broker_time) < opened < closed:
                raise ValueError()
            next_open = opened.isoformat()
    except (ValueError, KeyError, TypeError, AttributeError):
        issues.append('broker_clock_not_verified')
        market_open, next_open = None, None
    return {'as_of': now.isoformat(),
            'status': 'attention_required' if issues else ('market_open_checks_passed' if market_open else 'market_closed_checks_passed'),
            'issues': sorted(set(issues)), 'market_open': market_open, 'next_regular_open': next_open,
            'past_incomplete_sessions': sorted(set(past)),
            'heartbeat_age_at_completion_seconds': heartbeat,
            'news_age_at_completion_seconds': news_age,
            'model_check': 'stored_fingerprint_only',
            'local_model_allowance': allowance,
            'limits': 'Sequential point-in-time checks, not permission to trade or a future uptime guarantee. '
                      'Local request slots are not provider subscription quota. No fresh model request; '
                      'stored preflight does not prove current model access. '
                      'No order submission, state repair, strategy changes or service restart.'}


class _Snapshot(NamedTuple):
    raw: bytes
    identity: tuple[int, ...]


def _file_identity(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('invalid_preflight_file')
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _snapshot(path):
    """Compare both bytes and file identity to catch rewrites and replacements."""
    before = _file_identity(path)
    raw = path.read_bytes()
    if _file_identity(path) != before:
        raise ValueError('preflight_input_changed')
    return _Snapshot(raw, before)


def _unchanged(path, snapshot):
    try:
        return _snapshot(path) == snapshot
    except (OSError, ValueError):
        return False


class _JournalControls(NamedTuple):
    sha256: str
    controls: str


def _journal_controls(directory):
    """Keep the broker's ownership and order checks valid through the last read."""
    try:
        raw = _snapshot(directory / 'state.json').raw
        state = decode_object(raw)
        # The runner updates marks and heartbeat timestamps between checks.
        # Compare risk and ownership fields separately from those routine writes.
        fields = ('blocked', 'closed', 'partial_attendance', 'unresolved_at_close')
        if any(not isinstance(row, dict) for row in state['sessions'].values()):
            return None
        sessions = {
            day: {key: row[key] for key in fields if key in row}
            for day, row in state['sessions'].items()
        }
        controls = {key: state[key] for key in broker_audit.CORE_FIELDS}
        controls['sessions'] = sessions
        kind = state.get('last_event', {}).get('kind')
        controls['last_alert'] = kind if kind in ('stopped', 'needs_attention') else None
        return _JournalControls(hashlib.sha256(raw).hexdigest(), json.dumps(controls, sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None


def _stop_absent(directory):
    # A dangling symlink or an unreadable marker cannot establish a clear stop.
    try:
        (directory / 'STOP').lstat()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return False


def inspect(root, *, client=None):
    root = Path(root)
    directory = root / 'data/telemetry/paper_ai_v1'
    config_path = root / 'configs/paper_ai_v1.json'
    proof_path = directory / 'model_preflight.json'
    started = datetime.now(timezone.utc)
    try:
        config_snapshot = _snapshot(config_path)
        cfg = decode_object(config_snapshot.raw.decode('utf-8'))
        validate_config(cfg)
        if cfg['version'] != 'paper_ai_v1' or cfg['ai']['enabled'] is not True:
            raise ValueError('invalid_preflight_config')
        _subscription_limit(cfg)
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
        return {'status': 'attention_required', 'issues': ['configuration_unavailable']}

    try:
        proof = _snapshot(proof_path)
        decode_object(proof.raw.decode('utf-8'))
    except (OSError, ValueError, RecursionError):
        proof = None

    client = client or PaperClient()
    # Keep failure labels fixed. Never emit exception bodies with raw accounts
    # or credentials, and continue independent checks after one failure.
    def checked(call):
        try:
            return call()
        except Exception:
            return {}
    clear_at_start = _stop_absent(directory)
    local = checked(lambda: readiness.inspect(root, config='paper_ai_v1'))
    before = _journal_controls(directory)
    broker = checked(lambda: broker_audit.audit(directory, cfg, client))
    telemetry = checked(lambda: health.audit(directory))
    decisions = checked(lambda: decision_audit.audit(directory, cfg))
    clock = checked(client.clock)
    # The frozen activation check reads this file independently. Bind its
    # source/config fingerprint validation to the strictly decoded proof.
    model_matches = False
    try:
        if proof is not None and _file_identity(proof_path) == proof.identity:
            require_model_preflight(cfg, directory)
            model_matches = _unchanged(proof_path, proof)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        model_matches = False
    if not _unchanged(config_path, config_snapshot):
        return {'status': 'attention_required', 'issues': ['configuration_changed_during_preflight']}
    after = _journal_controls(directory)
    issues = []
    if (before is None or after is None or before.controls != after.controls
            or broker.get('state_sha256') not in (before.sha256, after.sha256)):
        issues.append('reconciliation_state_changed_or_unavailable')
    if not clear_at_start or not _stop_absent(directory):
        issues.append('stop_marker_requires_review')
    finished = datetime.now(timezone.utc)
    allowance = local_allowance(decisions, cfg, finished, started_at=started)
    return summarize(local, broker, telemetry, clock, model_matches, started, finished, allowance,
                     control_issues=issues)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        result = inspect(Path(__file__).resolve().parents[2])
    except Exception:
        result = {'status': 'attention_required', 'issues': ['preflight_unavailable']}
    print(json.dumps(result, indent=2, allow_nan=False))
    raise SystemExit(2 if result['status'] == 'attention_required' else 0)


if __name__ == '__main__':
    main()
