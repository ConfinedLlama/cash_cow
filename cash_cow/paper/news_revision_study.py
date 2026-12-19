"""Measure hindsight from attaching final article revisions to saved packet IDs."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from cash_cow.evidence_json import decode_object
from cash_cow.packet_research.clocks import provider_timestamp, timestamp
from .news_evidence import read
from .packet_news_audit import audit, files, revision


def compare(directory):
    directory = Path(directory)
    now = datetime.now(timezone.utc)
    verified = audit(directory, now=now)
    if verified['errors']:
        raise ValueError('unverified_packets')
    archive = defaultdict(list)
    packets, manifest = [], []
    for path in files(directory):
        raw = read(path)
        manifest.append((str(path.relative_to(directory)), hashlib.sha256(raw).hexdigest()))
        record = decode_object(raw)
        if path.parent.name == 'news':
            _, seen, item = revision(path, record, now)
            updated = provider_timestamp(record['metadata']['updated_at'])
            archive[item['id']].append((seen, updated, item))
        else:
            packets.append(record)

    digest = hashlib.sha256(json.dumps(manifest).encode()).hexdigest()
    if digest != verified['manifest_sha256']:
        raise ValueError('different_source_bytes')
    result = _measure(archive, packets)
    after = audit(directory, now=now)
    if after != verified or result['appearances'] != verified['counts']['matched_items']:
        raise ValueError('archive_changed')
    return dict(as_of=now.isoformat(), manifest_sha256=digest, counts=dict(result),
                limits='Final observations are a retrospective control. Poll start does not prove receipt. '
                       'Tied latest observations count toward exposure but have no chosen revision.')


def _measure(archive, packets):
    counts = Counter(packets=len(packets), appearances=0, cited=0, gap_packets=0,
                     multi_revision_appearances=0, latest_ties=0, later_appearances=0,
                     later_cited=0, later_in_gap_packets=0, later_packets=0,
                     provider_update_after_cutoff=0)
    fields = ('headline', 'source', 'published_at', 'updated_at', 'first_observed_at')
    counts.update({f'changed_{field}': 0 for field in fields})
    ids, multi, affected = set(), set(), set()
    for packet in packets:
        ctx = packet['context']
        cutoff = timestamp(ctx['as_of'])
        gap = ctx['news_health'].get('coverage_gap')
        cited = packet['proposal']['news_ids']
        if (type(gap) is not bool or not isinstance(cited, list)
                or not set(cited).issubset(item['id'] for item in ctx['news'])):
            raise ValueError('invalid_packet_metadata')
        cited = set(cited)
        counts['cited'] += len(cited)
        counts['gap_packets'] += gap
        exposed = False
        for item in ctx['news']:
            key = item['id']
            ids.add(key)
            counts['appearances'] += 1
            versions = archive[key]
            if len(versions) > 1:
                multi.add(key)
                counts['multi_revision_appearances'] += 1
            last = max(row[0] for row in versions)
            choices = [row for row in versions if row[0] == last]
            counts['latest_ties'] += len(choices) > 1
            if last <= cutoff:
                continue
            exposed = True
            affected.add(key)
            counts['later_appearances'] += 1
            counts['later_cited'] += key in cited
            counts['later_in_gap_packets'] += gap
            if len(choices) == 1:
                _, updated, projected = choices[0]
                counts['provider_update_after_cutoff'] += updated > (cutoff, 0)
                for field in fields:
                    counts[f'changed_{field}'] += projected[field] != item[field]
        counts['later_packets'] += exposed
    counts.update(articles=len(ids), multi_revision_articles=len(multi), later_articles=len(affected))
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    args = parser.parse_args()
    try:
        result = compare(args.directory)
    except (OSError, ValueError, LookupError, TypeError, AttributeError, ArithmeticError, RecursionError):
        print(json.dumps({'status': 'unverifiable_revision_comparison'}))
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
