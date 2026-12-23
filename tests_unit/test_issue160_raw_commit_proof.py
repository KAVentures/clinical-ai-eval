"""Original raw commit proofs agree with native Git and never infer missing history."""
import hashlib
import subprocess

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_raw_commit_proof as proof
from tests_unit.test_issue160_dependency_branch_audit import graph, git


def bodies(root, commits):
    return {oid: subprocess.check_output(["git", "-C", str(root), "cat-file", "commit", oid])
            for oid in commits}


def freeze(objects, queries):
    value = proof.freeze([{"commit_oid": oid, "raw_body_sha256": hashlib.sha256(raw).hexdigest()}
                          for oid, raw in objects.items()], queries)
    return value, value["sha256"], objects


def query(kind, left, right):
    return {"kind": kind, "left": left, "right": right}


def capture(args):
    return proof.capture(*args, authorized=True)


@pytest.fixture
def ready(graph):
    root, roster, base = graph
    main, candidate = roster["main_commit"], roster["candidate_commit"]
    first, other, stacked = [row["head_commit"] for row in roster["branches"][:3]]
    endpoints = [main, candidate, first, other, stacked]
    commits = git(root, "rev-list", *endpoints).splitlines()
    objects = bodies(root, commits)
    queries = [query("ancestor", base, candidate), query("ancestor", first, candidate),
               query("ancestor", other, candidate), query("ancestor", candidate, candidate),
               query("merge_base", main, first), query("merge_base", stacked, candidate),
               query("merge_base", other, candidate)]
    return freeze(objects, queries)


def test_complete_raw_graph_matches_native_ancestry_and_merge_bases(graph, ready):
    root, _, _ = graph
    result = capture(ready)
    p = result["payload"]
    assert p["all_supplied_commit_hashes_reproduced"]
    assert p["all_supplied_parent_histories_complete"]
    assert p["missing_parent_oids"] == []
    assert p["commit_count"] == len(ready[-1])
    assert p["aggregate_commit_bytes"] == sum(map(len, ready[-1].values()))
    assert all(not p[key] for key in proof.FLAGS)
    for row in p["commits"]:
        oid = row["commit_oid"]
        assert row["root_tree_oid"] == git(root, "rev-parse", oid + "^{tree}")
        assert row["ordered_parent_oids"] == git(root, "show", "-s", "--format=%P", oid).split()
    for row in p["queries"]:
        left, right = row["left"], row["right"]
        if row["kind"] == "ancestor":
            assert row["ancestor"] == gate.Git(root).ancestor(left, right)
            if row["ancestor"]:
                chain = row["verified_descendant_to_ancestor_path"]
                assert chain[0] == right and chain[-1] == left
                for child, parent in zip(chain, chain[1:]):
                    assert parent in git(root, "show", "-s", "--format=%P", child).split()
            else:
                assert row["verified_descendant_to_ancestor_path"] is None
        else:
            assert row["state"] == "unique_merge_base_proven"
            assert row["merge_base_oids"] == sorted(git(root, "merge-base", "--all", left, right).split())
    assert proof.verify(result, result["sha256"], *ready, authorized=True) == result


def test_partial_history_positive_chain_but_no_negative_or_merge_base(graph):
    root, roster, base = graph
    candidate, main = roster["candidate_commit"], roster["main_commit"]
    parent = git(root, "rev-parse", candidate + "^")
    other = roster["branches"][1]["head_commit"]
    objects = bodies(root, [candidate, parent, other, main])
    args = freeze(objects, [query("ancestor", parent, candidate), query("ancestor", other, candidate),
                            query("merge_base", main, candidate)])
    rows = capture(args)["payload"]["queries"]
    assert rows[0]["state"] == "ancestor_proven"
    assert rows[0]["verified_descendant_to_ancestor_path"] == [candidate, parent]
    assert not rows[0]["right_history_complete"]
    assert rows[1]["state"] == "unknown_incomplete_history" and rows[1]["ancestor"] is None
    assert rows[2]["state"] == "unknown_incomplete_history" and rows[2]["merge_base_oids"] is None
    assert base not in objects


def test_criss_cross_has_multiple_merge_bases_and_disconnected_history(tmp_path):
    root = tmp_path / "git"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic")
    git(root, "config", "user.email", "test@example.invalid")
    tree = subprocess.check_output(["git", "-C", str(root), "mktree"], input=b"").decode().strip()

    def commit(message, *parents):
        args = ["commit-tree", tree]
        for parent in parents:
            args += ["-p", parent]
        return git(root, *args, "-m", message)

    base = commit("base")
    a, b = commit("left", base), commit("right", base)
    x, y = commit("merge A then B", a, b), commit("merge B then A", b, a)
    orphan = commit("unrelated root")
    objects = bodies(root, [base, a, b, x, y, orphan])
    result = capture(freeze(objects, [query("merge_base", x, y), query("merge_base", x, orphan),
                                      query("ancestor", orphan, x)]))["payload"]
    first, second, third = result["queries"]
    assert first["state"] == "multiple_merge_bases_proven"
    assert first["merge_base_oids"] == sorted([a, b])
    assert first["merge_base_oids"] == sorted(git(root, "merge-base", "--all", x, y).split())
    assert second["state"] == "no_common_ancestor_proven" and second["merge_base_oids"] == []
    assert third["state"] == "not_ancestor_proven" and third["ancestor"] is False
    assert result["all_supplied_parent_histories_complete"]


