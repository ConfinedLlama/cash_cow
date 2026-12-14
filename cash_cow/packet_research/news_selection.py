"""Reproducible selection for offline research. No default receipt clock."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import re


VERSION = 'news_selection_v1'


def utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError('aware_time_required')
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class Revision:
    article_id: str
    digest: str
    published_at: datetime
    updated_at: datetime
    received_at: datetime

    def __post_init__(self):
        if not isinstance(self.article_id, str) or not self.article_id.strip():
            raise ValueError('invalid_article_id')
        if not isinstance(self.digest, str) or not re.fullmatch('[0-9a-f]{64}', self.digest):
            raise ValueError('invalid_revision_digest')
        for name in ('published_at', 'updated_at', 'received_at'):
            object.__setattr__(self, name, utc(getattr(self, name)))
        if not self.published_at <= self.updated_at <= self.received_at:
            raise ValueError('invalid_chronology')


def _tie_key(row):
    # The tie break never uses the headline, outcome, path or ingestion order.
    return hashlib.sha256(row.article_id.encode('utf-8')).digest(), row.article_id


def select(revisions, as_of):
    """Return up to eight ordered revision identities available at the cutoff."""
    cutoff = utc(as_of)
    start = cutoff - timedelta(hours=4)
    latest, conflicts = {}, set()
    for row in revisions:
        if not isinstance(row, Revision):
            raise ValueError('invalid_revision')
        if row.published_at < start or row.received_at > cutoff:
            continue
        key = row.article_id
        existing = latest.get(key)
        rank = (row.received_at, row.updated_at)
        if existing is None or rank > (existing.received_at, existing.updated_at):
            latest[key] = row
            conflicts.discard(key)
        elif rank == (existing.received_at, existing.updated_at) and row != existing:
            conflicts.add(key)
    if conflicts:
        raise ValueError('unresolved_latest_revision')
    # Sort the secondary key first. Stable sort retains it within a receipt batch.
    ordered = sorted(latest.values(), key=_tie_key)
    ordered.sort(key=lambda row: row.received_at, reverse=True)
    return tuple(ordered[:8])
