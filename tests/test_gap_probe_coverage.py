"""Synthetic evidence only. No market queries or licensed response bodies."""

from copy import deepcopy
import json
import sys

import pytest

from cash_cow.intraday import gap_probe_coverage as gp

START = "2021-05-05T15:27:00Z"
END = "2021-05-05T15:28:00Z"
GAP = {"start": "2021-05-05T11:27:00-04:00", "end_exclusive": END, "minutes": 1}


def query(start=START, end=END, count=0, complete=True):
    return dict(start=start, end_exclusive=end, returned_records=count, pagination_complete=complete)


def test_overlapping_checks_do_not_inflate_minutes_or_consume_controls():
    probes = [query("2021-05-05T15:26:00Z", START, 42), query(), query(),
              query(END, "2021-05-05T15:29:00Z", 7)]
    result = gp.coverage([GAP], probes)
    assert result["minutes"] == result["minutes_with_multiple_queries"] == 1
    assert result["queries"] == 4 and result["queries_outside_gaps"] == 2
    assert result["categories"]["full_empty_coverage"] == 1
    assert result == gp.coverage([GAP], probes[::-1])


@pytest.mark.parametrize("right,expected", [
    ("2021-05-05T15:27:30.000000001Z", "partial_empty_coverage"),
    ("2021-05-05T15:27:30Z", "full_empty_coverage"),
    ("2021-05-05T15:27:29Z", "full_empty_coverage"),
])
def test_union_of_subminute_queries(right, expected):
    result = gp.coverage([GAP], [query(right, END), query(START, "2021-05-05T15:27:30Z")])
    assert result["categories"][expected] == 1


@pytest.mark.parametrize("probes,expected", [
    ([], "no_query"),
    ([query(), query(complete=False)], "incomplete_pagination"),
    ([query(), query(count=1)], "records_in_overlapping_query"),
    ([query("2021-05-05T15:26:00Z", END, 2)], "records_in_overlapping_query"),
])
def test_nonempty_or_unverified_windows_never_certify_a_minute(probes, expected):
    result = gp.coverage([GAP], probes)
    assert result["categories"][expected] == sum(result["categories"].values()) == 1


def setup_cli(monkeypatch):
    baseline = dict(missing_intervals=[GAP], missing_regular_minutes=1,
                    source_sha256={}, manifest_sha256={}, issues=["missing_regular_minutes"])
    snapshot = dict(manifest_sha256="a" * 64, probes=[query()])
    monkeypatch.setattr(gp, "audit_cache", lambda root: baseline)
    monkeypatch.setattr(gp, "audit_snapshot", lambda path, *, seen_sources: snapshot)
    monkeypatch.setattr(sys, "argv", ["coverage", "PRIVATE_PATH"])
    return baseline, snapshot


def test_cli_never_grants_gap_exemption(monkeypatch, capsys):
    setup_cli(monkeypatch)
    assert gp.main() == 2
    out = capsys.readouterr()
    result = json.loads(out.out)
    assert not out.err and "PRIVATE" not in out.out
    assert result["unchanged_input_issues"] == ["missing_regular_minutes"]
    assert result["categories"]["full_empty_coverage"] == 1


@pytest.mark.parametrize("change", ["snapshot", "count", "repeat", "cache"])
def test_cli_omits_counts_when_evidence_is_unreliable(monkeypatch, capsys, change):
    baseline, snapshot = setup_cli(monkeypatch)
    if change == "snapshot":
        updated = deepcopy(snapshot)
        updated["probes"][0]["returned_records"] = 1
        replies = iter([snapshot, updated])
        monkeypatch.setattr(gp, "audit_snapshot", lambda path, *, seen_sources: next(replies))
    elif change == "count":
        baseline["missing_regular_minutes"] += 1
    elif change == "repeat":
        sys.argv.append("COPY")
    else:
        baseline["manifest_sha256"] = {"PRIVATE": "a" * 64}
        monkeypatch.setattr(gp, "sha256", lambda path: "b" * 64)
    assert gp.main() == 2
    out = capsys.readouterr()
    assert not out.err and "PRIVATE" not in out.out
    assert json.loads(out.out) == {"status": "review_required", "issues": ["invalid_gap_or_probe_evidence"]}


@pytest.mark.parametrize("source", ["shared", "hardlink", "changed_after_join", "distinct"])
def test_cli_requires_separate_empty_responses_across_manifests(tmp_path, monkeypatch, capsys, source):
    """One empty file cannot support two half-minute requests in separate manifests."""
    baseline = dict(missing_intervals=[GAP], missing_regular_minutes=1,
                    source_sha256={}, manifest_sha256={}, issues=["missing_regular_minutes"])
    monkeypatch.setattr(gp, "audit_cache", lambda root: baseline)
    first = tmp_path / "PRIVATE.json"
    first.write_text(json.dumps({"trades": None, "next_page_token": None}))
    second = first
    if source != "shared":
        second = tmp_path / "other" / first.name
        second.parent.mkdir()
        if source == "hardlink":
            second.hardlink_to(first)
        else:
            second.write_bytes(first.read_bytes())
    if source == "changed_after_join":
        original = gp.coverage

        def join(gaps, probes):
            result = original(gaps, probes)
            second.unlink()
            second.hardlink_to(first)
            return result

        monkeypatch.setattr(gp, "coverage", join)

    middle = "2021-05-05T15:27:30Z"
    args = ["coverage"]
    for index, (path, left, right) in enumerate([(first, START, middle), (second, middle, END)]):
        probe = dict(start=left, end_exclusive=right, observed_at="2021-05-06T00:00:00Z",
                     http_status=200, response_file=path.name, response_sha256=gp.sha256(path))
        manifest = path.parent / f"PRIVATE-{index}.json"
        manifest.write_text(json.dumps(dict(endpoint="https://data.alpaca.markets/v2/stocks/trades",
                                            symbol="SPY", feed="sip", probes=[probe])))
        args.append(str(manifest))
    monkeypatch.setattr(sys, "argv", args)
    assert gp.main() == 2
    out = capsys.readouterr()
    assert not out.err and "PRIVATE" not in out.out and str(tmp_path) not in out.out
    result = json.loads(out.out)
    if source == "distinct":
        assert result["categories"]["full_empty_coverage"] == 1
        assert result["queries"] == 2
        assert result["unchanged_input_issues"] == baseline["issues"]
    else:
        assert result == {"status": "review_required", "issues": ["invalid_gap_or_probe_evidence"]}
