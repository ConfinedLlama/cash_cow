"""Check private saved BLS monthly schedule pages without fetching or activating anything."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import stat

from cash_cow.paper.client import timestamp
from .history import digest
from .release_plan import FAMILIES, NY, month_number, validate_roster

MAX_BYTES = 5_000_000
VOID_ELEMENTS = frozenset('area base br col embed hr img input link meta param source track wbr'.split())
NAMES = {'cpi': 'Consumer Price Index', 'empsit': 'Employment Situation',
         'ppi': 'Producer Price Index', 'realer': 'Real Earnings'}
MONTHS = ('January February March April May June July August September October November December').split()
WEEKDAYS = ('Monday Tuesday Wednesday Thursday Friday Saturday Sunday').split()
LIMITS = ('Saved-byte consistency only. Source authenticity, actual receipt/review/freeze times and '
          'protocol/code identity still require review. No collection or activation permission.')


class _MissingEvidence(ValueError):
    pass


def _text(parts):
    return ' '.join(' '.join(parts).split())


class _ListPage(HTMLParser):
    """Bounded static list-table reader, deliberately not a browser or general HTML repairer."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.table = None
        self.row = None
        self.cell = None
        self.cell_attrs = None
        self.headings = []
        self.heading = None
        self.visible = []
        self.ignored = []
        self.rows = 0

    def handle_starttag(self, tag, attrs):
        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.append(tag)
            return
        keys = [key for key, _ in attrs]
        if tag in ('head', 'script', 'style', 'template', 'noscript') or 'hidden' in keys:
            # Treat every hidden attribute state conservatively as unavailable static evidence.
            # Void elements have no end tag and must not hide following siblings.
            if tag not in VOID_ELEMENTS:
                self.ignored.append(tag)
            return
        if tag in ('table', 'tr', 'td', 'th', 'h1') and len(keys) != len(set(keys)):
            raise ValueError('ambiguous_attributes')
        if tag == 'table':
            if self.table is not None or len(self.tables) >= 64:
                raise ValueError('unsupported_table')
            self.table = []
        elif tag == 'tr' and self.table is not None:
            if self.row is not None or self.rows >= 1000:
                raise ValueError('unsupported_row')
            self.row = []
            self.rows += 1
        elif tag in ('td', 'th') and self.table is not None:
            if self.row is None or self.cell is not None or len(self.row) >= 8:
                raise ValueError('unsupported_cell')
            self.cell = []
            self.cell_attrs = (tag, dict(attrs))
        elif tag == 'h1':
            if self.heading is not None or len(self.headings) >= 32:
                raise ValueError('unsupported_heading')
            self.heading = []

    def handle_endtag(self, tag):
        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.pop()
            return
        if tag in ('td', 'th') and self.table is not None:
            if self.cell is None or self.cell_attrs[0] != tag:
                raise ValueError('unbalanced_cell')
            self.row.append((_text(self.cell), self.cell_attrs[1]))
            self.cell = self.cell_attrs = None
        elif tag == 'tr' and self.table is not None:
            if self.row is None or self.cell is not None:
                raise ValueError('unbalanced_row')
            self.table.append(self.row)
            self.row = None
        elif tag == 'table':
            if self.table is None or self.row is not None or self.cell is not None:
                raise ValueError('unbalanced_table')
            self.tables.append(self.table)
            self.table = None
        elif tag == 'h1':
            if self.heading is None:
                raise ValueError('unbalanced_heading')
            self.headings.append(_text(self.heading))
            self.heading = None

    def handle_data(self, data):
        if self.ignored:
            return
        self.visible.append(data)
        if self.cell is not None:
            self.cell.append(data)
        if self.heading is not None:
            self.heading.append(data)


def _page_rows(raw, month):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError('invalid_body')
    page = _ListPage()
    page.feed(raw.decode('utf-8-sig', errors='strict'))
    page.close()
    if page.table is not None or page.heading is not None or page.ignored:
        raise ValueError('incomplete_html')
    year, month_value = map(int, month.split('-'))
    month_headings = [heading for heading in page.headings if
                      re.fullmatch('(' + '|'.join(MONTHS) + r') \d{4}', heading)]
    if month_headings != [f'{MONTHS[month_value - 1]} {year}']:
        raise ValueError('wrong_page_month')
    # Accept the official list-page timezone statement, never a machine-local default.
    declarations = re.findall(r'\ball times\b[^.]*\.', _text(page.visible), re.I)
    if (len(declarations) != 1 or
            re.fullmatch(r'All times on calendar are Eastern Time\.', declarations[0], re.I) is None):
        raise ValueError('missing_or_ambiguous_timezone')
    tables = [table for table in page.tables if table and
              [text.casefold() for text, _ in table[0]] == ['date', 'time', 'release']]
    if len(tables) != 1:
        raise ValueError('missing_or_ambiguous_table')
    if any(attrs.get('rowspan', '1') != '1' or attrs.get('colspan', '1') != '1'
           for _, attrs in tables[0][0]):
        raise ValueError('unsupported_header_spans')
    editions = []
    for row in tables[0][1:]:
        if not row:
            continue
        if len(row) != 3 or any(attrs.get('rowspan', '1') != '1' or
                                attrs.get('colspan', '1') != '1' for _, attrs in row):
            raise ValueError('unsupported_spans')
        day_text, time_text, release_text = [value for value, _ in row]
        match = re.fullmatch(r'([A-Za-z]+), ([A-Za-z]+) (\d{1,2}), (\d{4})', day_text)
        if match is None or match[2] not in MONTHS:
            raise ValueError('invalid_date')
        day = datetime(int(match[4]), MONTHS.index(match[2]) + 1, int(match[3]))
        if day.strftime('%Y-%m') != month or WEEKDAYS[day.weekday()] != match[1]:
            raise ValueError('date_identity_mismatch')
        families = [family for family, name in NAMES.items() if name.casefold() in release_text.casefold()]
        if not families:
            continue  # For example, JOLTS or a holiday with an empty time cell.
        if len(families) != 1:
            raise ValueError('ambiguous_family')
        family = families[0]
        edition = re.fullmatch(re.escape(NAMES[family]) + r' for ([A-Za-z]+) (\d{4})', release_text)
        clock = re.fullmatch(r'(\d{1,2}):(\d{2}) (AM|PM)', time_text)
        if edition is None or edition[1] not in MONTHS or clock is None:
            raise ValueError('invalid_release_row')
        hour, minute = int(clock[1]), int(clock[2])
        if not 1 <= hour <= 12 or not 0 <= minute < 60:
            raise ValueError('invalid_clock')
        naive = day.replace(hour=hour % 12 + (12 if clock[3] == 'PM' else 0), minute=minute)
        local = naive.replace(tzinfo=NY)
        if (local.utcoffset() != naive.replace(tzinfo=NY, fold=1).utcoffset() or
                local.astimezone(timezone.utc).astimezone(NY).replace(tzinfo=None) != naive):
            raise ValueError('ambiguous_or_nonexistent_clock')
        period = f'{int(edition[2]):04}-{MONTHS.index(edition[1]) + 1:02}'
        if month_number(period) >= month_number(month):
            raise ValueError('unfinished_reference_period')
        editions.append((family, period, local.astimezone(timezone.utc)))
    return editions


