"""Offline research support for bounded, independently timed news pages.

Only the caller can supply a page reader. Nothing runs on import or on a timer.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import re
import time

from cash_cow.paper.client import iso
from cash_cow.paper.news_evidence import decode, read, valid_id
from .capture import encoded, timed_read
from .news_selection import Revision, utc
from .receipts import validate_receipt

SCHEMA = "news_page_receipts_v1"
FIELDS = ("id", "headline", "url", "source", "symbols", "created_at", "updated_at")
PAGE_LIMIT = 3
WINDOW = timedelta(minutes=15)


def _instant(value):
    # Never truncate evidence from the far side of a decision boundary.
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
        r"(?:\.[0-9]{1,6}0*)?(?:Z|[+-][0-9]{2}:[0-5][0-9])",
        value,
    ):
        raise ValueError("invalid_news_clock")
    return utc(datetime.fromisoformat(value.replace("Z", "+00:00")))


def _digest(data):
    return hashlib.sha256(encoded(data)).hexdigest()


def _validate(record):
    """Check the entire poll, then retain the earliest page for each revision."""
    if (
        set(record) != {"schema", "execution_enabled", "window_end", "pages", "truncated"}
        or record["schema"] != SCHEMA
        or record["execution_enabled"] is not False
    ):
        raise ValueError("invalid_news_capture")
    pages = record["pages"]
    if not isinstance(pages, list) or not 1 <= len(pages) <= PAGE_LIMIT:
        raise ValueError("invalid_page_count")
    end = previous = _instant(record["window_end"])
    first = {}
    for index, page in enumerate(pages):
        start = _instant(page["request_started_at"])
        received = _instant(page["received_at"])
        validate_receipt(page, received)
        if start < previous:
            raise ValueError("overlapping_news_requests")
        previous = received
        payload = page["payload"]
        items = payload["news"]
        more = payload["has_more"]
        if (
            set(payload) != {"news", "has_more"}
            or not isinstance(items, list)
            or len(items) > 50
            or type(more) is not bool
        ):
            raise ValueError("invalid_news_page")
        if index + 1 < len(pages) and not more:
            raise ValueError("page_after_end")
        for item in items:
            if (
                set(item) != set(FIELDS)
                or not valid_id(item["id"])
                or not isinstance(item["headline"], str)
                or not item["headline"].strip()
            ):
                raise ValueError("invalid_news_item")
            updated = _instant(item["updated_at"])
            if not end - WINDOW <= updated <= end:
                raise ValueError("outside_news_window")
            row = Revision(
                str(item["id"]).strip(), _digest(item), _instant(item["created_at"]), updated, received
            )
            first.setdefault(row.digest, row)
    if (more and len(pages) < PAGE_LIMIT) or record["truncated"] is not more:
        raise ValueError("inconsistent_page_chain")
    return tuple(first.values())


def capture_poll(news_page, *, wall=lambda: datetime.now(timezone.utc), monotonic=time.monotonic):
    """Read up to three pages. Never persist cursors, bodies or credentials."""
    end = utc(wall())
    pages, seen = [], set()
    cursor = None
    for _ in range(PAGE_LIMIT):

        def fetch():
            nonlocal cursor
            response = news_page(end - WINDOW, end, cursor)
            items = response["news"]
            if not isinstance(items, list) or len(items) > 50:
                raise ValueError("invalid_news_page")
            cursor = response.get("next_page_token")
            if cursor is not None:
                if not isinstance(cursor, str) or not cursor.strip() or cursor in seen:
                    raise ValueError("invalid_pagination")
                seen.add(cursor)
            return {
                "news": [{k: item.get(k) for k in FIELDS} for item in items],
                "has_more": cursor is not None,
            }

        page = timed_read(fetch, wall, monotonic)
        pages.append(page)
        if cursor is None:
            break
    record = {
        "schema": SCHEMA,
        "execution_enabled": False,
        "window_end": iso(end),
        "pages": pages,
        "truncated": cursor is not None,
    }
    _validate(record)
    return record


@dataclass(frozen=True)
class NewsEvidence:
    revisions: tuple[Revision, ...]
    pages_received: int
    polls_awaiting_pages: int


def revisions_at(paths, as_of):
    """Verify content-addressed poll files and return only receipts through as_of."""
    cutoff = utc(as_of)
    earliest = {}
    received = awaiting = 0
    verified = set()
    for path in paths:
        raw = read(path)
        if path.name != hashlib.sha256(raw).hexdigest() + ".json":
            raise ValueError("news_capture_hash_mismatch")
        if path.name in verified:
            continue
        verified.add(path.name)
        record = decode(raw)
        for row in _validate(record):
            if row.received_at <= cutoff:
                old = earliest.get(row.digest)
                if old is None or row.received_at < old.received_at:
                    earliest[row.digest] = row
        visible = [p for p in record["pages"] if _instant(p["received_at"]) <= cutoff]
        received += len(visible)
        if visible and visible[-1]["payload"]["has_more"]:
            awaiting += 1
    ordered = sorted(earliest.values(), key=lambda r: (r.received_at, r.digest))
    return NewsEvidence(tuple(ordered), received, awaiting)
