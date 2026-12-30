"""Validate locally recorded response receipts without network or state writes.

This checks internal consistency, not exchange authenticity or clock accuracy.
Legacy tick-start archives must never be promoted to response receipts.
"""
from datetime import datetime, time, timedelta
from decimal import Decimal
import re
from zoneinfo import ZoneInfo

from .clocks import broker_clock_matches, timestamp
from .history import digest, history_features

NY = ZoneInfo('America/New_York')


def regular_session(day, row):
    """Use the same minute-aligned New York window at acquisition and replay."""
    def boundary(key):
        value = row[key]
        if not isinstance(value, str) or not re.fullmatch(r'[0-9]{2}:[0-9]{2}(?::00)?', value):
            raise ValueError('invalid_calendar_clock')
        return datetime.fromisoformat(day+'T'+value).replace(tzinfo=NY)

    opened, closed = boundary('open'), boundary('close')
    if opened.time() != time(9, 30) or not 0 < (closed-opened).total_seconds() <= 390*60:
        raise ValueError('invalid_regular_session')
    return opened, closed


def bar_rows(payload):
    """An absent symbol is sparse. A malformed symbol value is invalid evidence."""
    if payload.get('next_page_token') is not None:
        raise ValueError('unexpected_pagination')
    mapping = payload.get('bars')
    if not isinstance(mapping, dict) or set(mapping)-{'SPY'}:
        raise ValueError('unexpected_bar_symbols')
    prices = mapping.get('SPY', [])
    if not isinstance(prices, list) or len(prices) > 390:
        raise ValueError('invalid_bar_count')
    return prices


def receipt_timing_matches(wall_elapsed, elapsed):
    """Both clocks must record at most 60 seconds and agree within one second."""
    if type(elapsed) not in (int, float) or not 0 <= elapsed <= 60:
        return False
    if not timedelta(0) <= wall_elapsed <= timedelta(seconds=60):
        return False
    # Compare the serialized number with exact bounds. Subtracting binary
    # floats can turn 2.22 - 1.22 into a value just above one second.
    wall_seconds = Decimal(wall_elapsed // timedelta(microseconds=1)).scaleb(-6)
    return wall_seconds - 1 <= Decimal(str(elapsed)) <= wall_seconds + 1


def validate_receipt(receipt, cutoff):
    if not isinstance(receipt, dict) or set(receipt) != {
        'request_started_at', 'received_at', 'elapsed_seconds', 'payload_sha256', 'payload'
    }:
        raise ValueError('invalid_receipt_schema')
    start, end = timestamp(receipt['request_started_at']), timestamp(receipt['received_at'])
    if end > cutoff or not receipt_timing_matches(end - start, receipt['elapsed_seconds']):
        raise ValueError('invalid_receipt_timing')
    if digest(receipt['payload']) != receipt['payload_sha256']:
        raise ValueError('receipt_payload_hash_mismatch')
    return start, end


def receipt_history(record, context):
    """Require complete, timely receipts then reuse the frozen feature formulas."""
    if (record.get('schema') != 'receipt_capture_v1' or record.get('status') != 'captured'
            or record.get('execution_enabled') is not False
            or record.get('symbol') != 'SPY' or record.get('feed') != 'iex'):
        raise ValueError('unusable_capture')
    cutoff = timestamp(context['as_of'])
    timings = [validate_receipt(record[key], cutoff) for key in ('clock', 'calendar', 'bars')]
    clock, calendar, bars = timings
    if (not clock[1] <= calendar[0] or not calendar[1] <= bars[0]
            or not 0 <= (bars[1]-clock[1]).total_seconds() <= 120
            or not 0 <= (cutoff-bars[1]).total_seconds() <= 120):
        raise ValueError('invalid_capture_sequence_or_age')
    broker = record['clock']['payload']
    if (broker['is_open'] is not True
            or not broker_clock_matches(broker['timestamp'], clock[1])):
        raise ValueError('invalid_broker_clock')
    day = context['session_date']
    rows = record['calendar']['payload']
    if (record['session_date'] != day or clock[1].astimezone(NY).date().isoformat() != day
            or not isinstance(rows, list) or len(rows) != 1 or rows[0]['date'] != day):
        raise ValueError('calendar_session_mismatch')
    opened, closed = regular_session(day, rows[0])
    if not opened <= clock[1] <= bars[1] < closed or cutoff >= closed:
        raise ValueError('outside_regular_session')
    params = record['request_params']
    start, end = timestamp(params['start']), timestamp(params['end'])
    expected = dict(symbols='SPY', timeframe='1Min', start=params['start'], end=params['end'],
                    feed='iex', adjustment='raw', limit=1000, sort='asc')
    if (params != expected or type(params['limit']) is not int or start != opened
            or end.second != 59 or end.microsecond != 999999
            or not opened <= end < bars[0]
            or not 0 <= (bars[0]-end).total_seconds() <= 120):
        raise ValueError('invalid_bar_request')
    prices = bar_rows(record['bars']['payload'])
    count = int((end-opened).total_seconds()//60)+1
    if (not 1 <= count <= 390 or len(prices) != count
            or type(record['bar_count']) is not int or type(record['expected_minutes']) is not int
            or record['bar_count'] != count or record['expected_minutes'] != count):
        raise ValueError('incomplete_bar_response')
    # Frozen helper validates contiguous minute timestamps, OHLCV and baseline
    # close, and uses only bars through the baseline's completed feature bar.
    features = history_features({'feed': 'iex', 'observed_at': record['bars']['received_at'],
                                 'bars': prices}, context)
    if timestamp(prices[-1]['t'])+timedelta(minutes=1) != end+timedelta(microseconds=1):
        raise ValueError('response_does_not_match_request')
    features['receipt_timing'] = 'recorded_response_received_before_cutoff'
    features['capture_sha256'] = digest(record)
    return features
