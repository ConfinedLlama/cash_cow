"""Synthetic, offline command tests. Never point the archive at the real checkout."""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

import pytest

from cash_cow.paper import state_archive

SOURCE = Path('data/telemetry/paper_next/state.json')
RAW = b'{ "private": "PRIVATE_MARKER", "sessions": {} }\n'
PIN = hashlib.sha256(RAW).hexdigest()
ARCHIVE = Path('.local/state_archive')
TARGET = ARCHIVE / (PIN + '.json')


@pytest.fixture
def tree(tmp_path, monkeypatch):
    monkeypatch.setattr(state_archive, 'ROOT', tmp_path)
    (tmp_path / SOURCE).parent.mkdir(parents=True)
    (tmp_path / SOURCE).write_bytes(RAW)
    return tmp_path


def cli(root, *args, expected):
    script = """
import sys
from pathlib import Path
from cash_cow.paper import state_archive
state_archive.ROOT = Path(sys.argv.pop(1))
raise SystemExit(state_archive.main())
"""
    result = subprocess.run([sys.executable, '-B', '-c', script, str(root), *args],
                            capture_output=True, text=True, timeout=10, check=False)
    assert result.returncode == expected and not result.stderr
    assert 'PRIVATE_MARKER' not in result.stdout and str(root) not in result.stdout
    return json.loads(result.stdout)['status']


def test_private_bytes_survive_later_state_changes(tree):
    args = ('retain', '--source', SOURCE, '--sha256', PIN)
    assert cli(tree, *args, expected=0) == 'retained'
    path = tree / TARGET
    assert path.read_bytes() == (tree / SOURCE).read_bytes() == RAW
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert not path.samefile(tree / SOURCE)
    assert cli(tree, *args, expected=2) == 'review_required'
    (tree / SOURCE).write_bytes(b'{}')
    assert cli(tree, 'verify', '--sha256', PIN, expected=0) == 'verified'
    assert path.read_bytes() == RAW
    path.write_bytes(b'{}')
    assert cli(tree, 'verify', '--sha256', PIN, expected=2) == 'review_required'
    (tree / SOURCE).write_bytes(RAW)
    assert cli(tree, *args, expected=2) == 'review_required'
    assert path.read_bytes() == b'{}'


@pytest.mark.parametrize('args', [
    ('verify', '--sha256', PIN),
    ('retain', '--sha256', PIN),
    ('retain', '--source', SOURCE),
    ('retain', '--source', SOURCE, '--sha256', '0' * 64),
    ('retain', '--source', SOURCE, '--sha256', '../PRIVATE_MARKER'),
    ('retain', '--source', 'data/telemetry/../PRIVATE_MARKER/state.json', '--sha256', PIN),
    ('verify', '--source', SOURCE, '--sha256', PIN),
])
def test_invalid_or_missing_inputs_never_create_an_archive(tree, args):
    assert cli(tree, *args, expected=2) == 'review_required'
    assert not (tree / '.local').exists()


@pytest.mark.parametrize('case', ['parent', 'source', 'fifo', 'local', 'folder', 'target',
                                  'public_folder', 'public_file', 'alias', 'invalid_json'])
def test_unsafe_input_or_destination(tree, case):
    source, target = tree / SOURCE, tree / TARGET
    pin = PIN
    if case in ('source', 'parent'):
        original = source if case == 'source' else source.parent
        original.symlink_to(original.rename(tree / 'other'))
    elif case == 'fifo':
        source.unlink()
        os.mkfifo(source)
    elif case == 'local':
        (tree / '.local').symlink_to(source.parent)
    elif case == 'folder':
        (tree / '.local').mkdir()
        target.parent.symlink_to(source.parent)
    elif case == 'invalid_json':
        source.write_bytes(b'{"a":1,"a":2}')
        pin = hashlib.sha256(source.read_bytes()).hexdigest()
    else:
        target.parent.mkdir(parents=True, mode=0o700)
        if case == 'public_folder':
            target.parent.chmod(0o755)
        elif case == 'target':
            target.symlink_to(source)
        else:
            target.write_bytes(RAW)
            target.chmod(0o644 if case == 'public_file' else 0o600)
            if case == 'alias':
                os.link(target, tree / 'other')
    assert cli(tree, 'retain', '--source', SOURCE, '--sha256', pin, expected=2) == 'review_required'
    assert cli(tree, 'verify', '--sha256', pin, expected=2) == 'review_required'
    if case == 'target':
        assert target.is_symlink()
    elif case not in ('alias', 'public_file'):
        assert not target.exists()


@pytest.mark.parametrize('case', ['same_bytes', 'different_bytes', 'failed_sync', 'competing_writer'])
def test_publication_races_and_incomplete_writes(tree, monkeypatch, capsys, case):
    source, target = tree / SOURCE, tree / TARGET
    sync = os.fsync

    def during_flush(fd):
        if stat.S_ISREG(os.fstat(fd).st_mode):
            if case == 'failed_sync':
                raise OSError('PRIVATE_MARKER')
            if case == 'competing_writer':
                target.write_bytes(b'competitor')
            else:
                replacement = tree / 'other'
                replacement.write_bytes(RAW if case == 'same_bytes' else b'{}')
                replacement.replace(source)
        sync(fd)

    monkeypatch.setattr(os, 'fsync', during_flush)
    monkeypatch.setattr(sys, 'argv', ['state_archive', 'retain', '--source', str(SOURCE), '--sha256', PIN])
    assert state_archive.main() == 2
    assert json.loads(capsys.readouterr().out) == {'status': 'review_required'}
    if case == 'competing_writer':
        assert target.read_bytes() == b'competitor'
        assert list(target.parent.iterdir()) == [target]
    else:
        assert not list(target.parent.iterdir())


@pytest.mark.parametrize('case', ['late_source', 'replaced_archive'])
def test_changed_evidence_at_link_is_reported_without_destructive_rollback(tree, monkeypatch, capsys, case):
    link = os.link

    def intervening_writer(*args, **kwargs):
        link(*args, **kwargs)
        replacement = tree / 'new'
        replacement.write_bytes(RAW)
        replacement.chmod(0o600)
        replacement.replace(tree / (SOURCE if case == 'late_source' else TARGET))

    monkeypatch.setattr(os, 'link', intervening_writer)
    monkeypatch.setattr(sys, 'argv', ['state_archive', 'retain', '--source', str(SOURCE), '--sha256', PIN])
    assert state_archive.main() == 2
    assert json.loads(capsys.readouterr().out) == {'status': 'review_required'}
    assert (tree / TARGET).read_bytes() == RAW
