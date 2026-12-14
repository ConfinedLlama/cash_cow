"""Synthetic list pages and CLI checks, not captured BLS data or a prospective roster."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import subprocess
import sys
from zoneinfo import ZoneInfo

import pytest

from cash_cow.packet_research.release_plan import build_plan
from cash_cow.packet_research.release_schedule import NAMES, validate_schedule_evidence

AS_OF = '2026-04-01T00:00:00Z'


def row(day, title, clock='08:30 AM'):
    return (f'<tr><td class="date-cell"><span>{day:%A},</span> {day:%B %d, %Y}</td>'
            f'<td>{clock}</td><td><a href="/release">{title}</a></td></tr>')


def fixture():
    pages, sources, units = {}, [], []
    for month in (2, 3):
        rows = []
        for family, day in [('empsit', 6), ('cpi', 10), ('realer', 10), ('ppi', 12)]:
            local = datetime(2026, month, day, 8, 30, tzinfo=ZoneInfo('America/New_York'))
            period = f'2026-{month - 1:02}'
            title = f'{NAMES[family]} for {datetime(2026, month - 1, 1):%B %Y}'
            rows.append(row(local, title))
            units.append({'family': family, 'reference_month': period,
                          'scheduled_at': local.astimezone(timezone.utc).isoformat(),
                          'eastern_at': local.isoformat(),
                          'archive_url': f'https://www.bls.gov/news.release/archives/{family}_{month:02}{day:02}2026.htm',
                          'rolling_url': f'https://www.bls.gov/news.release/{family}.nr0.htm',
                          'schedule_sha256': ''})
        rows.insert(0, row(datetime(2026, month, 3), 'Job Openings and Labor Turnover Survey for December 2025', '10:00 AM'))
        rows.append(row(datetime(2026, month, 20), 'Synthetic Holiday', ''))
        html = ('<!DOCTYPE html><html><head><title>Schedule</title></head><body>'
                '<nav><table><tr><td>Navigation</td></tr></table></nav>'
                f'<h1>{datetime(2026, month, 1):%B %Y}</h1>'
                '<table class="release-list"><thead><tr><th>Date</th><th>Time</th><th>Release</th></tr></thead>'
                '<tbody>' + ''.join(rows) + '</tbody></table>'
                '<p>NOTE: All times on calendar are Eastern Time.</p></body></html>')
        key = f'2026-{month:02}'
        pages[key] = html.encode()
        sources.append({'month': key, 'url': f'https://www.bls.gov/schedule/2026/{month:02}_sched_list.htm',
                        'sha256': '', 'received_at': '2026-01-20T00:00:00Z',
                        'reviewed_at': '2026-01-20T00:01:00Z'})
    roster = {'schema': 'release_roster_v1', 'protocol_id': 'release_capture_protocol_v1',
              'protocol_sha256': 'a' * 64, 'code_sha256': 'b' * 64,
              'frozen_at': '2026-01-20T01:00:00Z', 'prospective_start': '2026-02-01T00:00:00-05:00',
              'schedule_sources': sources, 'units': units}
    rehash(roster, pages)
    return roster, pages


def rehash(roster, pages):
    for source in roster['schedule_sources']:
        source['sha256'] = hashlib.sha256(pages[source['month']]).hexdigest()
    hashes = {source['month']: source['sha256'] for source in roster['schedule_sources']}
    for unit in roster['units']:
        unit['schedule_sha256'] = hashes[unit['eastern_at'][:7]]


def files(tmp_path, roster, pages):
    roster_path = tmp_path / 'roster.json'
    roster_path.write_text(json.dumps(roster))
    args = ['--roster', str(roster_path), '--as-of', AS_OF]
    for month, raw in pages.items():
        path = tmp_path / f'{month}.html'
        path.write_bytes(raw)
        args.extend(['--schedule', f'{month}={path}'])
    return args


def run_cli(args):
    script = """import socket
