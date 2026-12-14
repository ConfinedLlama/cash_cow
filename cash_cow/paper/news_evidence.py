"""Bounded, unambiguous reads for offline news audits only."""
import json


def read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('invalid_source')
    with path.open('rb') as stream:
        raw = stream.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError('oversized_source')
    return raw


def _unique(pairs):
    record = {}
    for key, value in pairs:
        if key in record:
            raise ValueError('duplicate_field')
        record[key] = value
    return record


def _invalid_number(_):
    raise ValueError('nonfinite_number')


def decode(raw):
    # A digest over a parsed mapping cannot disambiguate duplicate JSON keys.
    return json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid_number)


def valid_id(value):
    return type(value) is int or (isinstance(value, str) and bool(value.strip()))
