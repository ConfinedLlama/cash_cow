"""Closed, offline news_selection_v1 timing and file-order study."""
from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import random
import statistics

from cash_cow.paper import packet_news_audit as archive
from cash_cow.paper.client import timestamp
from cash_cow.paper.news_evidence import decode, read
from . import news_selection as rule


DELAYS = (0, 1, 5, 15, 30, 60, 120, 300)
MANIFEST = '35b57a4390337d51d3c50eb08063f94f797d8c12b8f3c7a063d5639152350605'
SELECTOR = '5ed7ded32ad525309b3bb4c95e04bbbe9cb28c59d5ae5028f29bd94a7c55d91f'
DIRECTORY = Path(__file__).resolve().parents[2]/'data/telemetry/paper_ai_v1'


def _source_digest():
    return hashlib.sha256(Path(rule.__file__).read_bytes()).hexdigest()


def _load(directory):
    revisions, packets, manifest = [], [], []
    for path in archive.files(directory):
        raw = read(path)
        manifest.append((str(path.relative_to(directory)), hashlib.sha256(raw).hexdigest()))
        record = decode(raw)
        if path.parent.name == 'news':
            meta = record['metadata']
            revisions.append(rule.Revision(str(meta['id']), record['sha256'],
                                           timestamp(meta['created_at']), timestamp(meta['updated_at']),
                                           timestamp(record['first_observed_at'])))
        else:
            context = record['context']
            packets.append((timestamp(context['as_of']), [row['id'] for row in context['news']]))
    if hashlib.sha256(json.dumps(manifest).encode()).hexdigest() != MANIFEST:
        raise ValueError('unpinned_archive')
    return revisions, packets


def _ordered(rows, cutoff):
    return tuple((r.article_id, r.digest) for r in rule.select(rows, cutoff))


def _alternatives(rows):
    yield reversed(rows)
    for seed in range(8):
        permutation = rows.copy()
        random.Random(seed).shuffle(permutation)
        yield permutation


def compare(revisions, packets):
    saved = Counter()
    scenarios = {s: Counter() for s in DELAYS}
    ages = []
    for cutoff, original in packets:
        # Preserve ascending filename traversal inside the publication window.
        window = [r for r in revisions if cutoff-timedelta(hours=4) <= r.published_at <= cutoff]
        baseline = None
        for seconds, totals in scenarios.items():
            lag = timedelta(seconds=seconds)
            rows = [replace(r, received_at=r.received_at+lag) for r in window]
            selected = _ordered(rows, cutoff)
            for alternative in _alternatives(rows):
                if _ordered(alternative, cutoff) != selected:
                    raise ValueError('not_reproducible')
                totals['ordered_comparisons'] += 1
            current = dict(selected)
            if seconds == 0:
                baseline = selected
                saved['lost_ids'] += len(set(original)-current.keys())
                saved['membership_changes'] += set(original) != current.keys()
                saved['order_only_changes'] += set(original) == current.keys() and original != list(current)
                if current:
                    newest = max(r.received_at for r in rows
                                 if r.received_at <= cutoff and current.get(r.article_id) == r.digest)
                    ages.append((cutoff-newest).total_seconds())
            reference = dict(baseline)
            totals['ordered_packet_changes'] += selected != baseline
            totals['lost_ids'] += len(reference.keys()-current.keys())
            totals['changed_revisions'] += sum(reference[k] != current[k] for k in reference.keys() & current.keys())
            totals['unfilled_slots'] += 8-len(selected)
    age_summary = {'observations': len(ages)}
    if ages:
        age_summary.update(minimum=min(ages), median=statistics.median(ages), maximum=max(ages))
    return {'packets': len(packets), 'saved_vs_zero': dict(saved), 'newest_poll_age_seconds': age_summary,
            'delay_seconds_vs_zero': {str(s): dict(counts) for s, counts in scenarios.items()}}


def study():
    if _source_digest() != SELECTOR:
        raise ValueError('changed_selector')
    before = archive.audit(DIRECTORY)
    if before['errors'] or before['packets'] != 44 or before['manifest_sha256'] != MANIFEST:
        raise ValueError('invalid_archive')
    result = compare(*_load(DIRECTORY))
    after = archive.audit(DIRECTORY)
    if after['errors'] or after['manifest_sha256'] != MANIFEST or _source_digest() != SELECTOR:
        raise ValueError('changed_evidence')
    return dict(result, version=rule.VERSION, observed_at=datetime.now(timezone.utc).isoformat(),
                collector_gap_packets=before['counts']['packets_flagging_coverage_gaps'],
                archive_sha256=MANIFEST, selector_sha256=SELECTOR,
                limits='Synthetic poll delays. No measured network receipt times, model calls, trades or returns.')


def main():
    try:
        result = study()
    except (ValueError, OSError, KeyError, AttributeError, TypeError, ArithmeticError, RecursionError):
        print(json.dumps({'status': 'review_required', 'issues': ['unverifiable_news_replay']}))
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
