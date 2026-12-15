"""Synthetic, injected page responses only. No feed or API credentials."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json

import pytest

from cash_cow.packet_research.capture import save_capture
from cash_cow.packet_research.news_receipts import capture_poll, revisions_at
from cash_cow.packet_research.news_selection import select

NOW = datetime(2026, 12, 15, 8, tzinfo=timezone.utc)
SECOND = timedelta(seconds=1)


def article(name="first", changed=5):
    return {
        "id": 123,
        "headline": name,
        "created_at": (NOW - 30 * SECOND).isoformat(),
        "updated_at": (NOW - changed * SECOND).isoformat(),
        "content": "BODY_MARKER",
        "images": ["IMAGE_MARKER"],
    }


def page(items, cursor=None):
    return {"news": items, "next_page_token": cursor}


def collect(pages, origin=NOW):
    pages = iter(pages)
    times = iter([origin] + [origin + i * SECOND for i in range(6)])
    ticks = iter(range(6))
    calls = []

    def reader(start, end, token):
        calls.append((start, end, token))
        return next(pages)

    result = capture_poll(reader, wall=lambda: next(times), monotonic=lambda: next(ticks))
    return result, calls


def store(root, record):
    return root / (save_capture(record, root) + ".json")


def test_cutoff_across_pages_excludes_later_revision_and_private_fields(tmp_path):
    first, correction = article(), article("correction", changed=2)
    record, calls = collect([page([first], "CURSOR_MARKER"), page([first, correction])])
    start = NOW - timedelta(minutes=15)
    assert calls == [(start, NOW, None), (start, NOW, "CURSOR_MARKER")]
    path = store(tmp_path, record)
    assert "MARKER" not in path.read_text()
    before = revisions_at([path], NOW)
    assert not before.revisions and before.pages_received == before.polls_awaiting_pages == 0
    middle = revisions_at([path], NOW + SECOND)
    assert (middle.pages_received, middle.polls_awaiting_pages) == (1, 1)
    assert len(middle.revisions) == 1
    assert middle.revisions[0].received_at == NOW + SECOND
    final = revisions_at([path], NOW + 3 * SECOND)
    assert (final.pages_received, final.polls_awaiting_pages) == (2, 0)
    assert len(final.revisions) == 2
    assert select(final.revisions, NOW + SECOND) == middle.revisions
    assert select(final.revisions, NOW + 3 * SECOND)[0].received_at == NOW + 3 * SECOND


def test_repeated_poll_cannot_refresh_a_revision(tmp_path):
    earlier, _ = collect([page([article()])])
    later, _ = collect([page([article()])], NOW + 300 * SECOND)
    a, b = store(tmp_path, earlier), store(tmp_path, later)
    cutoff = NOW + 400 * SECOND
    copy = store(tmp_path / "copy", earlier)
    view = revisions_at([b, a, a, copy], cutoff)
    assert view == revisions_at([a, b], cutoff)
    assert view.pages_received == 2 and len(view.revisions) == 1
    assert view.revisions[0].received_at == NOW + SECOND


def test_empty_page_and_truncation_are_visible(tmp_path):
    record, calls = collect([page([], str(i)) for i in range(4)])
    assert record["truncated"] and len(calls) == 3
    view = revisions_at([store(tmp_path, record)], NOW + 5 * SECOND)
    assert not view.revisions
    assert view.pages_received == 3 and view.polls_awaiting_pages == 1


@pytest.mark.parametrize(
    "broken",
    [
        [page([], "A"), page([], "A")],
        [page([], 0)],
        [page([], "")],
        [page(None)],
        [page([article()] * 51)],
        [page([article(changed=-1)])],
        [page([article(changed=35)])],
        [page([article(changed=901)])],
        [page([dict(article(), id=False)])],
        [page([dict(article(), updated_at="2026-12-15T08:00:00.0000001Z")])],
    ],
)
def test_bad_responses_never_create_valid_polls(broken):
    with pytest.raises(ValueError):
        collect(broken)


@pytest.mark.parametrize("mutation", ["digest", "overlap", "elapsed", "truncated", "extra", "removed"])
def test_inconsistent_receipt_rejected_even_after_file_rehash(tmp_path, mutation):
    record, _ = collect([page([article()], "A"), page([])])
    a, b = record["pages"]
    if mutation == "digest":
        a["payload"]["news"][0]["headline"] = "replacement"
    elif mutation == "overlap":
        b["request_started_at"] = NOW.isoformat()
        b["elapsed_seconds"] = 3
    elif mutation == "elapsed":
        b["elapsed_seconds"] = 8
    elif mutation == "truncated":
        record["truncated"] = True
    elif mutation == "extra":
        record["pages"].append(deepcopy(b))
    else:
        record["pages"].pop()
        record["truncated"] = True
    with pytest.raises(ValueError):
        revisions_at([store(tmp_path, record)], NOW + SECOND * 10)


def test_tampering_or_ambiguous_json_cannot_be_replayed(tmp_path):
    record, _ = collect([page([])])
    path = store(tmp_path, record)
    raw = json.dumps(record).replace('{"schema":', '{"schema": "invalid", "schema":', 1).encode()
    path.write_bytes(raw)
    with pytest.raises(ValueError, match="hash_mismatch"):
        revisions_at([path], NOW)
    new = tmp_path / (hashlib.sha256(raw).hexdigest() + ".json")
    new.write_bytes(raw)
    with pytest.raises(ValueError, match="duplicate_field"):
        revisions_at([new], NOW)