def forbidden(*a, **k): raise AssertionError("network forbidden")
socket.socket.connect = forbidden
socket.create_connection = forbidden
from cash_cow.packet_research.release_schedule import main
raise SystemExit(main())
"""
    return subprocess.run([sys.executable, '-c', script, *args], text=True, capture_output=True)


def assert_rejected(result, label='invalid_release_schedule_evidence'):
    assert result.returncode == 2
    assert not result.stderr
    assert json.loads(result.stdout) == {'status': 'review_required', 'issues': [label]}
    assert 'PRIVATE_MARKER' not in result.stdout


def test_cli_checks_realistic_list_rows_and_dst_without_network(tmp_path):
    roster, pages = fixture()
    original = deepcopy(roster)
    result = run_cli(files(tmp_path, roster, pages))
    assert result.returncode == 0, result.stderr
    result = json.loads(result.stdout)
    assert result['status'] == 'schedule_evidence_checks_passed'
    assert result['verified_units'] == 8
    assert result['covered_months'] == ['2026-02', '2026-03']
    assert result['eligible_rows_by_family'] == dict.fromkeys(NAMES, 2)
    assert any(unit['scheduled_at'] == '2026-03-10T12:30:00+00:00' for unit in roster['units'])
    assert roster == original


def test_inline_markup_entities_bom_and_whitespace_are_normalized():
    roster, pages = fixture()
    for month, raw in pages.items():
        raw = raw.replace(b'Consumer Price Index', b'Consumer&nbsp;<strong>Price</strong>\n Index')
        raw = raw.replace(b'08:30 AM', b'08:30&#160;AM')
        pages[month] = b'\xef\xbb\xbf' + raw
    rehash(roster, pages)
    assert validate_schedule_evidence(roster, pages, AS_OF)['verified_units'] == 8


@pytest.mark.parametrize('case', ['table', 'ancestor', 'clock', 'timezone', 'heading',
                                  'row', 'cell', 'false_value', 'until_found'])
def test_hidden_required_evidence_cannot_validate_a_roster(tmp_path, case):
    roster, pages = fixture()
    raw = pages['2026-02']
    if case in ('table', 'false_value', 'until_found'):
        value = {'table': b'hidden', 'false_value': b'hidden="false"',
                 'until_found': b'hidden="until-found"'}[case]
        raw = raw.replace(b'<table class="release-list">',
                          b'<table ' + value + b' class="release-list">')
    elif case == 'ancestor':
        raw = raw.replace(b'<table class="release-list">', b'<div hidden><table class="release-list">')
        raw = raw.replace(b'</tbody></table>', b'</tbody></table></div>')
    elif case == 'clock':
        raw = raw.replace(b'08:30 AM', b'<span hidden>08:30 AM</span>')
    elif case == 'timezone':
        raw = raw.replace(b'<p>NOTE:', b'<p hidden>NOTE:')
    elif case == 'heading':
        raw = raw.replace(b'<h1>', b'<h1 hidden>')
    elif case == 'row':
        raw = raw.replace(b'<tbody><tr>', b'<tbody><tr hidden>')
        raw = raw.replace(b'<tr><td class="date-cell"><span>Friday,',
                          b'<tr hidden><td class="date-cell"><span>Friday,')
    else:
        raw = raw.replace(b'<td>08:30 AM</td>', b'<td hidden>08:30 AM</td>')
    pages['2026-02'] = raw + b'<!-- PRIVATE_MARKER -->'
    rehash(roster, pages)
    assert_rejected(run_cli(files(tmp_path, roster, pages)))


def test_hidden_alternatives_do_not_conflict_with_visible_evidence(tmp_path):
    roster, pages = fixture()
    hidden = (b'<div hidden><div><div>Nested hidden navigation</div></div>'
              b'<h1>January 2026</h1><p>All times on calendar are Pacific Time.</p>'
              b'<table><tr><th>Date</th><th>Time</th><th>Release</th></tr></table></div>')
    pages['2026-02'] = pages['2026-02'].replace(b'<body>', b'<body>' + hidden)
    rehash(roster, pages)
    result = run_cli(files(tmp_path, roster, pages))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['verified_units'] == 8


def test_hidden_void_elements_do_not_suppress_following_schedule(tmp_path):
    roster, pages = fixture()
    voids = 'area base br col embed hr img input link meta param source track wbr'.split()
    markup = ''.join(f'<{tag} hidden>' for tag in voids).encode()
    pages['2026-02'] = pages['2026-02'].replace(b'<body>', b'<body>' + markup)
    rehash(roster, pages)
    result = run_cli(files(tmp_path, roster, pages))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['verified_units'] == 8


def test_planner_accepts_assertions_but_schedule_cli_rejects_wrong_clock(tmp_path):
    roster, pages = fixture()
    roster['units'][0]['scheduled_at'] = '2026-02-06T14:30:00+00:00'
    roster['units'][0]['eastern_at'] = '2026-02-06T09:30:00-05:00'
    assert build_plan(roster, AS_OF)['planned_attempts'] == 128
    assert_rejected(run_cli(files(tmp_path, roster, pages)))


def test_earlier_eligible_edition_cannot_be_skipped(tmp_path):
    roster, pages = fixture()
    extra = row(datetime(2026, 2, 3), 'Consumer Price Index for December 2025')
    pages['2026-02'] = pages['2026-02'].replace(b'<tbody>', ('<tbody>' + extra).encode())
    rehash(roster, pages)
    assert build_plan(roster, AS_OF)['planned_attempts'] == 128
    assert_rejected(run_cli(files(tmp_path, roster, pages)))


def test_rows_before_start_do_not_replace_prospective_editions():
    roster, pages = fixture()
    extra = row(datetime(2026, 2, 3), 'Consumer Price Index for December 2025')
    pages['2026-02'] = pages['2026-02'].replace(b'<tbody>', ('<tbody>' + extra).encode())
    roster['prospective_start'] = '2026-02-05T00:00:00-05:00'
    rehash(roster, pages)
    assert validate_schedule_evidence(roster, pages, AS_OF)['verified_units'] == 8


def test_a_partial_first_pre_release_minute_cannot_skip_an_edition(tmp_path):
    roster, pages = fixture()
    extra = row(datetime(2026, 2, 3), 'Consumer Price Index for December 2025')
    pages['2026-02'] = pages['2026-02'].replace(b'<tbody>', ('<tbody>' + extra).encode())
    roster['prospective_start'] = '2026-02-03T08:29:30-05:00'
    rehash(roster, pages)
    assert_rejected(run_cli(files(tmp_path, roster, pages)))


@pytest.mark.parametrize('case', ['earlier_month', 'missing_page', 'extra_page', 'hash', 'missing_evidence'])
def test_capture_and_contiguous_month_coverage_are_required(tmp_path, case):
    roster, pages = fixture()
    label = 'invalid_release_schedule_evidence'
    if case == 'earlier_month':
        roster['prospective_start'] = '2026-01-21T00:00:00Z'
    elif case == 'missing_page':
        pages.pop('2026-02')
    elif case == 'extra_page':
        pages['2026-04'] = b'PRIVATE_MARKER'
    elif case == 'hash':
        pages['2026-02'] += b'PRIVATE_MARKER'
    else:
        pages = {}
        label = 'missing_schedule_evidence'
    assert_rejected(run_cli(files(tmp_path, roster, pages)), label)


@pytest.mark.parametrize('case', ['reference', 'date', 'weekday', 'month', 'clock', 'timezone',
                                  'timezone_missing', 'timezone_script', 'timezone_conflict',
                                  'duplicate_row', 'ambiguous_family', 'heading', 'duplicate_table',
                                  'span', 'unclosed_table', 'malformed_utf8', 'unsupported_title',
                                  'header_span', 'duplicate_attribute', 'alternative_timezone',
                                  'ambiguous_heading'])
def test_invalid_or_ambiguous_html_fails_closed(tmp_path, case):
    roster, pages = fixture()
    raw = pages['2026-02']
    if case == 'reference':
        raw = raw.replace(b'Consumer Price Index for January 2026', b'Consumer Price Index for December 2025')
    elif case == 'date':
        raw = raw.replace(b'Friday,</span> February 06', b'Saturday,</span> February 07')
    elif case == 'weekday':
        raw = raw.replace(b'Friday,', b'Monday,')
    elif case == 'month':
        raw = raw.replace(b'February 06', b'March 06')
    elif case == 'clock':
        raw = raw.replace(b'08:30 AM', b'08:30 PM')
    elif case == 'timezone':
        raw = raw.replace(b'Eastern Time', b'Central Time')
    elif case == 'timezone_missing':
        raw = raw.replace(b'All times on calendar are Eastern Time.', b'PRIVATE_MARKER')
    elif case == 'timezone_script':
        raw = raw.replace(b'<p>NOTE: All times on calendar are Eastern Time.</p>',
                          b'<script>All times on calendar are Eastern Time.</script>')
    elif case == 'timezone_conflict':
        raw += b'<p>All times on calendar are Pacific Time.</p>'
    elif case == 'duplicate_row':
        raw = raw.replace(b'<tbody>', ('<tbody>' + row(datetime(2026, 2, 10), 'Consumer Price Index for January 2026')).encode())
    elif case == 'ambiguous_family':
        raw = raw.replace(b'Consumer Price Index for January 2026', b'Consumer Price Index and Real Earnings for January 2026')
    elif case == 'heading':
        raw = raw.replace(b'<h1>February 2026</h1>', b'<h1>January 2026</h1>')
    elif case == 'duplicate_table':
        raw += b'<table><tr><th>Date</th><th>Time</th><th>Release</th></tr></table>'
    elif case == 'span':
        raw = raw.replace(b'<td class="date-cell">', b'<td rowspan="2" class="date-cell">', 1)
    elif case == 'header_span':
        raw = raw.replace(b'<th>Date</th>', b'<th colspan="2">Date</th>')
    elif case == 'duplicate_attribute':
        raw = raw.replace(b'<td class="date-cell">', b'<td colspan="2" colspan="1" class="date-cell">', 1)
    elif case == 'alternative_timezone':
        raw += b'<p>All times are Pacific Time.</p>'
    elif case == 'ambiguous_heading':
        raw += b'<h1>March 2026</h1>'
    elif case == 'unclosed_table':
        raw = raw.replace(b'</tbody></table>', b'</tbody>')
    elif case == 'malformed_utf8':
        raw += b'\xff'
    elif case == 'unsupported_title':
        raw = raw.replace(b'Consumer Price Index for January 2026', b'Consumer Price Index PRIVATE_MARKER')
    pages['2026-02'] = raw
    rehash(roster, pages)
    assert_rejected(run_cli(files(tmp_path, roster, pages)))


@pytest.mark.parametrize('clock', ['00:30 AM', '13:30 PM', '08:60 AM', '08:30 AM EST'])
def test_bad_clock_never_inherits_machine_timezone(clock):
    roster, pages = fixture()
    pages['2026-02'] = pages['2026-02'].replace(b'08:30 AM', clock.encode())
    rehash(roster, pages)
    with pytest.raises(ValueError, match='^invalid_release_schedule_evidence$'):
        validate_schedule_evidence(roster, pages, AS_OF)


@pytest.mark.parametrize('case', ['symlink', 'directory', 'oversized', 'missing', 'duplicate_argument',
                                  'duplicate_json', 'deep_json'])
def test_unsafe_local_inputs_are_sanitized(tmp_path, case):
    roster, pages = fixture()
    args = files(tmp_path, roster, pages)
    path = tmp_path / '2026-02.html'
    if case == 'symlink':
        target = tmp_path / 'PRIVATE_MARKER'
        path.rename(target)
        path.symlink_to(target)
    elif case == 'directory':
        path.unlink()
        path.mkdir()
    elif case == 'oversized':
        path.write_bytes(b'x' * 5_000_001)
    elif case == 'missing':
        path.unlink()
    elif case == 'duplicate_argument':
        args.extend(['--schedule', f'2026-02={path}'])
    elif case == 'duplicate_json':
        (tmp_path / 'roster.json').write_text('{"PRIVATE_MARKER":0,"PRIVATE_MARKER":1}')
    elif case == 'deep_json':
        (tmp_path / 'roster.json').write_text('[' * 2000 + '0' + ']' * 2000)
    assert_rejected(run_cli(args))


def test_observed_input_change_is_rejected(tmp_path, monkeypatch, capsys):
    from cash_cow.packet_research import release_schedule
    roster, pages = fixture()
    args = files(tmp_path, roster, pages)
    original = release_schedule._read_private_file
    counts = {}
    def changing(path):
        counts[path] = counts.get(path, 0) + 1
        raw = original(path)
        return raw + b'PRIVATE_MARKER' if path.suffix == '.html' and counts[path] > 1 else raw
    monkeypatch.setattr(release_schedule, '_read_private_file', changing)
    monkeypatch.setattr(sys, 'argv', ['release_schedule', *args])
    assert release_schedule.main() == 2
    captured = capsys.readouterr()
    assert not captured.err and 'PRIVATE_MARKER' not in captured.out
    assert json.loads(captured.out)['status'] == 'review_required'


def test_impossible_and_ambiguous_new_york_times_are_rejected():
    from cash_cow.packet_research.release_schedule import _page_rows
    for day in (datetime(2026, 3, 8), datetime(2026, 11, 1)):
        clock = '02:30 AM' if day.month == 3 else '01:30 AM'
        html = (f'<h1>{day:%B %Y}</h1><table><tr><th>Date</th><th>Time</th><th>Release</th></tr>'
                + row(day, 'Consumer Price Index for January 2026', clock)
                + '</table><p>All times on calendar are Eastern Time.</p>')
        with pytest.raises(ValueError, match='ambiguous_or_nonexistent_clock'):
            _page_rows(html.encode(), day.strftime('%Y-%m'))


def test_future_observation_cutoff_is_sanitized(tmp_path):
    roster, pages = fixture()
    args = files(tmp_path, roster, pages)
    args[args.index('--as-of') + 1] = '9999-01-01T00:00:00Z'
    assert_rejected(run_cli(args))
