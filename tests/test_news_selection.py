from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
from itertools import permutations
import random
from zoneinfo import ZoneInfo

import pytest

from cash_cow.packet_research.news_selection import Revision, select

NOW = datetime(2024, 5, 6, 14, tzinfo=timezone.utc)
SECOND = timedelta(seconds=1)


def item(key, age=0):
    return Revision(str(key), hashlib.sha256(f'body {key}'.encode()).hexdigest(),
                    NOW-timedelta(hours=1), NOW-60*SECOND, NOW-age*SECOND)


def test_independent_of_file_order_and_text_at_eighth_place():
    rows = [item(k) for k in range(128)]
    expected = sorted(rows, key=lambda x: hashlib.sha256(x.article_id.encode()).hexdigest())[:8]
    for seed in range(20):
        random.Random(seed).shuffle(rows)
        assert select(rows, NOW) == tuple(expected)
    changed = [replace(row, digest='a'*64) for row in rows]
    assert [r.article_id for r in select(changed, NOW)] == [r.article_id for r in expected]


def test_four_hour_boundary_receipt_and_no_future_revision():
    edge = replace(item(1), published_at=NOW-timedelta(hours=4))
    older = replace(item(2), published_at=edge.published_at-timedelta(microseconds=1))
    future = replace(edge, digest='f'*64, received_at=NOW+timedelta(microseconds=1))
    assert select([future, older, edge, edge], NOW) == (edge,)
    assert select([future, older, edge], NOW+SECOND) == ()
    assert select([], NOW) == ()


def test_most_recent_receipt_wins_then_latest_source_update():
    first = item(1, 3)
    second = replace(first, digest='f'*64, received_at=NOW)
    third = replace(second, digest='b'*64, updated_at=NOW-SECOND)
    for seq in permutations([first, second, third, item(2, 1)]):
        assert select(seq, NOW) == (third, item(2, 1))
        assert select(seq, NOW-SECOND) == (item(2, 1), first)


def test_conflict_handling_is_independent_of_iteration_order():
    a = item(1, 2)
    b = replace(a, digest='f'*64)
    c = replace(a, digest='c'*64, received_at=NOW)
    for seq in permutations([a, b, c]):
        with pytest.raises(ValueError, match='unresolved_latest'):
            select(seq, NOW-SECOND)
        assert select(seq, NOW) == (c,)


def test_fall_back_uses_instants_instead_of_ambiguous_local_time():
    first = datetime(2024, 11, 3, 1, 30, tzinfo=ZoneInfo('America/New_York'))
    later = first.replace(fold=1)
    row = Revision('one', 'a'*64, first, first, later)
    assert select([row], first) == ()
    assert select([row], later) == (row,)


@pytest.mark.parametrize('change', [
    dict(article_id=' '), dict(digest='bad'), dict(published_at=NOW),
    dict(received_at=NOW-61*SECOND), dict(updated_at=NOW.replace(tzinfo=None)),
])
def test_rejects_bad_identity_and_timing(change):
    with pytest.raises(ValueError):
        replace(item(1), **change)
    with pytest.raises(ValueError):
        select([item(1)], NOW.replace(tzinfo=None))
