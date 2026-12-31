"""End-to-end reporting checks with synthetic evidence and no network."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

CLI = r"""
import socket, sys
from pathlib import Path
from cash_cow import daily_report as report
report.ROOT = Path(sys.argv[1])
def no_network(*args, **kwargs):
    raise AssertionError('Report attempted network access')
socket.socket = no_network
sys.argv = ['daily_report', '--date', '2026-11-03', '--observations', str(report.ROOT/'sessions.json'),
            *sys.argv[2:]]
report.main()
"""


def invoke_cli(root, *args):
    subprocess.run(['git', 'init', '-q', str(root)], check=True)
    subprocess.run(['git', '-C', str(root), '-c', 'user.name=Test',
                    '-c', 'user.email=test@example.com', '-c', 'commit.gpgsign=false',
                    'commit', '--allow-empty', '-qm', 'Synthetic reporting fixture'], check=True)
    return subprocess.run([sys.executable, '-B', '-c', CLI, str(root), *args],
                          cwd=Path(__file__).resolve().parents[1], capture_output=True,
                          text=True, timeout=15)


def run_report(root, navs, fees):
    rows = [{'session_date': f'2026-11-{i+1:02d}', 'opening_nav': opening,
             'closing_nav': closing, 'fees': fee, 'external_flow': 0}
            for i, (opening, closing, fee) in enumerate(zip(navs, navs[1:], fees))]
    evidence = root/'sessions.json'
    evidence.write_text(json.dumps({'mode': 'paper', 'strategy_id': 'synthetic_v1', 'sessions': rows}))
    before = evidence.read_bytes()
    result = invoke_cli(root)
    assert evidence.read_bytes() == before
    return result, root/'reports/daily/2026-11-03.md'


def test_cli_monthly_recovery_does_not_compound_rounded_total_loss(tmp_path):
    # Extreme positive NAV is synthetic; subtracting then re-adding one rounds
    # its first ratio to zero, incorrectly destroying the month's recovery.
    result, path = run_report(tmp_path, [2000., 1e-14, 2000.], [0., 0.])
    assert result.returncode == 0, result.stderr
    text = path.read_text()
    assert 'Observed compounded accounting return: 0.000%' in text
    assert '- 2026-11: 0.000%' in text


@pytest.mark.parametrize('navs,fees', [
    ([1e-300, 1e300], [0.]),
    ([1e300, 1e-300], [0.]),
    ([1., 1e307], [0.]),
    ([2000., 2000., 2000.], [1e308, 1e308]),
])
def test_cli_refuses_nonfinite_derived_performance_before_writing(tmp_path, navs, fees):
    result, path = run_report(tmp_path, navs, fees)
    assert result.returncode == 2
    assert not path.exists()
    assert 'Unrepresentable performance aggregate' in result.stderr
    assert 'Traceback' not in result.stderr


@pytest.mark.parametrize('source,original,replacement', [
    ('sessions', '"mode"', '"mode":"live","mode"'),
    ('sessions', '"closing_nav"', r'"closing_\u006eav":10,"closing_nav"'),
    ('state', '"partial_attendance"', '"partial_attendance":true,"partial_attendance"'),
    ('state', '"closed"', '"private-key":1,"private-key":2,"closed"'),
    ('sessions', '"fees"', '"private-key":NaN,"fees"'),
    ('state', '"closed"', '"private-key":Infinity,"closed"'),
    ('state', '"closed"', '"private-key":-Infinity,"closed"'),
    ('sessions', '"fees"', '"private-key":1e999,"fees"'),
    ('sessions', '2026-11-02', 'private-date'),
    ('state', 'null', 'private-invalid-json'),
])
def test_cli_rejects_private_evidence_without_disclosure(tmp_path, source, original, replacement):
    payloads = {
        'sessions': '{"mode":"paper","strategy_id":"synthetic_cost_stress","sessions":['
                    '{"session_date":"2026-11-02","opening_nav":2000,"closing_nav":2010,'
                    '"fees":0,"external_flow":0}]}',
        'state': '{"sessions":{"2026-11-02":{"opening_stress_nav":2000,"closing_stress_nav":2010,'
                 '"modeled_costs":0,"partial_attendance":false,"closed":true,"blocked":null}}}',
    }
    assert payloads[source].count(original) == 1
    payloads[source] = payloads[source].replace(original, replacement)
    files = {tmp_path/'sessions.json': payloads['sessions'], tmp_path/'private-state.json': payloads['state']}
    for path, content in files.items():
        path.write_text(content)
    result = invoke_cli(tmp_path, '--coverage-state', tmp_path/'private-state.json')
    assert result.returncode == 2
    assert result.stdout == ''
    assert 'No report was written.' in result.stderr
    assert 'private-' not in result.stderr and 'Traceback' not in result.stderr
    assert str(tmp_path) not in result.stderr
    assert not (tmp_path/'reports').exists()
    assert {path: path.read_text() for path in files} == files


@pytest.mark.parametrize("change,allowed", [
    ("leading_loss", False), ("trailing_loss", False), ("flat", False),
    ("unresolved", True), ("unfinished", True), ("invalid_closed", False),
    ("invalid_unresolved", False), ("blank_block", False),
])
def test_cli_requires_all_exportable_closes(tmp_path, change, allowed):
    row = dict(session_date="2026-11-02", opening_nav=2000, closing_nav=2010, fees=0, external_flow=0)
    export = tmp_path / "sessions.json"
    export.write_text(json.dumps(dict(mode="paper", strategy_id="synthetic_cost_stress", sessions=[row])))
    included = dict(opening_stress_nav=2000, closing_stress_nav=2010, modeled_costs=0,
                    partial_attendance=False, closed=True, blocked=None)
    extra = dict(included, opening_stress_nav=2010, closing_stress_nav=1900, blocked="private-gap")
    day = "2026-11-03"
    if change == "leading_loss":
        day = "2026-11-01"
        extra.update(opening_stress_nav=2050, closing_stress_nav=2000)
    elif change == "flat":
        extra["closing_stress_nav"] = 2010
    elif change == "unresolved":
        extra["unresolved_at_close"] = True
    elif change == "unfinished":
        extra = {"closed": False}
    elif change == "invalid_closed":
        extra["closed"] = 1
    elif change == "invalid_unresolved":
        extra["unresolved_at_close"] = "true"
    elif change == "blank_block":
        extra = {"closed": False}
        included["blocked"] = ""
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"sessions": {"2026-11-02": included, day: extra}}))
    before = (export.read_bytes(), state.read_bytes())
    result = invoke_cli(tmp_path, "--coverage-state", str(state))
    assert (export.read_bytes(), state.read_bytes()) == before
    assert result.returncode == (0 if allowed else 2)
    assert "Traceback" not in result.stderr and "private-gap" not in result.stderr + result.stdout
    assert (tmp_path / "reports/daily/2026-11-03.md").exists() is allowed
