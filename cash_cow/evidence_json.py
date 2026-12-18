"""Strict JSON decoding for local evidence shared by offline and broker audits."""

import json
import math


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate_field")
    return fields


def _finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("invalid_number")
    return value


def decode_object(raw: bytes | str) -> dict:
    """Reject duplicate fields at any depth, nonfinite numbers and non-object roots."""
    record = json.loads(raw, object_pairs_hook=_unique_fields,
                        parse_constant=_finite_float, parse_float=_finite_float)
    if not isinstance(record, dict):
        raise ValueError("expected_object")
    return record
