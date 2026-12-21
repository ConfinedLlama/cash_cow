"""Retain or verify one private paper state against an independently recorded digest."""
import argparse
from contextlib import contextmanager, ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat

from cash_cow.evidence_json import decode_object

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = Path('.local/state_archive')
LIMIT = 16 * 1024 * 1024


@contextmanager
def _directory(path, *, create=False):
    """Open each relative component without following links. Pin all parents during use."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        fd = os.open(ROOT, flags)
        stack.callback(os.close, fd)
        parents = []
        for part in path.parts:
            if create:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                else:
                    os.fsync(fd)
            child = os.open(part, flags, dir_fd=fd)
            stack.callback(os.close, child)
            parents.append((fd, part, child))
            fd = child
            info = os.fstat(fd)
            if info.st_uid != os.getuid() or info.st_mode & 0o022:
                raise ValueError('unsafe_directory')
        if path == ARCHIVE and stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError('private_directory_required')
        yield fd
        for parent, name, child in parents:
            if not os.path.samestat(os.lstat(name, dir_fd=parent), os.fstat(child)):
                raise ValueError('directory_changed')


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _read(folder, name, digest, *, private=False):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=folder), 'rb') as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_size > LIMIT or info.st_nlink != 1
                or info.st_uid != os.getuid() or (private and stat.S_IMODE(info.st_mode) != 0o600)):
            raise ValueError('unsafe_file')
        raw = stream.read(LIMIT + 1)
        if (len(raw) != info.st_size or hashlib.sha256(raw).hexdigest() != digest
                or _identity(info) != _identity(os.lstat(name, dir_fd=folder))):
            raise ValueError('changed_or_mismatched_file')
        return raw, _identity(info)


def _source(path, digest):
    with _directory(path.parent) as folder:
        return _read(folder, path.name, digest)


def _retain(path, digest):
    raw, identity = _source(path, digest)
    decode_object(raw)
    with _directory(ARCHIVE, create=True) as folder:
        temp = '.pending-' + secrets.token_hex(16)
        fd = os.open(temp, os.O_EXCL | os.O_CREAT | os.O_WRONLY, 0o600, dir_fd=folder)
        staged = os.fstat(fd)
        try:
            with os.fdopen(fd, 'wb') as stream:
                os.fchmod(fd, 0o600)
                stream.write(raw)
                stream.flush()
                os.fsync(fd)
            _, written = _read(folder, temp, digest, private=True)
            if written[:2] != _identity(staged)[:2] or _source(path, digest) != (raw, identity):
                raise ValueError('state_replaced')
            # A hard link publishes complete bytes only if no competing entry exists.
            os.link(temp, digest + '.json', src_dir_fd=folder, dst_dir_fd=folder, follow_symlinks=False)
        finally:
            if os.path.samestat(staged, os.lstat(temp, dir_fd=folder)):
                os.unlink(temp, dir_fd=folder)
        os.fsync(folder)
        if _source(path, digest) != (raw, identity):
            raise ValueError('state_changed_during_publication')
        return written[:2]


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Argument errors may include user-supplied paths.
        raise ValueError('invalid_arguments')


def main():
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument('action', choices=('retain', 'verify'))
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--source', help='For retain only, data/telemetry/paper_<trial>/state.json')
    try:
        args = parser.parse_args()
        if not re.fullmatch('[0-9a-f]{64}', args.sha256):
            raise ValueError('invalid_pin')
        published = None
        if args.action == 'retain':
            if not re.fullmatch(r'data/telemetry/paper_[A-Za-z0-9_-]+/state\.json', args.source or ''):
                raise ValueError('explicit_paper_state_required')
            published = _retain(Path(args.source), args.sha256)
        elif args.source is not None:
            raise ValueError('unexpected_source')
        with _directory(ARCHIVE) as folder:
            raw, retained = _read(folder, args.sha256 + '.json', args.sha256, private=True)
            if published is not None and published != retained[:2]:
                raise ValueError('archive_changed_during_publication')
            decode_object(raw)
    except (OSError, ValueError, RecursionError):
        print(json.dumps({'status': 'review_required'}))
        return 2
    print(json.dumps({'status': 'retained' if args.action == 'retain' else 'verified'}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
