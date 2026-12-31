"""Read-only AI evidence audit; no broker/model calls or telemetry mutations.

Count unique saved decisions separately from repeated polling events. Cross-check
the subscription ledger and causal packet times without emitting private text.
"""
import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
import os
import stat
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from cash_cow.packet_research.clocks import provider_timestamp, timestamp

from .ai import validate_proposal

# DecisionProvider hashes PROMPT alone, including the final newline. Pin the
# original digest so a later writer cannot silently redefine the closed trial.
V1_PROMPT_SHA256 = 'b109c3be22c5752923b9490171d589c9b47c4705d575c094a078aa303d826de6'
# Freeze the v1 prompt length alongside its digest, independent of future writers.
V1_SUBSCRIPTION_PREFIX_BYTES = 1_093 + len(b'\nUse only the supplied packet. Do not use tools.\n')
V1_SUBSCRIPTION_LIMIT_BYTES = 20_000


def decode(raw):
    # Preserve numeric values for the field checks below. A malformed position
    # must still count as an attempted decision with its own error category.
    def unique_fields(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError('duplicate_evidence_field')
        return result

    return json.loads(raw, object_pairs_hook=unique_fields)


def check_provenance(record, config, errors):
    """Compare every v1 attempt against the fields declared by its configuration."""
    ai, context = config['ai'], record['context']
    # DecisionProvider saves pending requests before it knows either outcome.
    # Count contradictory fields once per record, even when a value is null.
    # Keep the declared attempt and continue the independent evidence checks.
    if ((record['status'] != 'completed' and ('proposal' in record or 'received_at' in record))
            or (record['status'] != 'failed' and ('error' in record or 'error_type' in record))):
        errors['decision_status_payload_mismatch'] += 1
    # A full advisor configuration requires all fields. Reduced offline
    # configurations can still check the identity fields they supply.
    # The writer saves the market context before dispatch. A failed request
    # still carries a quote, and a fresh timestamp cannot validate its prices.
    quote = context.get('quote')
    if not isinstance(quote, dict):
        errors['invalid_packet_quote_prices'] += 1
    else:
        bid, ask = quote.get('bp'), quote.get('ap')
        if (not all(type(p) in (int, float) and 0 < p <= sys.float_info.max for p in (bid, ask))
                or bid > ask):
            errors['invalid_packet_quote_prices'] += 1
    advisor_configured = 'enabled' in ai
    if advisor_configured or 'model' in ai or 'model' in record:
        model = ai.get('model')
        if not isinstance(model, str) or not model.strip() or record.get('model') != model:
            errors['decision_model_mismatch'] += 1
    if advisor_configured or 'model' in ai or 'prompt_sha256' in record:
        if record.get('prompt_sha256') != V1_PROMPT_SHA256:
            errors['decision_prompt_mismatch'] += 1
    # Pending evidence precedes the size check, and rejection can produce a
    # failed record. Only a completed subscription proposal implies it passed.
    if record['status'] == 'completed' and ai.get('backend') == 'codex_subscription':
        packet = json.dumps(context, sort_keys=True).encode('utf-8')
        if V1_SUBSCRIPTION_PREFIX_BYTES + len(packet) > V1_SUBSCRIPTION_LIMIT_BYTES:
            errors['oversized_subscription_request'] += 1
    if advisor_configured or 'symbol' in config:
        if config.get('symbol') != 'SPY' or context.get('symbol') != 'SPY':
            errors['packet_symbol_mismatch'] += 1
    if advisor_configured or 'feed' in config:
        feed = config.get('feed')
        if not isinstance(feed, str) or not feed.strip() or context.get('feed') != feed:
            errors['packet_feed_mismatch'] += 1
    if advisor_configured or 'capital' in config:
        capital = config.get('capital')
        limit = context.get('capital_limit')
        if (type(capital) not in (int, float) or capital <= 0
                or (type(capital) is float and not math.isfinite(capital))
                or type(limit) not in (int, float) or limit != capital):
            errors['packet_capital_mismatch'] += 1


def check_packet_news(items, observed, errors):
    """Validate the frozen selector's local constraints without inferring feed completeness."""
    if not isinstance(items, list):
        errors['invalid_packet_news_selection'] += 1
        return
    invalid = len(items) > 8
    ids = set()
    previous = None
    start = (observed - timedelta(hours=4), 0)
    for item in items:
        key = item.get('id')
        if not isinstance(key, str) or not key.strip() or key in ids:
            invalid = True
        else:
            ids.add(key)
        first = timestamp(item['first_observed_at'])
        if previous is not None and first > previous:
            invalid = True
        previous = first
        published = provider_timestamp(item['published_at'])
        updated = provider_timestamp(item['updated_at'])
        if published < start:
            errors['packet_news_outside_window'] += 1
        if not (published <= updated <= (first, 0) and first <= observed):
            errors['noncausal_packet_news'] += 1
    if invalid:
        errors['invalid_packet_news_selection'] += 1


def _regular_bytes(path):
    """Reject linked or special inputs, including a FIFO with no writer."""
    if path.parent.is_symlink() or not stat.S_ISREG(path.lstat().st_mode):
        raise OSError('invalid_source')
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise OSError('invalid_source')
        raw = stream.read()
    if len(raw) != info.st_size or not os.path.samestat(info, path.lstat()):
        raise OSError('changed_source')
    return raw


def _decision_paths(directory):
    folder = directory / 'ai_decisions'
    if directory.is_symlink() or folder.is_symlink():
        raise OSError('linked_archive')
    # Unlike glob, iterdir propagates listing errors instead of silently
    # treating an inaccessible archive as a successful empty inventory.
    return sorted(path for path in folder.iterdir() if path.name.endswith('.json'))


def audit(directory, config, now=None):
    directory = Path(directory)
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Audit time must include timezone")
    errors, manifest = Counter(), {}

    paths = None
    try:
        paths = _decision_paths(directory)
    except (FileNotFoundError, NotADirectoryError):
        errors['missing_decision_directory'] += 1
    except OSError:
        errors['unreadable_decision_directory'] += 1

    def read(path):
        raw = _regular_bytes(path)
        manifest[str(path.relative_to(directory))] = hashlib.sha256(raw).hexdigest()
        return raw

    try:
        usage = decode(read(directory / 'ai_subscription_usage.json'))
        if not isinstance(usage, dict):
            raise ValueError()
    except (OSError, ValueError, RecursionError):
        usage = {}
        errors['unreadable_usage'] += 1

    counts, actions, sessions, records = Counter(), Counter(), {}, {}
    attempted = set()
    latencies, quote_ages = [], []
    news_packets = cited_packets = 0
    for path in paths or ():
        try:
            record = decode(read(path))
            context = record['context']
            observed = timestamp(context['as_of'])
            day = context['session_date']
            if day != observed.astimezone(ZoneInfo('America/New_York')).date().isoformat() or observed > now:
                raise ValueError()
            slot = hashlib.sha256(f"{config['version']}:{context['features']['bar']}:{context['position_qty']}".encode()).hexdigest()[:24]
            if path.stem != slot:
                raise ValueError()
            # A correct hash and fresh quote cannot establish feature causality.
            # The frozen signal identifies the final one-minute bar of a fully
            # completed five-minute interval in the current exchange date.
            bar = timestamp(context['features']['bar']).astimezone(ZoneInfo('America/New_York'))
            if (bar.second or bar.microsecond or bar.minute % 5 != 4
                    or bar.astimezone(ZoneInfo('America/New_York')).date().isoformat() != day
                    or bar + timedelta(minutes=1) > observed):
                errors['invalid_feature_bar_timing'] += 1
            status = record['status']
            if status not in {'pending', 'failed', 'completed'}:
                raise ValueError()
            # The writer's filename hashes spelling. Check the one-attempt rule
            # independently using the actual instant and numeric position.
            quantity = context['position_qty']
            if (type(quantity) not in (int, float) or quantity < 0
                    or (type(quantity) is float and not math.isfinite(quantity))):
                errors['invalid_position_quantity'] += 1
            else:
                identity = (bar.astimezone(timezone.utc), quantity)
                if identity in attempted:
                    errors['repeated_bar_position_attempt'] += 1
                attempted.add(identity)
            counts[status] += 1
            sessions.setdefault(day, Counter())[status] += 1
            # Keep failed/pending records in the denominator; never repair them.
            records[slot] = record
            if config['version'] == 'paper_ai_v1':
                check_provenance(record, config, errors)
            attempt = usage.get(day, {}).get(slot)
            if not isinstance(attempt, dict) or attempt.get('status') != status:
                errors['decision_usage_mismatch'] += 1
            if status == 'pending' and (now-observed).total_seconds() > config['ai']['proposal_ttl_seconds']:
                errors['expired_pending_decision'] += 1
            # The writer persists the context before requesting a proposal.
            # Unfinished attempts must obey the same information cutoff.
            check_packet_news(context['news'], observed, errors)
            quote, remainder_ns = provider_timestamp(context['quote']['t'])
            # Compare integer nanoseconds so flooring a timestamp cannot move
            # a quote just beyond the future tolerance back onto its boundary.
            age_us = (observed - quote) // timedelta(microseconds=1)
            age_ns = age_us * 1000 - remainder_ns
            if not -5_000_000_000 <= age_ns <= config['max_quote_age_seconds'] * 1_000_000_000:
                errors['invalid_packet_quote_age'] += 1
            if status != 'completed':
                continue
            proposal = validate_proposal(record['proposal'], context)
            received = timestamp(record['received_at'])
            latency = (received-observed).total_seconds()
            if received > now or latency < 0:
                raise ValueError()
            latencies.append(latency)
            if latency > config['ai']['proposal_ttl_seconds']:
                errors['late_completed_decision'] += 1
            news_packets += bool(context['news'])
            cited_packets += bool(proposal['news_ids'])
            quote_ages.append(age_ns / 1_000_000_000)
            actions[proposal['action']] += 1
            sessions[day][proposal['action']] += 1
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
            errors['invalid_decision_record'] += 1

    usage_counts, tokens = {}, Counter()
    preflight_attempts = diagnostic_attempts = 0
    limit = None
    if config['ai'].get('backend') == 'codex_subscription':
        limit = config['ai'].get('daily_request_limit')
        if type(limit) is not int or not 1 <= limit <= 80:
            errors['invalid_daily_request_limit'] += 1
            limit = None
    for day, attempts in usage.items():
        try:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError()
        except (ValueError, TypeError):
            errors['invalid_usage_date'] += 1
            continue
        if date.fromisoformat(day) > now.astimezone(ZoneInfo('America/New_York')).date():
            errors['future_usage_date'] += 1
        if not isinstance(attempts, dict):
            errors['invalid_usage_day'] += 1
            continue
        # Every reserved slot consumes the local allowance, even on failure.
        if limit is not None and len(attempts) > limit:
            errors['daily_request_limit_exceeded'] += 1
        daily = Counter()
        for slot, attempt in attempts.items():
            if not isinstance(attempt, dict) or attempt.get('status') not in ('pending', 'failed', 'completed'):
                errors['invalid_usage_attempt'] += 1
                continue
            daily[attempt['status']] += 1
            if slot.startswith('preflight-'):
                preflight_attempts += 1
            elif slot.startswith('diagnostic-'):
                diagnostic_attempts += 1
            elif slot not in records:
                errors['market_usage_without_decision'] += 1
            elif records[slot]['context']['session_date'] != day:
                # A slot can exist while being copied into another day's
                # allowance. Preserve its count, but never certify that join.
                errors['market_usage_session_mismatch'] += 1
            values = attempt.get('usage', {})
            if not isinstance(values, dict):
                errors['invalid_token_usage'] += 1
                continue
            for field in ('input_tokens', 'output_tokens', 'cached_input_tokens', 'cache_write_input_tokens', 'reasoning_output_tokens'):
                value = values.get(field, 0)
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    errors['invalid_token_usage'] += 1
                else:
                    tokens[field] += value
        usage_counts[day] = dict(daily)

    event_count, consumed = 0, set()
    try:
        lines = read(directory / 'events.jsonl').splitlines()
    except OSError:
        lines = []
        errors['unreadable_events'] += 1
    for line in lines:
        try:
            event = decode(line)
            if not isinstance(event, dict):
                raise ValueError()
            if event.get('kind') != 'ai_proposal':
                continue
            event_count += 1
            slot = event['decision_id']
            consumed.add(slot)
            record = records.get(slot)
            if not record or record.get('status') != 'completed':
                errors['event_without_completed_decision'] += 1
                continue
            at = timestamp(event['at'])
            observed = timestamp(record['context']['as_of'])
            if at > now or at < timestamp(record['received_at']) or not 0 <= (at-observed).total_seconds() <= config['ai']['proposal_ttl_seconds']:
                errors['invalid_consumption_time'] += 1
            # The runner logs the entire proposal on each use. A changed
            # confidence can affect entry even when the action still matches.
            proposal = record['proposal']
            if (timestamp(event['as_of']) != observed
                    or type(event.get('confidence')) not in (int, float)
                    or any(event.get(key) != value for key, value in proposal.items())):
                errors['event_decision_mismatch'] += 1
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError):
            errors['invalid_event'] += 1

    # Keep the original counts and relative-path manifest for diagnostics.
    # Recheck every consumed file and the inventory before certifying them.
    if paths is not None:
        try:
            for name, digest in manifest.items():
                if hashlib.sha256(_regular_bytes(directory / name)).hexdigest() != digest:
                    raise OSError('changed_source')
            if paths != _decision_paths(directory):
                raise OSError('changed_inventory')
        except OSError:
            errors['changed_decision_evidence'] += 1

    return {
        'as_of': now.isoformat(), 'status': 'review_required' if errors else 'integrity_checks_passed',
        'unique_records': len(records), 'decision_statuses': dict(counts), 'completed_actions': dict(actions),
        'by_session': {day: dict(count) for day, count in sorted(sessions.items())},
        'proposal_events': event_count, 'unique_decisions_referenced': len(consumed),
        'repeated_proposal_events': event_count-len(consumed),
        'response_latency_seconds': {'min': min(latencies, default=None), 'max': max(latencies, default=None)},
        'packet_quote_age_seconds': {'min': min(quote_ages, default=None), 'max': max(quote_ages, default=None)},
        'completed_packets_with_news': news_packets, 'completed_proposals_citing_news': cited_packets,
        'subscription_attempts': usage_counts, 'preflight_attempts': preflight_attempts,
        'diagnostic_attempts': diagnostic_attempts,
        'reported_tokens_all_attempts': dict(tokens), 'errors': dict(errors),
        'manifest_sha256': hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest(),
        'limits': ('Saved model and prompt metadata cannot authenticate provider execution or the full request. '
                   'Private files read separately, not an atomic snapshot. Retry audit if concurrently written. '
                   'Counts are not fills, profitability, confidence calibration, news completeness, or evidence '
                   'that a citation caused a decision. Token fields may overlap and are not dollar costs. '
                   'No raw packet text, identifiers, or credentials emitted.'),
    }


