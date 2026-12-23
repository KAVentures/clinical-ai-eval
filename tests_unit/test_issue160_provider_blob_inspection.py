"""Original blob inspection preserves exact four-sided source review boundaries."""
import copy
import subprocess

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_private_source_preview as preview
from tools import issue160_provider_blob_inspection as blob
from tools import issue160_provider_source_tree_review as source
from tests_unit.test_issue160_dependency_branch_audit import graph, put, commit
from tests_unit.test_issue160_provider_source_tree_review import inputs


def prepare(root, roster, selected=None):
    original = inputs(root, roster)
    observed = source.capture(*original, authorized=True)
    if selected is None:
        selected = [{"dependency_pr": row["number"], "path": path["path"]}
                    for row in observed["payload"]["branches"] for path in row["paths"]]
    plan = blob.freeze(observed, observed["sha256"], selected, authorized=True)
    blobs = {oid: subprocess.check_output(["git", "-C", str(root), "cat-file", "blob", oid])
             for oid in plan["payload"]["required_regular_blob_oids"]}
    return plan, plan["sha256"], observed, observed["sha256"], original, blobs


@pytest.fixture
def ready(graph):
    root, roster, _ = graph
    return prepare(root, roster)


def capture(args):
    return blob.capture(*args, authorized=True)


def test_all_selected_references_match_canonical_local_preview(graph, ready):
    root, roster, _ = graph
    result = capture(ready)
    p = result["payload"]
    reader = preview.BlobReader(gate.Git(root))
    native = ready[2]["payload"]
    index = blob._index(native)
    assert p["selected_reference_count"] == p["total_reference_count"] == 6
    assert p["selected_unique_path_count"] == 5
    assert p["selected_nonmatching_reference_count"] == 4
    assert p["unselected_reference_count"] == 0
    assert p["all_selected_regular_blob_hashes_reproduced"]
    assert p["original_provider_source_tree_review_reproduced"]
    assert p["native_commit_ancestry_and_fork_replay_required"]
    assert p["required_regular_blob_count"] == p["verified_regular_blob_count"] == len(ready[-1])
    assert p["unique_blob_bytes_read"] == sum(map(len, ready[-1].values()))
    assert all(not p[key] for key in blob.FLAGS)
    for row in p["previews"]:
        branch, path = index[(row["dependency_pr"], row["path"])]
        expected = preview._preview({"task_id": row["selection_id"], "dependency_pr": branch["number"],
                                     "path": path["path"], "review_reasons": [],
                                     "candidate_state": path["candidate_state"],
                                     **{side + "_entry": path[side + "_entry"] for side in preview.SIDES}}, reader)
        assert row["sides"] == expected["sides"]
        assert row["comparisons"] == expected["comparisons"]
        assert not row["semantically_resolved"] and not row["native_review_task_created"]
        assert row["manual_review_required"]
    assert blob.verify(result, result["sha256"], *ready, authorized=True) == result


def test_exact_scope_selection_does_not_read_other_objects(graph):
    root, roster, _ = graph
    args = prepare(root, roster, [{"dependency_pr": 1, "path": "common.py"}])
    p = capture(args)["payload"]
    assert p["selected_reference_count"] == 1
    assert p["unselected_reference_count"] == 5
    assert p["selected_nonmatching_reference_count"] == 1
    row = p["previews"][0]
    assert row["candidate_state"] == "matches_fork_base"
    delta = row["comparisons"][1]
    assert delta["state"] == "text_difference"
    assert "-first\n" in delta["diff_lines"]
    assert "+original\n" in delta["diff_lines"]
    assert len(args[-1]) == 2


def test_explicit_matching_reference_remains_open(graph):
    root, roster, _ = graph
    p = capture(prepare(root, roster, [{"dependency_pr": 1, "path": "first.py"}]))["payload"]
    assert p["selected_nonmatching_reference_count"] == 0
    assert p["previews"][0]["comparisons"][1]["state"] == "exact_entry_equal"
    assert p["previews"][0]["manual_review_required"]
    assert p["closed_dependency_count"] == 0


@pytest.mark.parametrize("kind", ["missing", "extra", "modified", "wrong_type", "oversize", "aggregate"])
def test_original_selected_blob_bytes_are_mandatory(ready, monkeypatch, kind):
    args = list(ready)
    args[-1] = dict(args[-1])
    oid = next(iter(args[-1]))
    if kind == "missing":
        del args[-1][oid]
    elif kind == "extra":
        args[-1]["f"*40] = b"unexpected"
    elif kind == "modified":
        args[-1][oid] += b"modified"
    elif kind == "wrong_type":
        args[-1][oid] = "not bytes"
    elif kind == "oversize":
        monkeypatch.setattr(blob, "MAX_BLOB_BYTES", 1)
    else:
        monkeypatch.setattr(blob, "MAX_TOTAL_BLOB_BYTES", 1)
    with pytest.raises(gate.GateError):
        capture(args)


@pytest.mark.parametrize("selection", [[], [{"dependency_pr": 1, "path": "../bad"}],
                                       [{"dependency_pr": 999, "path": "common.py"}],
                                       [{"dependency_pr": 1, "path": "unrelated.py"}],
                                       [{"dependency_pr": 1, "path": "common.py"}]*2])
