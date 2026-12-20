"""Synthetic data only. Include early closes, controls and comparisons in both directions."""
import json
import socket

import pandas as pd
import pytest

from cash_cow.data import sha256
from cash_cow.intraday import daily_field_audit as fields, input_audit
from test_close_evidence import update_frame
from test_intraday_input_audit import write_cache


def frames():
    idx = pd.to_datetime(['2022-11-22', '2022-11-23', '2022-11-25', '2022-11-28'])
    daily = pd.DataFrame([[100., 104., 96., 100.]] * 4, index=idx, columns=fields.FIELDS)
    reference = daily.copy()
    reference.iloc[0] *= 1.2
    reference.iloc[1] *= 0.8
    reference.iloc[2, 3] = 104.  # Inclusive high, only the close differs.
    reference.iloc[3, 0] = 98.   # A control with an opening difference.
    return daily, reference


def test_controls_common_moves_and_inclusive_ranges():
    daily, reference = frames()
    before = reference.copy()
    result = fields.compare_fields(daily, reference)
    assert result['flagged_dates'] == ['2022-11-22', '2022-11-23', '2022-11-25']
    flagged, controls = (result['groups'][k] for k in ('flagged', 'controls'))
    assert flagged['sessions'] == 3
    assert flagged['over_threshold'] == {'open': 2, 'high': 2, 'low': 2, 'close': 3}
    assert flagged['all_four_same_direction_over_threshold'] == 2
    assert flagged['other_fields_over_threshold'] == {'0': 1, '1': 0, '2': 0, '3': 2}
    assert flagged['reference_close_outside_daily_range'] == 2
    assert flagged['daily_close_outside_reference_range'] == 2
    assert controls['sessions'] == controls['over_threshold']['open'] == 1
    assert controls['over_threshold']['close'] == 0
    pd.testing.assert_frame_equal(reference, before)


def test_opposite_directions_do_not_count_as_common_scaling():
    daily, reference = frames()
    reference.iloc[0] = [99., 106., 94., 101.]
    flagged = fields.compare_fields(daily, reference)['groups']['flagged']
    assert flagged['other_fields_over_threshold']['3'] == 2
    assert flagged['all_four_same_direction_over_threshold'] == 1


@pytest.mark.parametrize('defect', ['unpaired', 'missing', 'duplicate', 'bool', 'inverted',
                                    'holdout', 'bad_open', 'bad_close', 'nan', 'reversed'])
def test_rejects_unusable_observations(defect):
    daily, reference = frames()
    if defect == 'unpaired':
        daily = daily.iloc[1:]
    elif defect == 'missing':
        daily, reference = (x.drop(x.index[1]) for x in (daily, reference))
    elif defect == 'duplicate':
        daily = pd.concat([daily, daily.iloc[-1:]])
    elif defect == 'bool':
        reference['open'] = True
    elif defect == 'inverted':
        daily['low'] = 200.
    elif defect == 'holdout':
        daily.index = reference.index = pd.date_range('2025-01-06', periods=4)
    elif defect == 'bad_open':
        daily['open'] = 110.
    elif defect == 'bad_close':
        reference['close'] = 999.
    elif defect == 'nan':
        reference['high'] = float('nan')
    else:
        reference = reference.iloc[::-1]
    with pytest.raises(ValueError):
        fields.compare_fields(daily, reference)


@pytest.mark.parametrize('case', ['unchanged', 'drift', 'wrong_dates', 'missing_pair'])
def test_cli_uses_bound_files_and_preserves_failures(tmp_path, monkeypatch, capsys, case):
    minute, daily = write_cache(tmp_path)
    reference = tmp_path/'data/raw/SPY.csv'
    for col, value in [('open', 100.), ('high', 104.), ('low', 96.)]:
        update_frame(daily, col, value)
        update_frame(reference, col.title(), value)
    update_frame(reference, 'Adj Close', 200.)
    update_frame(reference, 'Close', [100., 103.])
    original = input_audit.diagnose
    monkeypatch.setattr(input_audit, 'diagnose', lambda m, d, r, *_:
                        original(m.delete(0), d, r, '2022-11-23', '2022-11-26'))
    baseline = input_audit.audit_cache(tmp_path)
    if case == 'drift':
        daily.write_bytes(daily.read_bytes() + b'changed')
    elif case == 'wrong_dates':
        baseline['close_discrepancies_over_10bps'] = {'2022-11-23': 100.}
    elif case == 'missing_pair':
        baseline['compared_daily_sessions'] = 1
    before = {p: sha256(p) for p in tmp_path.rglob('*') if p.is_file()}
    monkeypatch.setattr(fields, 'audit_cache', lambda root: baseline)
    original_audit = fields.audit
    monkeypatch.setattr(fields, 'audit', lambda: original_audit(tmp_path))
    monkeypatch.setattr(socket, 'create_connection', lambda *args, **kw: pytest.fail('network'))
    assert fields.main() == 2
    out = capsys.readouterr()
    assert not out.err and str(minute) not in out.out
    result = json.loads(out.out)
    if case == 'unchanged':
        assert result['unchanged_input_issues'] == ['missing_regular_minutes', 'daily_close_difference_exceeds_10bps']
        assert result['flagged_dates'] == ['2022-11-25']
        assert result['groups']['controls']['sessions'] == 1
        overnight = result['overnight_by_prior_close']
        assert overnight['controls']['both_fields']['pairs'] == 1
        assert overnight['flagged']['prior_close_only']['max_absolute_change_bps'] is None
        assert result['manifest_sha256'] == baseline['manifest_sha256']
    else:
        assert result == {'status': 'review_required', 'issues': ['invalid_daily_field_evidence']}
    assert before == {p: sha256(p) for p in before}


def test_overnight_uses_prior_flag_across_holiday_and_keeps_zero_separate():
    daily, reference = frames()
    reference[:] = daily
    # Wednesday leads to Friday across Thanksgiving. Yahoo has the higher prior close.
    reference.iloc[1, 3] = 102.
    daily.iloc[2, 0] = 101.
    reference.iloc[2, 0] = 102.
    reference.iloc[-1, 3] = 103.  # Cannot start a pair.
    result = fields.compare_fields(daily, reference)['overnight_by_prior_close']
    assert result['controls']['both_fields']['pairs'] == 2
    assert result['controls']['both_fields']['max_absolute_change_bps'] == 0
    both, prior = (result['flagged'][name] for name in ('both_fields', 'prior_close_only'))
    assert both['pairs'] == prior['pairs'] == 1
    assert both['one_zero'] == prior['strict_reversals'] == 1
    assert prior['one_zero'] == both['strict_reversals'] == 0
    assert both['max_absolute_change_bps'] == 100
    assert prior['max_absolute_change_bps'] == pytest.approx((1.01 - 101/102) * 10000)


def test_ordinary_open_disagreement_and_strict_ten_basis_point_boundary():
    daily, reference = frames()
    reference[:] = daily
    reference.iloc[1, 0] = 100.1
    reference.iloc[2, 0] = 100.100001
    result = fields.compare_fields(daily, reference)['overnight_by_prior_close']['controls']
    assert result['both_fields']['change_over_10bps'] == 1
    assert result['both_fields']['one_zero'] == 2
    assert result['prior_close_only']['change_over_10bps'] == 0
    assert result['prior_close_only']['one_zero'] == 0
