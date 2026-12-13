"""Replay the frozen selector with two fixed archive traversal orders."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from cash_cow.paper.ai import news_context
from cash_cow.paper.client import timestamp
from cash_cow.paper.packet_news_audit import audit, files, read


class MemoryFile:
    def __init__(self, path):
        self.name = path.name
        self.data = read(path).decode('utf-8')

    def read_text(self):
        return self.data


class NewsView:
    """Only vary glob order. Today's status file cannot represent past health."""
    def __init__(self, records):
        self.records = records

    def __truediv__(self, part):
        if part not in ('news', 'status.json'):
            raise ValueError('unexpected_path')
        return self

    def exists(self):
        return False

    def glob(self, pattern):
        if pattern != '*.json':
            raise ValueError('unexpected_pattern')
        return iter(self.records)


def compare(directory):
    before = audit(directory)
    if before['errors']:
        raise ValueError('unverified_archive')
    sources = list(files(directory))
    archive = [MemoryFile(p) for p in sources if p.parent.name == 'news']
    views = {'ascending': NewsView(archive), 'descending': NewsView(archive[::-1])}
    totals = Counter()
    for path in sources:
        if path.parent.name != 'ai_decisions':
            continue
        packet = json.loads(read(path))
        context = packet['context']
        at = timestamp(context['as_of'])
        original = [item['id'] for item in context['news']]
        cites = set(packet.get('proposal', {}).get('news_ids', []))
        if not cites.issubset(original):
            raise ValueError('invalid_saved_citation')
        totals['packets'] += 1
        totals['slots'] += len(original)
        totals['cited_ids_per_packet_summed'] += len(cites)
        totals['packets_citing_news'] += bool(cites)
        outputs = {}
        for name, view in views.items():
            _, rows = news_context(view, at)
            ids = [row['id'] for row in rows]
            if len(ids) != len(original) or len(set(ids)) != len(ids):
                raise ValueError('invalid_replay_size')
            outputs[name] = set(ids)
            lost = set(original) - set(ids)
            totals[name + '_membership_changed'] += bool(lost)
            totals[name + '_order_only_changed'] += not lost and ids != original
            totals[name + '_replaced'] += len(lost)
            totals[name + '_lost_citations'] += len(lost & cites)
        delta = outputs['ascending'] - outputs['descending']
        totals['between_orders_membership_changed'] += bool(delta)
        totals['between_orders_replaced'] += len(delta)
        totals['between_orders_disjoint'] += bool(original) and len(delta) == len(original)
    after = audit(directory)
    if after['manifest_sha256'] != before['manifest_sha256'] or after['errors']:
        raise ValueError('archive_changed')
    for name in ('ascending', 'descending', 'between_orders'):
        if totals[name + '_replaced'] > before['counts']['replaceable_slots']:
            raise ValueError('bound_violated')
    return {'observed_at': datetime.now(timezone.utc).isoformat(), 'counts': dict(totals),
            'archive_manifest': before['manifest_sha256'],
            'selector_file_sha256': hashlib.sha256(Path(__file__).with_name('ai.py').read_bytes()).hexdigest()}


if __name__ == '__main__':
    try:
        print(json.dumps(compare(Path('data/telemetry/paper_ai_v1')), indent=2))
    except (OSError, ValueError, KeyError, AttributeError, TypeError, ArithmeticError, RecursionError):
        print(json.dumps({'status': 'unverifiable_traversal_study'}))
        raise SystemExit(2)