def _validate(roster, pages, as_of):
    if timestamp(as_of) > datetime.now(timezone.utc):
        raise ValueError('future_observation')
    releases = validate_roster(roster, as_of)
    if pages is None or pages == {}:
        raise _MissingEvidence()
    if not isinstance(pages, dict):
        raise ValueError('invalid_pages')
    sources = {source['month']: source for source in roster['schedule_sources']}
    start = timestamp(roster['prospective_start'])
    first = month_number(start.astimezone(NY).strftime('%Y-%m'))
    last = month_number(max(when for _, _, when in releases).astimezone(NY).strftime('%Y-%m'))
    if (set(pages) != set(sources) or
            sorted(month_number(month) for month in sources) != list(range(first, last + 1))):
        raise ValueError('missing_schedule_coverage')
    rows = []
    for month, source in sorted(sources.items()):
        raw = pages[month]
        if (not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES or
                hashlib.sha256(raw).hexdigest() != source['sha256']):
            raise ValueError('source_hash_mismatch')
        rows.extend(_page_rows(raw, month))
    identities = [(family, period) for family, period, _ in rows]
    if len(identities) != len(set(identities)):
        raise ValueError('duplicate_or_revised_edition')
    counts = Counter()
    for family in FAMILIES:
        eligible = sorted((when, period) for name, period, when in rows if name == family and when >= start)
        planned = sorted((when, unit['reference_month']) for _, unit, when in releases if unit['family'] == family)
        if len(eligible) < 2 or eligible[:2] != planned:
            raise ValueError('roster_is_not_next_two_editions')
        counts[family] = len(eligible)
    return {'status': 'schedule_evidence_checks_passed', 'schema': 'release_schedule_check_v1',
            'roster_sha256': digest(roster), 'verified_units': len(releases),
            'covered_months': sorted(sources), 'eligible_rows_by_family': dict(sorted(counts.items())),
            'source_sha256': {month: source['sha256'] for month, source in sorted(sources.items())},
            'limits': LIMITS}


def validate_schedule_evidence(roster, pages, as_of):
    """Validate bytes keyed by YYYY-MM, returning sanitized metadata or a fixed error."""
    try:
        return _validate(roster, pages, as_of)
    except _MissingEvidence:
        raise ValueError('missing_schedule_evidence') from None
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, IndexError, RecursionError):
        raise ValueError('invalid_release_schedule_evidence') from None


def _read_private_file(path):
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, 'O_NOFOLLOW', 0)
    if path.is_symlink():
        raise ValueError('symlink_input')
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= MAX_BYTES:
            raise ValueError('invalid_file')
        raw = stream.read(MAX_BYTES + 1)
        after = os.fstat(stream.fileno())
    identity = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)
    if identity(before) != identity(after) or len(raw) != before.st_size:
        raise ValueError('changed_file')
    return raw


def _unique_pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError('duplicate_key')
        value[key] = item
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--roster', required=True, type=Path)
    parser.add_argument('--as-of', required=True)
    parser.add_argument('--schedule', action='append', default=[], metavar='YYYY-MM=PRIVATE_HTML_PATH')
    args = parser.parse_args()
    try:
        raw_roster = _read_private_file(args.roster)
        roster = json.loads(raw_roster, object_pairs_hook=_unique_pairs)
        paths, pages = {}, {}
        for item in args.schedule:
            month, filename = item.split('=', 1)
            month_number(month)
            if month in paths:
                raise ValueError('duplicate_page')
            paths[month] = Path(filename)
            pages[month] = _read_private_file(paths[month])
        result = validate_schedule_evidence(roster, pages, args.as_of)
        if (_read_private_file(args.roster) != raw_roster or
                any(_read_private_file(paths[month]) != raw for month, raw in pages.items())):
            raise ValueError('changed_inputs')
        result['roster_file_sha256'] = hashlib.sha256(raw_roster).hexdigest()
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError) as error:
        label = 'missing_schedule_evidence' if str(error) == 'missing_schedule_evidence' else 'invalid_release_schedule_evidence'
        print(json.dumps({'status': 'review_required', 'issues': [label]}))
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
