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
sys.argv = ['daily_report', '--date', '2026-11-03', '--observations', str(report.ROOT/'sessions.json')]
report.main()
"""


def run_report(root, navs, fees):
    subprocess.run(['git', 'init', '-q', str(root)], check=True)
    subprocess.run(['git', '-C', str(root), '-c', 'user.name=Test',
                    '-c', 'user.email=test@example.com', '-c', 'commit.gpgsign=false',
                    'commit', '--allow-empty', '-qm', 'Synthetic reporting fixture'], check=True)
    rows = [{'session_date': f'2026-11-{i+1:02d}', 'opening_nav': opening,
             'closing_nav': closing, 'fees': fee, 'external_flow': 0}
            for i, (opening, closing, fee) in enumerate(zip(navs, navs[1:], fees))]
    evidence = root/'sessions.json'
    evidence.write_text(json.dumps({'mode': 'paper', 'strategy_id': 'synthetic_v1', 'sessions': rows}))
    before = evidence.read_bytes()
    result = subprocess.run([sys.executable, '-c', CLI, str(root)],
                            cwd=Path(__file__).resolve().parents[1], capture_output=True,
                            text=True, timeout=15)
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
    assert result.returncode != 0
    assert not path.exists()
    assert 'Unrepresentable performance aggregate' in result.stderr