def _checkout_report(root, version):
    config_path = root / 'configs' / (version + '.json')
    invalid_config = {'status': 'review_required', 'errors': {'invalid_decision_config': 1}}
    try:
        config_raw = _regular_bytes(config_path)
        config = decode(config_raw)
        if (not isinstance(config, dict) or config.get('version') != version
                or not isinstance(config.get('ai'), dict)):
            return invalid_config
    except (OSError, ValueError, RecursionError):
        return invalid_config

    telemetry = root / 'data/telemetry'
    parents = (telemetry.parent, telemetry)
    if any(path.is_symlink() for path in parents):
        return {'status': 'review_required', 'errors': {'unreadable_decision_directory': 1}}
    result = audit(telemetry / version, config)
    if any(path.is_symlink() for path in parents):
        return {'status': 'review_required', 'errors': {'changed_decision_evidence': 1}}
    try:
        return result if _regular_bytes(config_path) == config_raw else invalid_config
    except OSError:
        return invalid_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', choices=('paper_ai_v1',), default='paper_ai_v1')
    args = parser.parse_args()
    result = _checkout_report(Path(__file__).resolve().parents[2], args.config)
    print(json.dumps(result, indent=2))
    raise SystemExit(2 if result['errors'] else 0)


if __name__ == '__main__':
    main()