def synthetic(headers=None):
    raw = b"tree " + b"a"*40 + b"\nauthor Test <test@example.invalid> 1 +0000\n"
    raw += b"committer Test <test@example.invalid> 1 +0000\n"
    raw += b"gpgsig -----BEGIN PGP SIGNATURE-----\n opaque\n parent not-a-real-parent\n"
    if headers:
        raw += headers
    return raw + b"\nmessage\n"


def test_multiline_signature_is_not_parsed_as_parent_or_authenticated():
    raw = synthetic()
    oid = proof._commit_oid(raw)
    row = proof.parse_commit(raw, oid)
    assert row["ordered_parent_oids"] == [] and row["root_tree_oid"] == "a"*40
    p = capture(freeze({oid: raw}, [query("ancestor", oid, oid)]))["payload"]
    assert not p["commit_signatures_verified"] and not p["commit_authors_authenticated"]


@pytest.mark.parametrize("headers", [b"tree " + b"b"*40 + b"\n",
                                      b"parent " + b"b"*40 + b"\n",
                                      b"author duplicate\n", b"committer duplicate\n",
                                      b"invalidheader\n", b"bad\x00header data\n"])
def test_malformed_headers_refused_even_when_raw_oid_recomputed(headers):
    raw = synthetic(headers)
    with pytest.raises(gate.GateError):
        proof.parse_commit(raw, proof._commit_oid(raw))


@pytest.mark.parametrize("kind", ["missing", "extra", "modified", "wrong_type", "wrong_pin",
                                  "wrong_raw_pin", "byte_budget", "traversal_budget", "unauthorized"])
def test_invalid_commit_evidence_refused(ready, monkeypatch, kind):
    args = list(ready)
    args[-1] = dict(args[-1])
    oid = next(iter(args[-1]))
    allowed = True
    if kind == "missing":
        del args[-1][oid]
    elif kind == "extra":
        args[-1]["f"*40] = b"extra"
    elif kind == "modified":
        args[-1][oid] += b"modified"
    elif kind == "wrong_type":
        args[-1][oid] = "not bytes"
    elif kind == "wrong_pin":
        args[1] = "f"*64
    elif kind == "wrong_raw_pin":
        p = args[0]["payload"]
        rows = [dict(row, raw_body_sha256="f"*64) if row["commit_oid"] == oid else row
                for row in p["commit_commitments"]]
        args[0] = proof.freeze(rows, p["queries"])
        args[1] = args[0]["sha256"]
    elif kind == "byte_budget":
        monkeypatch.setattr(proof, "MAX_BYTES", 1)
    elif kind == "traversal_budget":
        monkeypatch.setattr(proof, "MAX_TRAVERSAL", 1)
    else:
        allowed = 1
    with pytest.raises(gate.GateError):
        proof.capture(*args, authorized=allowed)


def test_plan_requires_exact_endpoint_roster_and_unique_queries(ready):
    p = ready[0]["payload"]
    rows, queries = p["commit_commitments"], p["queries"]
    with pytest.raises(gate.GateError):
        proof.freeze(rows + [rows[0]], queries)
    with pytest.raises(gate.GateError):
        proof.freeze(rows, queries + [queries[0]])
    with pytest.raises(gate.GateError):
        proof.freeze(rows, [query("ancestor", "f"*40, queries[0]["right"])])


def test_resealed_report_does_not_make_incomplete_history_complete(ready):
    result = capture(ready)
    forged = gate.seal(proof.REPORT, dict(result["payload"], commit_signatures_verified=True))
    with pytest.raises(gate.GateError, match="does not reproduce"):
        proof.verify(forged, forged["sha256"], *ready, authorized=True)


def test_cli_exact_raw_commit_directory_and_replay(ready, tmp_path, capsys):
    plan, pin, objects = ready
    p = plan["payload"]
    commitments, queries = tmp_path / "commitments.json", tmp_path / "queries.json"
    gate.write_json(commitments, p["commit_commitments"])
    gate.write_json(queries, p["queries"])
    original = tmp_path / "raw"
    original.mkdir()
    for oid, raw in objects.items():
        (original / (oid + ".commit")).write_bytes(raw)
    frozen, report, replay = (tmp_path / name for name in ("plan.json", "proof.json", "replay.json"))
    flags = ["--confirm-private-custody"]
    assert proof.main(["freeze", "--commitments", str(commitments), "--queries", str(queries),
                       "--output", str(frozen), *flags]) == 0
    assert capsys.readouterr().out.strip() == pin
    flags += ["--plan", str(frozen), "--plan-sha256", pin, "--objects", str(original)]
    assert proof.main(["capture", *flags, "--output", str(report)]) == 0
    rp = capsys.readouterr().out.strip()
    assert proof.main(["verify", *flags, "--report", str(report), "--report-sha256", rp,
                       "--output", str(replay)]) == 0
    assert report.read_bytes() == replay.read_bytes()
    (original / "unexpected.commit").write_bytes(b"unexpected")
    assert proof.main(["capture", *flags, "--output", str(tmp_path / "bad.json")]) == 2
