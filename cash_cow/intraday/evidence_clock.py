"""Timezone-aware nanosecond timestamps for retrospective market evidence."""
from datetime import datetime
import re

import pandas as pd

# pandas can silently discard digits beyond nanoseconds, moving a request
# boundary or a trade onto the wrong side of an inclusive start.
_TIMESTAMP = re.compile(
    r'[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}'
    r'(?::[0-9]{2}(?:\.[0-9]{1,9})?)?(?:Z|[+-](?:[01][0-9]|2[0-3]):?[0-5][0-9])'
)


def instant(value):
    if not isinstance(value, datetime) and (not isinstance(value, str) or not _TIMESTAMP.fullmatch(value)):
        raise ValueError('Invalid evidence timestamp')
    at = pd.Timestamp(value)
    if pd.isna(at) or at.tz is None:
        raise ValueError('Evidence timestamp requires a timezone')
    return at
