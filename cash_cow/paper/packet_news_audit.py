"""Match saved paper_ai_v1 news packets to local revisions without exposing text."""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

from .client import iso, timestamp


def files(directory):
    for name in ('news', 'ai_decisions'):
        folder = directory/name
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError('missing_archive')
        for path in sorted(folder.glob('*.json')):
            if name != 'news' or path.name != 'status.json':
                yield path


def read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('invalid_source')
    with path.open('rb') as stream:
        raw = stream.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError('oversized_source')
    return raw


def revision(path, record, now):
    meta = record['metadata']
    sha = hashlib.sha256(json.dumps(meta, sort_keys=True, allow_nan=False).encode()).hexdigest()
    if sha != record['sha256'] or sha != path.stem:
        raise ValueError('invalid_revision')
    published, updated = timestamp(meta['created_at']), timestamp(meta['updated_at'])
    observed = timestamp(record['first_observed_at'])
    if not published <= updated <= observed <= now or type(meta['id']) not in (str, int):
        raise ValueError('invalid_news_history')
    # Match the projection in the frozen advisor, including its display limits.
    item = dict(id=str(meta['id']), headline=str(meta.get('headline', ''))[:350],
                source=str(meta.get('source', ''))[:80], published_at=iso(published),
                updated_at=iso(updated), first_observed_at=iso(observed))
    return published, observed, item


def inspect_packet(context, revisions, publications, now, counts, errors, unique):
    at = timestamp(context['as_of'])
    items = context['news']
    if at > now or not isinstance(items, list):
        raise ValueError('invalid_packet')
    # Restrict by publication time, then by observation, before deduplicating.
    lo = bisect_left(publications, at - timedelta(hours=4))
    hi = bisect_right(publications, at)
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
    if context['news_health'].get('coverage_gap') is True:
        counts['packets_flagging_coverage_gaps'] += 1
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


def audit(directory, now=None):
    directory = Path(directory)
    now = now or datetime.now(timezone.utc)
    hashes, revisions, packets = {}, [], []
    for path in files(directory):
        raw = read(path)
        hashes[path] = hashlib.sha256(raw).hexdigest()
        record = json.loads(raw)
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
                     packets_flagging_coverage_gaps=0)
    errors, unique = Counter(), set()
    for context in packets:
        inspect_packet(context, revisions, publications, now, counts, errors, unique)

    if list(files(directory)) != list(hashes) or any(
            hashlib.sha256(read(path)).hexdigest() != sha for path, sha in hashes.items()):
        raise ValueError('changed_evidence')
    manifest = [(str(p.relative_to(directory)), sha) for p, sha in hashes.items()]
    return {
        'status': 'review_required' if errors else 'consistent_with_saved_revisions',
        'as_of': iso(now), 'packets': len(packets), 'revisions': len(revisions),
        'distinct_matched_articles': len(unique), 'counts': dict(counts), 'errors': dict(errors),
        'manifest_sha256': hashlib.sha256(json.dumps(manifest).encode()).hexdigest(),
        'limits': ('The archive timestamps reflect poll start. Equal observation times allow ties. '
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
