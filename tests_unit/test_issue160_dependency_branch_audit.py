"""Dependency branch audit against actual synthetic Git graphs, no candidate execution."""
import copy
import subprocess

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.DEVNULL).decode().strip()


def put(root, path, text):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def commit(root, message):
    git(root, "add", "-A")
    git(root, "commit", "-m", message)
    return git(root, "rev-parse", "HEAD")


def branch(number, base, head, *, draft=False, base_ref="main"):
    return {"number": number, "title": "Synthetic dependency %d" % number,
            "draft": draft, "base_ref": base_ref, "base_commit": base, "head_commit": head}


def roster(main, candidate, rows):
    return {"schema": audit.ROSTER, "issue": 160, "repository": audit.REPOSITORY,
            "candidate_pr": 162, "object_format": "sha1", "main_commit": main,
            "candidate_commit": candidate, "scope_note": "Synthetic only", "branches": rows}


@pytest.fixture
def graph(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic reviewer")
    git(root, "config", "user.email", "review@example.invalid")
    put(root, "common.py", "original\n")
    put(root, "remove.py", "remove me\n")
    base = commit(root, "original")
    git(root, "checkout", "-b", "first")
    put(root, "common.py", "first\n")
    put(root, "first.py", "new\n")
    (root / "remove.py").unlink()
    first = commit(root, "first proposal")
    git(root, "checkout", "-b", "stacked")
    put(root, "stacked.py", "stacked\n")
    stacked = commit(root, "stacked proposal")
    git(root, "checkout", "-b", "other", base)
    put(root, "common.py", "other\n")
    put(root, "second.py", "new\n")
    other = commit(root, "second proposal")
    git(root, "checkout", "main")
    put(root, "unrelated.py", "main advance\n")
    main = commit(root, "main advance")
    git(root, "checkout", "-b", "candidate")
    git(root, "merge", "--no-edit", "first")
    put(root, "common.py", "original\n")  # an ancestor's change was reverted
    put(root, "second.py", "different\n")
    candidate = commit(root, "later candidate changes")
    value = roster(main, candidate, [branch(1, main, first), branch(2, base, other),
                                     branch(3, first, stacked, draft=True, base_ref="first"),
                                     branch(4, main, main)])
    return root, value, base


def test_exact_capture_and_replay(graph):
    root, value, base = graph
    result = audit.capture(root, value, audit.pin_roster(value))
    p = result["payload"]
    assert p["branch_count"] == 4
    assert p["source_reference_count"] == 6
    assert p["branches_with_all_proposed_paths_matching_candidate"] == 0
    assert p["branches_with_empty_proposal"] == 1
    assert all(p[k] is False for k in audit.FLAGS)
    first, other, stacked, empty = p["branches"]
    assert first["fork_commit"] == base
    assert not first["fork_is_declared_base"]
    assert first["head_is_ancestor_of_candidate"]
    assert first["candidate_counts"] == {"matches_proposal": 2, "matches_fork_base": 1,
                                         "different_from_both": 0}
    assert not first["all_proposed_paths_match_candidate"]
    assert other["candidate_counts"]["different_from_both"] == 1
    assert stacked["fork_is_declared_base"]
    assert [r["path"] for r in stacked["paths"]] == ["stacked.py"]
    assert empty["empty_proposal"] and not empty["all_proposed_paths_match_candidate"]
    assert p["shared_proposal_paths"][0]["path"] == "common.py"
    assert p["shared_proposal_paths"][0]["different_proposed_entries"]
    assert audit.verify(result, result["sha256"], root, value, audit.pin_roster(value)) == result
    assert git(root, "status", "--porcelain") == ""


def test_exact_match_without_ancestry(graph):
    root, value, _ = graph
    put(root, "common.py", "other\n")
    put(root, "second.py", "new\n")
    value["candidate_commit"] = commit(root, "same content as other without merge")
    other = audit.capture(root, value, audit.pin_roster(value))["payload"]["branches"][1]
    assert other["all_proposed_paths_match_candidate"]
    assert not other["head_is_ancestor_of_candidate"]
    assert other["semantic_review_still_required"] and not other["supersession_authorized"]


@pytest.mark.parametrize("mode", ["schema", "repository", "issue", "candidate", "format", "empty",
                                  "duplicate", "self", "head", "base", "draft", "title", "ref",
                                  "scope", "extra", "row_extra", "boolean", "oversized"])
def test_bad_roster_rejected(graph, mode):
    _, value, _ = graph
    row = value["branches"][0]
    if mode == "schema": value["schema"] = "other"
    elif mode == "repository": value["repository"] = "other/repo"
    elif mode == "issue": value["issue"] = True
    elif mode == "candidate": value["candidate_pr"] = 0
    elif mode == "format": value["object_format"] = "sha512"
    elif mode == "empty": value["branches"] = []
    elif mode == "duplicate": value["branches"].append(copy.deepcopy(row))
    elif mode == "self": row["number"] = 162
    elif mode == "head": row["head_commit"] = "HEAD"
    elif mode == "base": row["base_commit"] = "main"
    elif mode == "draft": row["draft"] = 1
    elif mode == "title": row["title"] = "\ninvalid"
    elif mode == "ref": row["base_ref"] = ""
    elif mode == "scope": value["scope_note"] = ""
    elif mode == "extra": value["merge_authorized"] = True
    elif mode == "row_extra": row["approved"] = True
    elif mode == "boolean": row["number"] = True
    else: value["branches"] *= 40
    with pytest.raises(ValueError):
        audit.pin_roster(value)


def test_roster_order_is_canonical(graph):
    _, value, _ = graph
    pin = audit.pin_roster(value)
    value["branches"].reverse()
    assert audit.pin_roster(value) == pin


def test_wrong_pin_and_unavailable_commit(graph):
    root, value, _ = graph
    with pytest.raises(ValueError):
        audit.capture(root, value, "0" * 64)
    value["branches"][0]["head_commit"] = "0" * 40
    with pytest.raises(ValueError):
        audit.capture(root, value, audit.pin_roster(value))


def test_wrong_main_ancestry(graph):
    root, value, _ = graph
    value["candidate_commit"] = value["branches"][1]["head_commit"]
    with pytest.raises(ValueError):
        audit.capture(root, value, audit.pin_roster(value))


@pytest.mark.parametrize("flag", audit.FLAGS)
def test_resealed_overclaim_refused(graph, flag):
    root, value, _ = graph
    pin = audit.pin_roster(value)
    result = audit.capture(root, value, pin)
    forged = gate.seal(audit.REPORT, dict(result["payload"], **{flag: True}))
    with pytest.raises(ValueError):
        audit.verify(forged, forged["sha256"], root, value, pin)


@pytest.mark.parametrize("before,proposed,observed,expected", [
    (None, "new", None, "matches_fork_base"), (None, "new", "new", "matches_proposal"),
    (None, "new", "different", "different_from_both"), ("old", None, None, "matches_proposal"),
    ("old", None, "old", "matches_fork_base"), ("old", None, "different", "different_from_both"),
    ("old", "new", None, "different_from_both"), ("old", "new", "old", "matches_fork_base"),
    ("old", "new", "new", "matches_proposal"), ("old", "new", "different", "different_from_both"),
])
def test_path_state(before, proposed, observed, expected):
    assert audit._state(before, proposed, observed) == expected


def test_overlapping_proposals_and_prefixes():
    def p(path, entry): return {"path": path, "proposed_entry": entry}
    rows = [{"number": 1, "paths": [p("a", "one"), p("shared", None), p("same", "s")]},
            {"number": 2, "paths": [p("a/b", "two"), p("shared", "new"), p("same", "s")]},
            {"number": 3, "paths": [p("a/c", None)]}]
    shared, prefixes = audit._overlap(rows)
    assert [r["path"] for r in shared] == ["same", "shared"]
    assert not shared[0]["different_proposed_entries"] and shared[1]["different_proposed_entries"]
    assert prefixes == [{"prefix": "a", "descendant": "a/b", "prefix_proposing_prs": [1],
                         "descendant_proposing_prs": [2]}]


def test_ambiguous_merge_base_refused():
    class Ambiguous:
        def commit(self, oid): return oid
        def _run(self, *args): return b"a\nb\n"
    with pytest.raises(ValueError):
        audit._merge_base(Ambiguous(), "x", "y")


def test_reference_limit(graph, monkeypatch):
    root, value, _ = graph
    monkeypatch.setattr(audit, "MAX_REFERENCES", 2)
    with pytest.raises(ValueError):
        audit.capture(root, value, audit.pin_roster(value))


def test_cli_exclusive_and_replay(graph, tmp_path):
    root, value, _ = graph
    frozen, report, replay = (tmp_path / name for name in ("roster.json", "report.json", "replay.json"))
    gate.write_json(frozen, value)
    pin = audit.pin_roster(value)
    args = ["--repository", str(root), "--roster", str(frozen), "--roster-sha256", pin]
    assert audit.main(["pin-roster", "--roster", str(frozen)]) == 0
    assert audit.main(["capture", *args, "--output", str(report)]) == 0
    report_pin = gate.read_json(report)["sha256"]
    assert audit.main(["verify", *args, "--output", str(replay), "--report", str(report),
                       "--report-sha256", report_pin]) == 0
    assert report.read_bytes() == replay.read_bytes()
    assert audit.main(["capture", *args, "--output", str(report)]) == 2
    assert audit.main(["capture", *args, "--output", str(root / "unsafe.json")]) == 2
    assert not (root / "unsafe.json").exists()
