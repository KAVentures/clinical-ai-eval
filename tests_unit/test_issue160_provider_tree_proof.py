"""Real Git tree-object proofs, without reading any original blob content."""
import copy
import subprocess

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_provider_tree_proof as proof
from tests_unit.test_issue160_citation_traceability import git, write, commit


def export(root, revision):
    """Model the recursive provider JSON from a real Git object inventory."""
    tree = git(root, "rev-parse", revision + "^{tree}")
    raw = subprocess.check_output(["git", "-C", str(root), "ls-tree", "-r", "-t", "-z",
                                   "--full-tree", revision])
    rows = []
    for line in raw.split(b"\0"):
        if not line:
            continue
        header, path = line.split(b"\t", 1)
        mode, kind, oid = header.decode("ascii").split(" ")
        rows.append({"path": path.decode("utf-8"), "mode": mode, "type": kind, "sha": oid})
    return {"sha": tree, "tree": rows, "truncated": False}


@pytest.fixture
def tree_graph(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic reviewer")
    git(root, "config", "user.email", "review@example.invalid")
    git(root, "config", "core.filemode", "true")
    for path in ("a.txt", "a/item.txt", "a/child/value.txt", "a-thing", "a0",
                 "b/item.txt", "b/child/value.txt", "résumé.txt",
                 "tests_unit/test_source.py", "tools/run.sh"):
        write(root, path, "same synthetic content\n")
    (root / "tools/run.sh").chmod(0o755)
    (root / "link").symlink_to("a.txt")
    first = commit(root, "real tree")
    # Explicit gitlink uses a real existing commit; never dereference it.
    git(root, "update-index", "--add", "--cacheinfo", "160000", first, "submodule")
    second = git(root, "write-tree")
    # Construct one tree object with an empty directory (not representable
    # in the ordinary Git index). Its directory reference must still hash.
    empty = subprocess.check_output(["git", "-C", str(root), "mktree"], input=b"").decode().strip()
    data = subprocess.check_output(["git", "-C", str(root), "ls-tree", second])
    data += ("040000 tree " + empty + "\tempty\n").encode()
    full = subprocess.check_output(["git", "-C", str(root), "mktree"], input=data).decode().strip()
    head = git(root, "commit-tree", full, "-p", first, "-m", "exact tree with gitlink and empty directory")
    return root, head, export(root, head)


def capture(value):
    return proof.capture(value, value["sha"], gate.digest(value), authorized=True)


def test_native_tree_hashes_and_flat_entries_match_real_git(tree_graph):
    root, commit, value = tree_graph
    result, leaves = proof.reconstruct(value, value["sha"], input_pin=gate.digest(value))
    p = result["payload"]
    assert leaves == gate.Git(root).tree(commit)
    assert p["complete_flat_tree_sha256"] == gate._tree_digest(leaves)
    assert p["root_tree_oid"] == git(root, "rev-parse", commit + "^{tree}")
    assert p["leaf_path_count"] == len(leaves) == 12
    assert p["gitlink_path_count"] == 1
    assert leaves["link"]["mode"] == "120000"
    assert leaves["tools/run.sh"]["mode"] == "100755"
    assert leaves["submodule"]["type"] == "commit"
    assert any(row["path"] == "empty" and row["direct_entry_count"] == 0 for row in p["directories"])
    assert p["distinct_directory_object_count"] < p["directory_object_reference_count"]
    assert p["recursive_entry_count"] == sum(row["direct_entry_count"] for row in p["directories"])
    assert p["all_declared_directory_object_hashes_reproduced"]
    assert all(not p[key] for key in proof.FLAGS)
    assert proof.verify(result, result["sha256"], value, value["sha"], gate.digest(value),
                        authorized=True) == result


def test_response_order_and_advisory_fields_not_git_object_content(tree_graph):
    _, _, original = tree_graph
    first = capture(original)["payload"]
    value = copy.deepcopy(original)
    value["tree"].reverse()
    value["url"] = "https://example.invalid/tree"
    for row in value["tree"]:
        row["url"] = "https://example.invalid/entry"
        if row["type"] == "blob":
            row["size"] = 9999
    second = capture(value)["payload"]
    assert first["complete_flat_tree_sha256"] == second["complete_flat_tree_sha256"]
    assert first["directories"] == second["directories"]
    assert first["provider_tree_export_sha256"] != second["provider_tree_export_sha256"]


def test_empty_root_hash_reproduces_without_inventing_paths(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    git(root, "init", "-b", "main")
    oid = subprocess.check_output(["git", "-C", str(root), "mktree"], input=b"").decode().strip()
    value = {"sha": oid, "tree": [], "truncated": False}
    p = capture(value)["payload"]
    assert p["leaf_path_count"] == 0 and p["directory_object_reference_count"] == 1
    assert p["complete_flat_tree_sha256"] == gate._tree_digest({})


@pytest.mark.parametrize("kind", ["truncated", "duplicate", "omitted", "missing_parent",
                                  "wrong_blob_oid", "wrong_directory_oid", "wrong_root",
                                  "wrong_mode", "unsafe_path", "unexpected_field", "size_bool",
                                  "unknown_kind", "file_directory_conflict", "deep_path"])
def test_invalid_or_incomplete_recursive_inventory_refused(tree_graph, kind):
    _, _, original = tree_graph
    value = copy.deepcopy(original)
    rows = value["tree"]
    leaf = next(row for row in rows if row["path"] == "a.txt")
    if kind == "truncated":
        value["truncated"] = True
    elif kind == "duplicate":
        rows.append(copy.deepcopy(leaf))
    elif kind == "omitted":
        rows.remove(leaf)
    elif kind == "missing_parent":
        rows.remove(next(row for row in rows if row["path"] == "a"))
    elif kind == "wrong_blob_oid":
        leaf["sha"] = "f"*40
    elif kind == "wrong_directory_oid":
        next(row for row in rows if row["path"] == "a")["sha"] = "f"*40
    elif kind == "wrong_root":
        value["sha"] = "f"*40
    elif kind == "wrong_mode":
        leaf["mode"] = "100755"
    elif kind == "unsafe_path":
        leaf["path"] = "../outside"
    elif kind == "unexpected_field":
        leaf["approved"] = True
    elif kind == "size_bool":
        leaf["size"] = True
    elif kind == "unknown_kind":
        leaf["type"] = "tree"
    elif kind == "file_directory_conflict":
        rows.append(dict(leaf, path="a.txt/child"))
    else:
        leaf["path"] = "/".join(["a"] * (proof.MAX_DEPTH + 1))
    with pytest.raises(gate.GateError):
        capture(value)


def test_independent_root_and_input_pin_required(tree_graph):
    _, _, value = tree_graph
    with pytest.raises(gate.GateError, match="root tree differs"):
        proof.capture(value, "f"*40, gate.digest(value), authorized=True)
    with pytest.raises(gate.GateError, match="export pin differs"):
        proof.capture(value, value["sha"], "f"*64, authorized=True)
    with pytest.raises(gate.GateError, match="explicit private"):
        proof.capture(value, value["sha"], gate.digest(value), authorized=1)


@pytest.mark.parametrize("constant,value", [("MAX_ENTRIES", 1), ("MAX_BYTES", 1), ("MAX_DEPTH", 1)])
def test_bounded_tree_proof_refuses_excessive_input(tree_graph, monkeypatch, constant, value):
    _, _, exported = tree_graph
    monkeypatch.setattr(proof, constant, value)
    with pytest.raises(gate.GateError):
        capture(exported)


def test_resealed_report_does_not_replace_original_tree(tree_graph):
    _, _, value = tree_graph
    result = capture(value)
    forged = gate.seal(proof.SCHEMA, dict(result["payload"], merge_authorized=True))
    with pytest.raises(gate.GateError, match="does not reproduce"):
        proof.verify(forged, forged["sha256"], value, value["sha"], gate.digest(value), authorized=True)


def test_cli_exclusive_private_capture_and_verify(tree_graph, tmp_path, capsys):
    _, _, value = tree_graph
    original = tmp_path / "export.json"
    gate.write_json(original, value)
    report, verified = tmp_path / "proof.json", tmp_path / "verified.json"
    args = ["--tree-export", str(original), "--tree-export-sha256", gate.digest(value),
            "--root-tree-oid", value["sha"]]
    assert proof.main(["capture", *args, "--output", str(report)]) == 2
    flags = [*args, "--confirm-private-custody"]
    assert proof.main(["capture", *flags, "--output", str(report)]) == 0
    pin = capsys.readouterr().out.strip()
    assert proof.main(["verify", *flags, "--report", str(report), "--report-sha256", pin,
                       "--output", str(verified)]) == 0
    assert report.read_bytes() == verified.read_bytes()
    assert proof.main(["capture", *flags, "--output", str(report)]) == 2
