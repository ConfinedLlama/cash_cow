"""Synthetic subprocesses only: no broker, credentials or running service."""
import json
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize('broken_stderr', [False, True])
def test_console_failure_preserves_durable_stop_and_clean_process_exit(tmp_path, broken_stderr):
    script = r'''
import json, sys, threading
from pathlib import Path
from unittest.mock import Mock
import cash_cow.paper.__main__ as cli
root = Path(sys.argv[1])
real_stdout = sys.stdout
class BrokenSink:
    def fileno(self): return real_stdout.fileno()
    def write(self, value): raise OSError(11, 'PRIVATE_SYNTHETIC_LOG_PATH')
    def flush(self): pass
cli.sys.stdout = BrokenSink()
if sys.argv[2] == 'True': cli.sys.stderr = BrokenSink()
real_write = cli.os.write
def broken_write(fd, value):
    if fd == real_stdout.fileno(): raise OSError(11, 'PRIVATE_SYNTHETIC_LOG_PATH')
    return real_write(fd, value)
cli.os.write = broken_write
class Runner:
    def __init__(self): self.count = 0
    def tick(self):
        self.count += 1
        event = {'kind': 'market_closed' if self.count == 1 else 'stopped'}
        with (root/'journal.jsonl').open('a') as out: out.write(json.dumps(event)+'\n')
        return event
runner = Runner()
reporter, provider = Mock(), Mock()
cli.write_report = reporter
sleeps = []
cli.time.sleep = sleeps.append
stop = threading.Event()
cli.run_loop(runner, root, {'poll_seconds': 15}, news_stop=stop, provider=provider)
(root/'result.json').write_text(json.dumps({'ticks': runner.count, 'reports': reporter.call_count,
    'news_stopped': stop.is_set(), 'provider_closes': provider.close.call_count, 'sleeps': sleeps}))
'''
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path), str(broken_stderr)],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert result.stdout == ''
    assert 'PRIVATE_SYNTHETIC_LOG_PATH' not in result.stderr
    assert json.loads((tmp_path/'result.json').read_text()) == {
        'ticks': 2, 'reports': 2, 'news_stopped': True, 'provider_closes': 1, 'sleeps': [60]}
    assert [json.loads(line)['kind'] for line in (tmp_path/'journal.jsonl').read_text().splitlines()] == [
        'market_closed', 'stopped']
    if broken_stderr:
        assert result.stderr == ''
    else:
        assert [json.loads(line) for line in result.stderr.splitlines()] == [
            {'component': 'paper_console', 'status': 'write_failed'}] * 2


def test_short_descriptor_writes_deliver_complete_json(monkeypatch):
    from unittest.mock import Mock
    import cash_cow.paper.__main__ as cli

    captured = bytearray()
    def short_write(fd, value):
        assert fd == 123
        captured.extend(value[:3])
        return len(value[:3])
    monkeypatch.setattr(cli.sys, 'stdout', Mock(fileno=lambda: 123))
    monkeypatch.setattr(cli.os, 'write', short_write)
    event = {'kind': 'stopped'}
    assert cli.emit_console_event(event) is True
    assert bytes(captured) == (json.dumps(event) + '\n').encode()


def test_zero_progress_is_a_sanitized_console_failure(monkeypatch, capsys):
    from unittest.mock import Mock
    import cash_cow.paper.__main__ as cli

    monkeypatch.setattr(cli.sys, 'stdout', Mock(fileno=lambda: 123))
    monkeypatch.setattr(cli.os, 'write', lambda *args: 0)
    assert cli.emit_console_event({'kind': 'stopped'}) is False
    assert json.loads(capsys.readouterr().err) == {'component': 'paper_console', 'status': 'write_failed'}


def test_closed_stream_does_not_raise(monkeypatch, capsys):
    import io
    import cash_cow.paper.__main__ as cli

    sink = io.StringIO(); sink.close()
    monkeypatch.setattr(cli.sys, 'stdout', sink)
    assert cli.emit_console_event({'kind': 'stopped'}) is False
    assert 'write_failed' in capsys.readouterr().err
