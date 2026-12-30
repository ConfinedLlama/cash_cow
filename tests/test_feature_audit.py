"""Synthetic SPY inputs for the read-only feature replay CLI."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import socket
import sys

import pytest

from cash_cow.paper.strategy import signal
from test_decision_coverage import fixture


def save(path, obj):
    path.write_text(json.dumps(obj))


def setup(root):
    fixture(root)
    cfg = root / "configs/paper_ai_v1.json"
    save(cfg, {**json.loads(cfg.read_bytes()), "max_bar_age_seconds": 120, "feed": "iex"})
    d = root / "data/telemetry/paper_ai_v1"
    (d / "bars").mkdir()
    start = datetime(2026, 11, 5, 14, 30, tzinfo=timezone.utc)
    bars = [{"t": (start + timedelta(minutes=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "o": 5, "h": 6, "l": 4, "c": 5, "v": 10} for i in range(85)]
    at = start + timedelta(minutes=85, seconds=1)
    snap = d / "bars/20261105T155501Z.json"
    save(snap, {"observed_at": at.isoformat(), "feed": "iex", "bars": bars})
    decision = next((d / "ai_decisions").iterdir())
    record = json.loads(decision.read_bytes())
    features = signal(bars, start, at)
    record["context"].update(features=features, feed="iex", symbol="SPY", sleeve_nav=1998)
    save(decision, record)
    events = d / "events.jsonl"
    obs = {"kind": "observation", "signal": features, "qty": 0, "at": at.isoformat(),
           "nav": 2000, "stress_nav": 1998}
    events.write_text(json.dumps(obs) + "\n" + events.read_text())
    return snap, decision, events


def run(root, monkeypatch, capsys, code, *, compare=False, costs=False):
    from cash_cow.paper import feature_audit

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 22, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(feature_audit, "datetime", Clock)
    monkeypatch.setattr(feature_audit, "ROOT", root)
    monkeypatch.setattr(socket.socket, "connect", lambda *_: pytest.fail("unexpected network activity"))
    args = ["feature_audit", "--calendar", str(root / "calendar.json")]
    if compare:
        args.append("--compare-entries")
    if costs:
        args.append("--quote-costs")
    monkeypatch.setattr(sys, "argv", args)
    assert feature_audit.main() == code
    output = capsys.readouterr()
    assert not output.err
    for private in ("private", str(root), "20261105T155501Z", "vwap_proxy", "15:54:00"):
        assert private not in output.out
    return json.loads(output.out)


def test_replay_checks_both_sources_once_per_packet(tmp_path, monkeypatch, capsys):
    snap, _, _ = setup(tmp_path)
    other = json.loads(snap.read_bytes())
    other.update(observed_at="2026-11-05T15:50:01Z", bars=other["bars"][:-5])
    save(snap.with_name("20261105T155001Z.json"), other)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    result = run(tmp_path, monkeypatch, capsys, 0)
    assert result["packets"] == result["matched_both"] == 1
    assert result["snapshots"] == 2 and result["unlinked_snapshots"] == 1
    assert result["journal_matches"] == result["snapshot_matches"] == 1
    assert before == {p: p.read_bytes() for p in before}


@pytest.mark.parametrize("change", [
    "missing", "future", "tamper", "boolean", "wrong_feed", "missing_minute",
    "precision", "snapshot_duplicate", "latest_mismatch", "journal_late",
    "journal_quantity", "journal_absent", "symlink", "bad_filename",
])
def test_cli_never_certifies_bad_or_late_evidence(tmp_path, monkeypatch, capsys, change):
    path, packet, events = setup(tmp_path)
    snap = json.loads(path.read_bytes())
    lines = events.read_text().splitlines()
    obs = json.loads(lines[0])
    if change == "missing":
        path.unlink()
    elif change == "future":
        # A later save with the same five-minute feature cannot confirm an earlier packet.
        snap["observed_at"] = "2026-11-05T15:59:01Z"
        start = datetime(2026, 11, 5, 15, 55, tzinfo=timezone.utc)
        snap["bars"].extend([{**snap["bars"][0], "t": (start + timedelta(minutes=i)).isoformat()}
                             for i in range(4)])
        path.unlink()
        save(path.with_name("20261105T155901Z.json"), snap)
    elif change == "tamper":
        snap["bars"][0]["h"] = 7
        save(path, snap)
    elif change == "boolean":
        record = json.loads(packet.read_bytes())
        record["context"]["features"]["ready"] = 1
        save(packet, record)
    elif change == "wrong_feed":
        save(path, {**snap, "feed": "private"})
    elif change == "missing_minute":
        snap["bars"].pop(3)
        save(path, snap)
    elif change == "precision":
        snap["bars"][0]["t"] = "2026-11-05T14:30:00.000000001Z"
        save(path, snap)
    elif change == "snapshot_duplicate":
        save(path.with_name("20261105T155502Z.json"), {**snap, "observed_at": "2026-11-05T15:55:02Z"})
    elif change == "symlink":
        target = path.rename(tmp_path / "private")
        path.symlink_to(target)
    elif change == "bad_filename":
        path.rename(path.with_name("private.json"))
    else:
        if change == "latest_mismatch":
            obs["at"] = "2026-11-05T15:58:59Z"
            obs["signal"]["close"] = 6
            lines.insert(1, json.dumps(obs))
        elif change == "journal_late":
            lines[0] = json.dumps({**obs, "at": "2026-11-05T15:59:00.000001Z"})
        elif change == "journal_quantity":
            lines[0] = json.dumps({**obs, "qty": 1})
        else:
            lines.pop(0)
        events.write_text("\n".join(lines))
    issues = run(tmp_path, monkeypatch, capsys, 2)["issues"]
    specific = {
        "missing": "no_prior_snapshot", "future": "no_prior_snapshot",
        "tamper": "snapshot_feature_difference", "latest_mismatch": "journal_feature_difference",
        "journal_late": "no_prior_observation", "journal_quantity": "no_prior_observation",
        "journal_absent": "no_prior_observation",
    }
    assert issues
    if change in specific:
        assert issues == {specific[change]: 1}


def test_refuses_snapshot_swap_during_replay(tmp_path, monkeypatch, capsys):
    target, _, _ = setup(tmp_path)
    read = Path.read_bytes

    def replace(path):
        raw = read(path)
        if path == target:
            path.write_bytes(raw + b" ")
        return raw

    monkeypatch.setattr(Path, "read_bytes", replace)
    assert run(tmp_path, monkeypatch, capsys, 2)["issues"]


def setup_comparison(root):
    snap, packet, events = setup(root)
    path = root / "configs/paper_ai_v1.json"
    cfg = json.loads(path.read_bytes())
    cfg["max_spread_bps"] = 10.0
    cfg["ai"]["minimum_entry_confidence"] = 0.6
    save(path, cfg)
    return snap, packet, events


@pytest.mark.parametrize("breakout,buy,cell", [
    (True, True, "both"), (True, False, "breakout_only"),
    (False, True, "buy_only"), (False, False, "neither"),
])
def test_cli_compares_once_per_flat_packet(tmp_path, monkeypatch, capsys, breakout, buy, cell):
    snap, packet, events = setup_comparison(tmp_path)
    record = json.loads(packet.read_bytes())
    rows = [json.loads(line) for line in events.read_text().splitlines()]
    if breakout:
        data = json.loads(snap.read_bytes())
        data["bars"][-1].update(c=8, h=8)
        save(snap, data)
        at = datetime.fromisoformat(data["observed_at"])
        features = signal(data["bars"], at - timedelta(minutes=85, seconds=1), at)
        record["context"]["features"] = rows[0]["signal"] = features
    record["context"]["quote"].update(bp=1999, ap=2001)  # Exactly ten basis points.
    record["proposal"].update(action="BUY", confidence=0.6 if buy else 0.5999)
    for row in rows:
        if row["kind"] == "ai_proposal":
            row.update(record["proposal"])
    events.write_text("".join(json.dumps(row) + "\n" for row in rows))
    save(packet, record)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    result = run(tmp_path, monkeypatch, capsys, 0, compare=True)["entry_comparison"]
    gates = result["baseline_gates"]
    assert gates["packets"] == gates["strictly_above"]["both" if breakout else "neither"] == 1
    assert gates["vwap"]["at_threshold"] == int(not breakout)
    assert gates["opening_high"]["median_signed_bps"] == pytest.approx((2 if breakout else -1) * 10000 / 6)
    assert gates["opening_high"]["smallest_positive_shortfall_bps"] == (
        None if breakout else pytest.approx(10000 / 6))
    counts = result["totals"]
    assert counts == result["by_session"]["2026-11-05"]
    assert counts[cell] == counts["completed_flat"] == counts["within_spread"] == 1
    assert sum(counts[key] for key in ("both", "neither", "buy_only", "breakout_only")) == 1
    assert counts["breakouts_within_spread"] == result["dates_with_breakouts"] == int(breakout)
    assert result["additional_same_day_breakouts"] == 0
    assert before == {p: p.read_bytes() for p in before}


@pytest.mark.parametrize("change", ["threshold", "crossed", "features", "race"])
def test_cli_suppresses_comparison_without_stable_matches(tmp_path, monkeypatch, capsys, change):
    from cash_cow.paper import feature_audit

    snap, packet, _ = setup_comparison(tmp_path)
    if change == "threshold":
        path = tmp_path / "configs/paper_ai_v1.json"
        save(path, {**json.loads(path.read_bytes()), "max_spread_bps": 20})
    elif change == "race":
        original = feature_audit.compare_entries

        def swap(*args):
            result = original(*args)
            snap.write_bytes(snap.read_bytes() + b" ")
            return result

        monkeypatch.setattr(feature_audit, "compare_entries", swap)
    else:
        record = json.loads(packet.read_bytes())
        if change == "crossed":
            record["context"]["quote"]["bp"] = 601
        else:
            record["context"]["features"]["enter"] = True
        save(packet, record)
    result = run(tmp_path, monkeypatch, capsys, 2, compare=True)
    assert result["issues"] and "entry_comparison" not in result


def test_comparison_counts_repeated_flags_and_excludes_nonflat_or_unfinished_records():
    from cash_cow.paper.feature_audit import compare_entries

    def packet(day, qty=0, status="completed"):
        return {"context": {"session_date": day, "position_qty": qty, "features": {"enter": True, "close": 5,
                                                               "range_high": 4, "vwap_proxy": 4},
                            "quote": {"bp": 100, "ap": 101}},
                "proposal": {"action": "HOLD", "confidence": 1}, "status": status}

    cfg = {"max_spread_bps": 10, "ai": {"minimum_entry_confidence": 0.6}}
    rows = [packet("A"), packet("A"), packet("B"), packet("C", qty=1), packet("D", status="failed")]
    result = compare_entries(rows, cfg)
    counts = result["totals"]
    assert result["dates_with_breakouts"] == 2 and result["additional_same_day_breakouts"] == 1
    assert counts["completed_flat"] == counts["breakout_only"] == 3
    assert counts["breakouts_within_spread"] == counts["within_spread"] == 0
    assert counts["unfinished"] == counts["already_in_position"] == 1


@pytest.mark.parametrize("case", ["quantity", "warmup", "stress", "raw_nav", "missing", "bool", "later"])
def test_replay_uses_latest_observation_and_stressed_nav(tmp_path, monkeypatch, capsys, case):
    _, packet, events = setup_comparison(tmp_path)
    rows = [json.loads(line) for line in events.read_text().splitlines()]
    record = json.loads(packet.read_bytes())
    latest = {**rows[0], "at": record["context"]["as_of"]}
    if case == "quantity":
        latest["qty"] = 1
    elif case == "warmup":
        latest["signal"] = {"ready": False}
    elif case == "stress":
        latest["stress_nav"] -= 1
    elif case == "raw_nav":
        record["context"]["sleeve_nav"] = latest["nav"]
    elif case == "missing":
        del latest["stress_nav"]
    elif case == "bool":
        latest["stress_nav"], record["context"]["sleeve_nav"] = 1, True
    else:
        latest.update(qty=1, at="2026-11-05T15:59:00.000001Z")
    save(packet, record)
    rows.insert(1, latest)
    events.write_text("".join(json.dumps(row) + "\n" for row in rows))
    result = run(tmp_path, monkeypatch, capsys, 0 if case == "later" else 2, compare=True)
    assert ("entry_comparison" in result) == (case == "later")
    assert result["journal_matches"] == int(case == "later")
    assert result["snapshot_matches"] == 1


def test_gate_distances_keep_ties_and_missing_samples_distinct():
    from cash_cow.paper.feature_audit import breakout_gates

    def row(high, vwap, qty=0, status="completed"):
        return {"status": status, "context": {"position_qty": qty, "features": {
            "range_high": high, "vwap_proxy": vwap, "close": 100, "enter": False}}}

    skipped = [row(101, 102, qty=1), row(102, 103, status="failed")]
    empty = breakout_gates(skipped)
    assert empty["packets"] == 0 and empty["vwap"]["median_signed_bps"] is None
    result = breakout_gates(skipped + [row(101, 99), row(99, 101), row(103, 100), row(100, 100)])
    assert result["strictly_above"] == {"both": 0, "range_only": 1, "vwap_only": 1, "neither": 2}
    assert result["opening_high"]["smallest_positive_shortfall_bps"] == pytest.approx(10000 / 101)
    assert result["opening_high"]["median_signed_bps"] == pytest.approx(-5000 / 101)
    assert result["vwap"]["median_signed_bps"] == 0 and result["vwap"]["at_threshold"] == 2
    for invalid in (row(99, 99), row(0, 1), row(True, 100), row(1e-310, 101)):
        with pytest.raises(ValueError):
            breakout_gates([invalid])


@pytest.mark.parametrize("observed,valid", [
    ("2026-11-05T15:54:59.999999Z", False),  # Before the last minute completed.
    ("2026-11-05T15:55:00.999999Z", False),  # Before the tick that saved the bars.
    ("2026-11-05T10:55:01-05:00", True),
    ("2026-11-05T15:59:00Z", True),
])
def test_journal_cannot_confirm_a_snapshot_from_a_later_tick(tmp_path, monkeypatch, capsys, observed, valid):
    _, _, events = setup_comparison(tmp_path)
    rows = [json.loads(line) for line in events.read_text().splitlines()]
    rows[0]["at"] = observed
    events.write_text("".join(json.dumps(row) + "\n" for row in rows))
    result = run(tmp_path, monkeypatch, capsys, 0 if valid else 2, compare=True)
    assert result["issues"] == ({} if valid else {"observation_precedes_snapshot": 1})
    assert result["snapshot_matches"] == 1
    assert result["journal_matches"] == result["matched_both"] == int(valid)
    assert ("entry_comparison" in result) == valid


SIZING = dict(symbol="SPY", capital=2000, allocation=0.95, entry_limit_buffer_bps=2)


def test_cost_cli_uses_cent_ceiling_and_charges_both_sides(tmp_path, monkeypatch, capsys):
    _, packet, _ = setup_comparison(tmp_path)
    path = tmp_path / "configs/paper_ai_v1.json"
    save(path, {**json.loads(path.read_bytes()), **SIZING})
    record = json.loads(packet.read_bytes())
    record["context"]["quote"].update(bp=600, ap=600.1)
    save(packet, record)
    before = packet.read_bytes()
    assert "quote_costs" not in run(tmp_path, monkeypatch, capsys, 0)
    report = run(tmp_path, monkeypatch, capsys, 0, costs=True, compare=True)
    costs = report["quote_costs"]
    assert costs["whole_shares"] == {"3": 1}
    assert costs["completed_flat"] == costs["sized_packets"] == 1
    assert costs["allocation_at_limit_pct"]["median"] == pytest.approx(600.23 * 3 / 20)
    assert costs["spread_bps"]["median"] == 1.5
    assert costs["ask_overlay_bps"]["median"] == pytest.approx(4 + 3 * 1200.1 / 1000)
    for key, price in [("ask_to_bid_bps", 600.1), ("limit_to_bid_bps", 600.23)]:
        expected = 5 * (3 * (price - 600) + 0.8 + 0.0002 * 3 * (price + 600))
        assert costs[key] == pytest.approx(dict.fromkeys(("min", "median", "max"), expected))
    assert "entry_comparison" in report and packet.read_bytes() == before


@pytest.mark.parametrize("change", ["allocation", "capital", "entry_limit_buffer_bps", "symbol",
                                    "nav", "cross", "race"])
def test_cost_cli_requires_stable_matching_evidence(tmp_path, monkeypatch, capsys, change):
    from cash_cow.paper import feature_audit

    snap, packet, _ = setup_comparison(tmp_path)
    path = tmp_path / "configs/paper_ai_v1.json"
    cfg = {**json.loads(path.read_bytes()), **SIZING}
    if change in SIZING:
        cfg[change] = 1
    elif change == "race":
        price = feature_audit.quote_costs

        def swap(*args):
            result = price(*args)
            snap.write_bytes(snap.read_bytes() + b" ")
            return result

        monkeypatch.setattr(feature_audit, "quote_costs", swap)
    else:
        record = json.loads(packet.read_bytes())
        if change == "nav":
            record["context"]["sleeve_nav"] = 2000
        else:
            record["context"]["quote"]["bp"] = 601
        save(packet, record)
    save(path, cfg)
    report = run(tmp_path, monkeypatch, capsys, 2, costs=True)
    assert report["issues"] and "quote_costs" not in report


def test_cost_ranges_exclude_zero_size_open_positions_and_unfinished_requests():
    from cash_cow.paper.quote_costs import quote_costs

    def row(nav, price, qty=0, status="completed"):
        return {"status": status, "context": {"position_qty": qty, "sleeve_nav": nav,
                                              "quote": {"bp": price, "ap": price}}}

    skipped = [row(1, 100), row(2000, 100, qty=1), row(2000, 100, status="pending")]
    result = quote_costs(skipped, SIZING)
    assert result["whole_shares"] == {"0": 1} and result["sized_packets"] == 0
    assert result["ask_to_bid_bps"] is None and result["limit_to_bid_bps"] is None
    result = quote_costs(skipped + [row(3000, 10), row(1000, 50)], SIZING)
    assert result["whole_shares"] == {"0": 1, "18": 1, "189": 1}
    assert result["completed_flat"] == 3 and result["sized_packets"] == 2
    assert result["spread_bps"]["max"] == 0
    assert result["ask_overlay_bps"]["max"] == pytest.approx(10 * 189 * (.0035 + .002))
    assert result["limit_to_bid_bps"]["min"] == pytest.approx(5 * (0.18 + .8 + 18 * .0002 * 100.01))
    assert result["allocation_at_limit_pct"]["median"] == pytest.approx((18 * 50.01 + 189 * 10.01) / 40)
