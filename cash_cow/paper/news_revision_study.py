"""Measure hindsight from attaching final article revisions to saved packet IDs."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo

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
            published, seen, item = revision(path, record, now)
            updated = provider_timestamp(record['metadata']['updated_at'])
            archive[item['id']].append((seen, updated, item, published))
        else:
            packets.append(record)

    digest = hashlib.sha256(json.dumps(manifest).encode()).hexdigest()
    if digest != verified['manifest_sha256']:
        raise ValueError('different_source_bytes')
    result = _measure(archive, packets)
    freshness = _freshness(archive, packets)
    bounds = _citation_bounds(archive, packets)
    reuse = _reuse(packets)
    overlap = publication_overlap(archive, packets)
    if (bounds['all_packets']['saved'] != result['cited']
            or bounds['all_packets']['boundary_ties'] != verified['counts']['packets_with_boundary_ties']):
        raise ValueError('inconsistent_citation_denominator')
    after = audit(directory, now=now)
    if after != verified or result['appearances'] != verified['counts']['matched_items']:
        raise ValueError('archive_changed')
    return dict(as_of=now.isoformat(), manifest_sha256=digest, counts=dict(result),
                freshness=freshness, freshness_minutes=15, citation_bounds=bounds, reuse=reuse,
                publication_overlap=overlap,
                limits='Publication overlap varies boundary ties among eligible IDs. Ambiguous packets contribute no slots. '
                       'Citation bounds vary ties independently in each packet, with no model replay. '
                       'Freshness includes the lower boundary for each saved revision. '
                       'Final observations are a retrospective control. Poll start does not prove receipt. '
                       'Tied latest observations count toward exposure but have no chosen revision.')


def _publication_bounds(archive, at, selected):
    """Bound saved ID overlap when ranking the same eligible articles by publication."""
    if not selected:
        return 0, 0
    start = (at - timedelta(hours=4), 0)
    publications = {}
    for key, versions in archive.items():
        eligible = [(seen, published) for seen, _, _, published in versions
                    if seen <= at and start <= published <= (at, 0)]
        if not eligible:
            continue
        latest = max(seen for seen, _ in eligible)
        stamps = {published for seen, published in eligible if seen == latest}
        if len(stamps) != 1:
            return None  # No unique publication time for the latest eligible revision.
        publications[key] = stamps.pop()
    if not selected <= publications.keys() or len(selected) != min(8, len(publications)):
        raise ValueError('inconsistent_publication_pool')

    boundary = sorted(publications.values(), reverse=True)[len(selected) - 1]
    newer = {key for key, stamp in publications.items() if stamp > boundary}
    tied = {key for key, stamp in publications.items() if stamp == boundary}
    slots = len(selected) - len(newer)
    fixed = len(selected & newer)
    # Fill tied slots with nonmembers first for the minimum, members first for the maximum.
    return fixed + max(0, slots - len(tied - selected)), fixed + min(slots, len(tied & selected))


def publication_overlap(archive, packets):
    groups = {name: Counter(packets=0, ambiguous_packets=0, measured_slots=0,
                            minimum_overlap=0, maximum_overlap=0, always_disjoint=0,
                            possibly_disjoint=0, overlap_depends_on_tie=0)
              for name in ('all_packets', 'gap_packets', 'no_gap_flag')}
    for packet in packets:
        ctx = packet['context']
        selected = {item['id'] for item in ctx['news']}
        bounds = _publication_bounds(archive, timestamp(ctx['as_of']), selected)
        flag = 'gap_packets' if ctx['news_health']['coverage_gap'] else 'no_gap_flag'
        for group in (groups['all_packets'], groups[flag]):
            group['packets'] += 1
            if bounds is None:
                group['ambiguous_packets'] += 1
                continue
            low, high = bounds
            group.update(measured_slots=len(selected), minimum_overlap=low, maximum_overlap=high,
                         always_disjoint=int(bool(selected) and high == 0),
                         possibly_disjoint=int(bool(selected) and low == 0),
                         overlap_depends_on_tie=int(low != high))
    return groups


def _reuse(packets):
    """Compare adjacent saved packets and each ID's last exposure on the same NY date."""
    ny = ZoneInfo('America/New_York')
    by_time = {}
    for packet in packets:
        at = timestamp(packet['context']['as_of'])
        if at in by_time:
            return {'status': 'unavailable_tied_cutoffs'}
        by_time[at] = packet

    classes = ('first', 'immediate_same', 'immediate_changed', 'return_same', 'return_changed')
    groups = {name: dict(packets=0, first_packets=0, identical_sets=0, partial_overlap=0,
                         disjoint_sets=0, empty_pairs=0, appearances=dict.fromkeys(classes, 0),
                         cited=dict.fromkeys(classes, 0))
              for name in ('all_packets', 'gap_packets')}
    day, previous, seen = None, None, {}
    for at, packet in sorted(by_time.items()):
        current_day = at.astimezone(ny).date()
        if current_day != day:
            day, previous, seen = current_day, None, {}
        ctx = packet['context']
        current = {item['id']: item for item in ctx['news']}
        cited = set(packet['proposal']['news_ids'])
        if previous is None:
            relation = 'first_packets'
        elif not current or not previous:
            relation = 'empty_pairs'
        elif current.keys() == previous:
            relation = 'identical_sets'
        elif previous.isdisjoint(current):
            relation = 'disjoint_sets'
        else:
            relation = 'partial_overlap'
        selected = [groups['all_packets']]
        if ctx['news_health']['coverage_gap']:
            selected.append(groups['gap_packets'])
        for group in selected:
            group['packets'] += 1
            group[relation] += 1
            for key, item in current.items():
                kind = 'first'
                if key in seen:
                    kind = 'immediate' if key in previous else 'return'
                    kind += '_same' if item == seen[key] else '_changed'
                group['appearances'][kind] += 1
                group['cited'][kind] += key in cited
        previous = set(current)
        seen.update(current)
    return dict(status='measured', **groups)


