"""Exact eligibility boundaries for offline packet evidence."""

from datetime import datetime, timedelta
import re

_CLOCK = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}"
    r"(?::[0-9]{2}(?:[.,](?P<fraction>[0-9]+))?)?(?:Z|[+-][0-9]{2}:?[0-5][0-9])"
)


def _parts(value):
    match = _CLOCK.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise ValueError("invalid_evidence_clock")
    # fromisoformat floors fractional seconds to microseconds. Retain the
    # discarded part separately so it can never silently pass a boundary.
    fraction = match["fraction"] or ""
    return datetime.fromisoformat(value.replace("Z", "+00:00")), fraction[6:].rstrip("0")


def timestamp(value):
    """Local records and minute labels must be exactly representable."""
    instant, tail = _parts(value)
    if tail:
        raise ValueError("inexact_evidence_clock")
    return instant


def provider_timestamp(value):
    """Comparable pair of timezone-aware microsecond instant and remaining nanoseconds."""
    instant, tail = _parts(value)
    if len(tail) > 3:
        raise ValueError("inexact_provider_clock")
    return instant, int(tail.ljust(3, "0"))


def broker_clock_matches(value, received):
    """Check the inclusive ten-second tolerance even for nanosecond clocks."""
    instant, tail = _parts(value)
    skew = instant - received
    limit = timedelta(seconds=10)
    # The omitted fraction is positive and strictly below one microsecond.
    # It matters only at the upper boundary on the local microsecond grid.
    return -limit <= skew <= limit and not (skew == limit and tail)