def test_invalid_scope_refused(ready, selection):
    with pytest.raises(gate.GateError):
        blob.freeze(ready[2], ready[3], selection, authorized=True)


def test_invalid_source_report_refused_before_any_blob_inspection(ready, monkeypatch):
    args = list(ready)
    p = copy.deepcopy(args[2]["payload"])
    p["branches"][0]["paths"][0]["candidate_state"] = "matches_proposal"
    changed = gate.seal(source.REPORT, p)
    args[2], args[3] = changed, changed["sha256"]
    selected = [{"dependency_pr": row["dependency_pr"], "path": row["path"]}
                for row in args[0]["payload"]["selected_references"]]
    args[0] = blob.freeze(changed, args[3], selected, authorized=True)
    args[1] = args[0]["sha256"]
    monkeypatch.setattr(blob, "RetainedBlobReader", lambda *a: pytest.fail("invalid report accessed blobs"))
    with pytest.raises(gate.GateError, match="does not reproduce"):
        capture(args)


def test_empty_binary_mode_and_nonregular_are_distinct():
    empty, binary, text = b"", b"\x00\xff", b"ordinary\n"
    objects = {preview._blob_oid(raw, "sha1"): raw for raw in (empty, binary, text)}
    reader = blob.RetainedBlobReader(objects, sorted(objects))
    def entry(raw, mode="100644"):
        return {"mode": mode, "type": "blob", "oid": preview._blob_oid(raw, "sha1")}
    old, old_lines = reader.side(None)
    new, new_lines = reader.side(entry(empty))
    assert new["size_bytes"] == 0 and new["line_count"] == 0
    assert preview._diff(old, new, old_lines, new_lines, ("fork", "proposed"))["state"] == "same_text_different_entry"
    opaque, opaque_lines = reader.side(entry(binary))
    assert opaque["preview_state"] == "not_utf8" and opaque_lines is None
    ordinary, ordinary_lines = reader.side(entry(text))
    executable, executable_lines = reader.side(entry(text, "100755"))
    assert preview._diff(ordinary, executable, ordinary_lines, executable_lines,
                         ("proposed", "candidate"))["state"] == "same_text_different_entry"
    symlink, symlink_lines = reader.side(entry(text, "120000"))
    assert symlink["preview_state"] == "symlink_not_read" and symlink_lines is None
    assert symlink["content_sha256"] is None
    gitlink, lines = reader.side({"mode": "160000", "type": "commit", "oid": "a"*40})
    assert gitlink["preview_state"] == "gitlink_not_read" and lines is None


def test_selected_byte_directory_checks_empty_file_and_refuses_symlink(tmp_path):
    root = tmp_path / "blobs"
    root.mkdir()
    raw = b""
    oid = preview._blob_oid(raw, "sha1")
    path = root / (oid + ".blob")
    path.write_bytes(raw)
    assert blob._read_blobs(root, [oid]) == {oid: raw}
    outside = tmp_path / "outside.blob"
    outside.write_bytes(raw)
    path.unlink()
    path.symlink_to(outside)
    with pytest.raises(gate.GateError):
        blob._read_blobs(root, [oid])


def test_resealed_report_cannot_close_a_review(ready):
    value = capture(ready)
    p = copy.deepcopy(value["payload"])
    p["previews"][0]["semantically_resolved"] = True
    forged = gate.seal(blob.REPORT, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        blob.verify(forged, forged["sha256"], *ready, authorized=True)


def test_cli_source_and_blob_custody_roundtrip(ready, tmp_path, capsys):
    plan, pp, observed, op, original, objects = ready
    source_plan, sp, roster, exports = original
    files = {}
    selected = [{"dependency_pr": row["dependency_pr"], "path": row["path"]}
                for row in plan["payload"]["selected_references"]]
    for name, value in (("source-review", observed), ("selection", selected), ("source-plan", source_plan),
                        ("roster", roster)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        files[name] = str(path)
    trees, blobs = tmp_path / "trees", tmp_path / "blobs"
    trees.mkdir()
    blobs.mkdir()
    for oid, value in exports.items():
        gate.write_json(trees / (oid + ".json"), value)
    for oid, raw in objects.items():
        (blobs / (oid + ".blob")).write_bytes(raw)
    frozen, report, replay = (tmp_path / name for name in ("plan.json", "report.json", "replay.json"))
    common = ["--source-review", files["source-review"], "--source-review-sha256", op,
              "--confirm-private-custody"]
    assert blob.main(["freeze", *common, "--selection", files["selection"], "--output", str(frozen)]) == 0
    assert capsys.readouterr().out.strip() == pp
    flags = [*common, "--inspection-plan", str(frozen), "--inspection-plan-sha256", pp,
             "--source-plan", files["source-plan"], "--source-plan-sha256", sp, "--roster", files["roster"],
             "--exports", str(trees), "--blobs", str(blobs)]
    assert blob.main(["capture", *flags, "--output", str(report)]) == 0
    rp = capsys.readouterr().out.strip()
    assert blob.main(["verify", *flags, "--report", str(report), "--report-sha256", rp,
                      "--output", str(replay)]) == 0
    assert report.read_bytes() == replay.read_bytes()
    (blobs / "extra.blob").write_bytes(b"unexpected")
    assert blob.main(["capture", *flags, "--output", str(tmp_path / "bad.json")]) == 2