def retention_bounds(newer_citations, tied_citations, tied, slots):
    """Lower bound counts slots that cannot all be filled with uncited IDs."""
    if not 0 <= tied_citations <= slots <= tied or newer_citations < 0:
        raise ValueError('invalid_boundary_counts')
    guaranteed = newer_citations + (tied_citations if slots == tied else 0)
    return (guaranteed, newer_citations + max(0, slots - (tied - tied_citations)),
            newer_citations + tied_citations)


def _citation_bounds(archive, packets):
    """Vary only the order of ID selection within the last observation group."""
    groups = {name: Counter(packets=0, boundary_ties=0, citing_packets=0, saved=0,
                            individually_guaranteed=0, individually_replaceable=0,
                            minimum_retained=0, maximum_retained=0,
                            packets_losing_some=0, packets_losing_all=0)
              for name in ('all_packets', 'gap_packets')}
    for packet in packets:
        ctx = packet['context']
        cited = set(packet['proposal']['news_ids'])
        items = ctx['news']
        # The verified packet already has the newest eligible IDs in rank order.
        # Only a full packet can have excluded IDs tied for its final slot.
        slots = tied = tied_citations = 0
        if len(items) == 8:
            at = timestamp(ctx['as_of'])
            lo = (at - timedelta(hours=4), 0)
            boundary = timestamp(items[-1]['first_observed_at'])
            included = {item['id'] for item in items if timestamp(item['first_observed_at']) == boundary}
            slots, tied_citations = len(included), len(cited & included)
            # Count distinct eligible IDs, even if several revisions share a poll.
            for versions in archive.values():
                latest = max((seen for seen, _, _, publication in versions
                              if lo <= publication <= (at, 0) and boundary <= seen <= at), default=None)
                tied += latest == boundary
        fixed, low, high = retention_bounds(len(cited) - tied_citations, tied_citations, tied, slots)
        for group in ('all_packets', 'gap_packets'):
            if group == 'gap_packets' and not ctx['news_health']['coverage_gap']:
                continue
            groups[group].update(packets=1, boundary_ties=int(tied > slots), citing_packets=int(bool(cited)),
                                 saved=len(cited), individually_guaranteed=fixed,
                                 individually_replaceable=high - fixed, minimum_retained=low,
                                 maximum_retained=high, packets_losing_some=int(low < high),
                                 packets_losing_all=int(low == 0 < high))
    return groups


def _freshness(archive, packets):
    """Measure the three clocks of the saved revisions without choosing among ties."""
    names = ('all', 'published', 'updated', 'observed', 'observed_older_publication',
             'updated_older_publication', 'observed_older_update', 'older_on_all_clocks')
    groups = {group: {name: dict(appearances=0, articles=set(), packets=set(), cited=0)
                      for name in names}
              for group in ('all_packets', 'gap_packets')}
    for index, packet in enumerate(packets):
        ctx = packet['context']
        cutoff = timestamp(ctx['as_of'])
        start = (cutoff - timedelta(hours=4), 0)
        lower = (cutoff - timedelta(minutes=15), 0)
        cited = set(packet['proposal']['news_ids'])
        subsets = [groups['all_packets']]
        if ctx['news_health']['coverage_gap']:
            subsets.append(groups['gap_packets'])
        for item in ctx['news']:
            key = item['id']
            matches = [(seen, update, publication)
                       for seen, update, projected, publication in archive[key]
                       if projected == item and start <= publication <= (cutoff, 0) and seen <= cutoff]
            if len(matches) != 1:
                raise ValueError('ambiguous_saved_revision')
            seen, update, publication = matches[0]
            # The revision validator already requires publication <= update <= observation.
            published = publication >= lower
            updated = update >= lower
            observed = (seen, 0) >= lower
            flags = dict(all=True, published=published, updated=updated, observed=observed,
                         observed_older_publication=observed and not published,
                         updated_older_publication=updated and not published,
                         observed_older_update=observed and not updated,
                         older_on_all_clocks=not observed)
            for subset in subsets:
                for name, include in flags.items():
                    if include:
                        row = subset[name]
                        row['appearances'] += 1
                        row['articles'].add(key)
                        row['packets'].add(index)
                        row['cited'] += key in cited
    for subset in groups.values():
        for row in subset.values():
            for field in ('articles', 'packets'):
                row[field] = len(row[field])
    return groups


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
                _, updated, projected, _ = choices[0]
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
