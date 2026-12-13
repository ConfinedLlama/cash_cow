"""Synthetic order sensitivity controls for the frozen selector."""
import json

import pytest

from cash_cow.paper.news_order_study import compare
from test_packet_news_audit import packet, story


@pytest.mark.parametrize('pool,changes,disjoint', [(8, 0, 0), (10, 2, 0), (16, 8, 1)])
def test_known_overlap_and_citation_bounds(tmp_path, pool, changes, disjoint):
    rows = [story(tmp_path, k) for k in range(pool)]
    packet(tmp_path, rows[:8])
    path = tmp_path/'ai_decisions'/'fixture.json'
    record = json.loads(path.read_text())
    record['proposal'] = dict(news_ids=['0', '0'])
    path.write_text(json.dumps(record))
    before = {p: p.read_bytes() for p in tmp_path.rglob('*.json')}
    counts = compare(tmp_path)['counts']
    assert counts['between_orders_replaced'] == changes
    assert counts['between_orders_disjoint'] == disjoint
    assert counts['cited_ids_per_packet_summed'] == 1
    if disjoint:
        assert counts['ascending_lost_citations'] + counts['descending_lost_citations'] == 1
    assert before == {p: p.read_bytes() for p in tmp_path.rglob('*.json')}


def test_order_cannot_displace_an_earlier_rank_or_admit_later_news(tmp_path):
    rows = [story(tmp_path, k, minutes=k) for k in range(10)]
    story(tmp_path, 100, minutes=-1)
    packet(tmp_path, rows[:8])
    counts = compare(tmp_path)['counts']
    for key in ('ascending', 'descending', 'between_orders'):
        assert counts[key + '_membership_changed'] == 0
        assert counts[key + '_replaced'] == 0
