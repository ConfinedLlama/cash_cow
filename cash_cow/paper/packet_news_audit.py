"""Match saved paper_ai_v1 news packets to local revisions without exposing text."""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

from cash_cow.packet_research.clocks import provider_timestamp, timestamp
from .client import iso
from .news_evidence import decode, read, valid_id


def files(directory):
    for name in ('news', 'ai_decisions'):
        folder = directory/name
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError('missing_archive')
        for path in sorted(folder.glob('*.json')):
            if name != 'news' or path.name != 'status.json':
                yield path


def revision(path, record, now):
    meta = record['metadata']
    sha = hashlib.sha256(json.dumps(meta, sort_keys=True, allow_nan=False).encode()).hexdigest()
    if sha != record['sha256'] or sha != path.stem:
        raise ValueError('invalid_revision')
    published = provider_timestamp(meta['created_at'])
    updated = provider_timestamp(meta['updated_at'])
    observed = timestamp(record['first_observed_at'])
    if not published <= updated <= (observed, 0) or observed > now or not valid_id(meta['id']):
        raise ValueError('invalid_news_history')
    # Only the saved display fields in the frozen advisor lose sub-microsecond digits.
    item = dict(id=str(meta['id']), headline=str(meta.get('headline', ''))[:350],
                source=str(meta.get('source', ''))[:80], published_at=iso(published[0]),
                updated_at=iso(updated[0]), first_observed_at=iso(observed))
    return published, observed, item


class Selection:
    """Count packet-article pairs separately from the union of eligible IDs."""

    def __init__(self):
        self.eligible = set()
        self.selected = set()
        self.counts = Counter(packets=0, packets_over_capacity=0, eligible_pairs=0, selected_pairs=0)

    def add(self, eligible, selected):
        self.eligible.update(eligible)
        self.selected.update(selected)
        self.counts['packets'] += 1
        self.counts['packets_over_capacity'] += len(eligible) > 8
        self.counts['eligible_pairs'] += len(eligible)
        self.counts['selected_pairs'] += len(selected)

    def summary(self):
        denominator = self.counts['eligible_pairs']
        return {
            **self.counts,
            'selected_fraction': self.counts['selected_pairs'] / denominator if denominator else None,
            'distinct_eligible': len(self.eligible),
            'distinct_selected': len(self.selected),
            'distinct_never_selected': len(self.eligible - self.selected),
        }


def inspect_packet(context, revisions, publications, now, counts, errors, unique, selection):
    at = timestamp(context['as_of'])
    items = context['news']
    if at > now or not isinstance(items, list):
        raise ValueError('invalid_packet')
    # The frozen advisor only saves packets after a fresh poll. A fresh
    # status can still report an outage before that poll or a page limit.
    health = context['news_health']
    if (not isinstance(health, dict) or health.get('fresh') is not True
            or type(health.get('coverage_gap')) is not bool
            or type(health.get('truncated')) is not bool):
        raise ValueError('invalid_packet_news_health')
    counts['packets_flagging_coverage_gaps'] += health['coverage_gap']
    counts['packets_flagging_truncation'] += health['truncated']
    # Restrict by publication time, then by observation, before deduplicating.
    lo = bisect_left(publications, (at - timedelta(hours=4), 0))
    hi = bisect_right(publications, (at, 0))
    latest = {}
    for _, seen, row in revisions[lo:hi]:
        if seen > at:
            continue
        key = row['id']
        if key not in latest or seen > latest[key][0]:
            latest[key] = (seen, [row])
        elif seen == latest[key][0]:
            latest[key][1].append(row)

    ranked = sorted((seen for seen, _ in latest.values()), reverse=True)
    n = min(8, len(ranked))
    if len(items) != n:
        errors['wrong_packet_size'] += 1
    if n == 8 and len(ranked) > n and ranked[n] == ranked[n-1]:
        counts['packets_with_boundary_ties'] += 1
        newer = sum(t > ranked[n-1] for t in ranked)
        tied = ranked.count(ranked[n-1])
        slots = n - newer
        # Maximum replacements under an alternative order within this tie.
        counts['replaceable_slots'] += min(slots, tied - slots)
        counts['largest_boundary_group'] = max(counts['largest_boundary_group'], tied)
        counts['fully_replaceable_packets'] += int(newer == 0 and tied >= 2*n)
    ids = set()
    for index, item in enumerate(items):
        counts['packet_items'] += 1
        key = item['id']
        if not isinstance(key, str) or not key:
            raise ValueError('invalid_packet_id')
        if key in ids:
            errors['duplicate_article_in_packet'] += 1
            continue
        ids.add(key)
        if key not in latest:
            errors['no_eligible_article'] += 1
            continue
        seen, choices = latest[key]
        if index >= n or seen != ranked[index]:
            errors['outside_newest_eight_or_out_of_order'] += 1
        if item not in choices:
            errors['latest_observed_revision_mismatch'] += 1
            continue
        if len(choices) > 1:
            counts['ambiguous_revision_items'] += 1
        counts['matched_items'] += 1
        unique.add(key)

    selection['all'].add(latest, ids)
    selection['gap_flagged' if health['coverage_gap'] else 'no_gap_flag'].add(latest, ids)


def audit(directory, now=None):
    directory = Path(directory)
    now = now or datetime.now(timezone.utc)
    hashes, revisions, packets = {}, [], []
    for path in files(directory):
        raw = read(path)
        hashes[path] = hashlib.sha256(raw).hexdigest()
        record = decode(raw)
        if path.parent.name == 'news':
            revisions.append(revision(path, record, now))
        else:
            packets.append(record['context'])
    if not revisions or not packets:
        raise ValueError('empty_evidence')
    revisions.sort(key=lambda r: r[0])
    publications = [r[0] for r in revisions]
    counts = Counter(packet_items=0, matched_items=0, packets_with_boundary_ties=0,
                     replaceable_slots=0, fully_replaceable_packets=0,
                     largest_boundary_group=0, ambiguous_revision_items=0,
                     packets_flagging_coverage_gaps=0, packets_flagging_truncation=0)
    errors, unique = Counter(), set()
    selection = {key: Selection() for key in ('all', 'gap_flagged', 'no_gap_flag')}
    for context in packets:
        inspect_packet(context, revisions, publications, now, counts, errors, unique, selection)

    if list(files(directory)) != list(hashes) or any(
            hashlib.sha256(read(path)).hexdigest() != sha for path, sha in hashes.items()):
        raise ValueError('changed_evidence')
    manifest = [(str(p.relative_to(directory)), sha) for p, sha in hashes.items()]
    return {
        'status': 'review_required' if errors else 'consistent_with_saved_revisions',
        'as_of': iso(now), 'packets': len(packets), 'revisions': len(revisions),
        'distinct_matched_articles': len(unique), 'counts': dict(counts), 'errors': dict(errors),
        **({} if errors else {'selection': {key: value.summary() for key, value in selection.items()}}),
        'manifest_sha256': hashlib.sha256(json.dumps(manifest).encode()).hexdigest(),
        'limits': ('The archive timestamps reflect poll start. Equal observation times allow ties. '
                   'Health flags describe the saved poll status. Distinct article counts can overlap across flags. '
                   'Selection uses the saved four-hour pool and counts each packet file once. '
                   'This audit cannot verify network receipt times, completeness or headline accuracy.'),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    args = parser.parse_args()
    try:
        report = audit(args.directory)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        report = {'status': 'review_required', 'errors': {'invalid_or_changed_evidence': 1}}
    print(json.dumps(report, indent=2))
    return 2 if report['errors'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
