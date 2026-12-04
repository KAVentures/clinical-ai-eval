"""Private source previews use exact Git blob objects and bounded text, never execution."""
import copy
import hashlib

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_private_source_preview as preview
from tools import issue160_source_review_packets as packets
from tests_unit.test_issue160_source_review_packets import prepared
from tests_unit.test_issue160_dependency_branch_audit import graph, git, put


def inputs(prepared, select=None):
    value = packets.capture(*prepared)
    rows = value["payload"]["path_review_tasks"]
    if select is None:
        select = [rows[0]["task_id"]]
    plan = preview.freeze(value, value["sha256"], select, authorized=True)
    root, retained, retained_pin, roster, roster_pin = prepared
    return root, plan, plan["sha256"], value, value["sha256"], retained, retained_pin, roster, roster_pin


def test_private_preview_exact_immutable_blob_bytes(prepared):
    args = inputs(prepared)
    value = preview.capture(*args, authorized=True)
    p = value["payload"]
    assert p["selected_task_count"] == 1
    assert p["unselected_path_task_count"] == 3
    assert p["branch_review_count"] == 4
    row = p["previews"][0]
    assert row["dependency_pr"] == 1
    assert row["path"] == "common.py"
    assert row["candidate_state"] == "matches_fork_base"
    assert row["sides"]["fork"]["content_sha256"] == hashlib.sha256(b"original\n").hexdigest()
    assert row["sides"]["proposed"]["content_sha256"] == hashlib.sha256(b"first\n").hexdigest()
    assert row["sides"]["candidate"]["content_sha256"] == row["sides"]["fork"]["content_sha256"]
    assert row["sides"]["fork"]["entry"] == row["sides"]["candidate"]["entry"]
    assert p["unique_regular_blob_objects_considered"] == 2
    assert p["unique_blob_bytes_read"] == len(b"original\nfirst\n")
    comparison = row["comparisons"][0]
    assert comparison["state"] == "text_difference"
    assert "-original\n" in comparison["diff_lines"]
    assert "+first\n" in comparison["diff_lines"]
    assert row["comparisons"][2]["state"] == "exact_entry_equal"
    assert row["private_custody_required"]
    assert p["private_custody_required"]
    assert p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in preview.FLAGS)
    assert preview.verify(value, value["sha256"], *args, authorized=True) == value
    assert git(prepared[0], "status", "--porcelain") == ""


def test_worktree_edits_are_not_previewed(prepared):
    args = inputs(prepared)
    before = preview.capture(*args, authorized=True)
    put(prepared[0], "common.py", "UNCOMMITTED SECRET\n")
    after = preview.capture(*args, authorized=True)
    assert before == after
    assert "UNCOMMITTED SECRET" not in str(after)


def test_multiple_selected_tasks_reuse_blob_reads(prepared):
    value = packets.capture(*prepared)
    selected = [r["task_id"] for r in value["payload"]["path_review_tasks"] if r["path"] == "common.py"]
    args = inputs(prepared, list(reversed(selected)))
    p = preview.capture(*args, authorized=True)["payload"]
    assert p["selected_task_ids"] == list(reversed(selected))
    assert [row["dependency_pr"] for row in p["previews"]] == [2, 1]
    assert p["unique_regular_blob_objects_considered"] == 3
    assert p["unique_blob_bytes_read"] == len(b"original\nfirst\nother\n")


def test_no_source_read_without_explicit_authorization(prepared, monkeypatch):
    value = packets.capture(*prepared)
    selected = [value["payload"]["path_review_tasks"][0]["task_id"]]
    with pytest.raises(ValueError, match="authorization"):
        preview.freeze(value, value["sha256"], selected)
    args = inputs(prepared)
    monkeypatch.setattr(packets, "verify", lambda *a: pytest.fail("unapproved source review"))
    with pytest.raises(ValueError, match="authorization"):
        preview.capture(*args)


@pytest.mark.parametrize("selection", [[], ["bad"], ["f"*64], ["a"*64, "a"*64], "a"*64, None])
def test_invalid_or_unselected_task_ids_refused(prepared, selection):
    value = packets.capture(*prepared)
    with pytest.raises(ValueError):
        preview.freeze(value, value["sha256"], selection, authorized=True)


def test_selection_budget(prepared, monkeypatch):
    value = packets.capture(*prepared)
    ids = [row["task_id"] for row in value["payload"]["path_review_tasks"]]
    monkeypatch.setattr(preview, "MAX_SELECTED_TASKS", 1)
    with pytest.raises(ValueError, match="bounded"):
        preview.freeze(value, value["sha256"], ids, authorized=True)


def test_wrong_pins_fail_before_native_replay(prepared, monkeypatch):
    args = list(inputs(prepared))
    monkeypatch.setattr(packets, "verify", lambda *a: pytest.fail("bad pin accessed source"))
    for position in (2, 4, 6, 8):
        changed = args.copy()
        changed[position] = "f"*64
        with pytest.raises(ValueError):
            preview.capture(*changed, authorized=True)


def test_resealed_packet_is_not_a_replayed_packet(prepared):
    args = list(inputs(prepared))
    payload = copy.deepcopy(args[3]["payload"])
    payload["path_review_tasks"][0]["path"] = "elsewhere.py"
    forged = gate.seal(packets.SCHEMA, payload)
    selected = args[1]["payload"]["selected_task_ids"]
    plan = preview.freeze(forged, forged["sha256"], selected, authorized=True)
    args[1:5] = [plan, plan["sha256"], forged, forged["sha256"]]
    with pytest.raises(ValueError, match="does not reproduce"):
        preview.capture(*args, authorized=True)


def test_resealed_preview_cannot_claim_semantic_review(prepared):
    args = inputs(prepared)
    value = preview.capture(*args, authorized=True)
    forged = gate.seal(preview.REPORT, dict(value["payload"], source_text_reviewed_by_human=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        preview.verify(forged, forged["sha256"], *args, authorized=True)


class GitBlobs:
    def __init__(self, raw, fmt="sha1"):
        self.object_format = fmt
        self.raw = raw
        self.oid = preview._blob_oid(raw, fmt)
        self.calls = []

    def _run(self, *args):
        self.calls.append(args)
        assert args[0] == "cat-file" and args[-1] == self.oid
        if args[1] == "-t":
            return b"blob\n"
        if args[1] == "-s":
            return ("%d\n" % len(self.raw)).encode("ascii")
        assert args[1] == "blob"
        return self.raw

    def entry(self, mode="100644"):
        return {"mode": mode, "type": "commit" if mode == "160000" else "blob", "oid": self.oid}


@pytest.mark.parametrize("fmt", ["sha1", "sha256"])
def test_object_hash_is_git_blob_hash(fmt):
    raw = b"abc"
    expected = hashlib.new(fmt, b"blob 3\0abc").hexdigest()
    assert preview._blob_oid(raw, fmt) == expected
    git = GitBlobs(raw, fmt)
    reader = preview.BlobReader(git)
    row, lines = reader.side(git.entry())
    assert row["oid"] == expected
    assert row["preview_state"] == "text_available"
    assert lines == ["abc"]
    assert reader.side(git.entry("100755"))[1] == lines
    assert len(git.calls) == 3
    assert reader.read_bytes == 3


@pytest.mark.parametrize("mode,state", [
    ("120000", "symlink_not_read"), ("160000", "gitlink_not_read"),
])
def test_special_git_modes_are_never_read(mode, state):
    git = GitBlobs(b"untrusted target")
    reader = preview.BlobReader(git)
    row, lines = reader.side(git.entry(mode))
    assert row["preview_state"] == state
    assert lines is None
    assert git.calls == []
    assert reader.read_bytes == 0


@pytest.mark.parametrize("raw,state", [
    (b"\x00", "unsupported_text_controls"),
    (b"\x1b[31m", "unsupported_text_controls"),
    ("\u202e".encode("utf-8"), "unsupported_text_controls"),
    (b"\xff", "not_utf8"),
])
def test_unsupported_text_is_not_rendered(raw, state):
    git = GitBlobs(raw)
    row, lines = preview.BlobReader(git).side(git.entry())
    assert row["preview_state"] == state
    assert row["content_sha256"] == hashlib.sha256(raw).hexdigest()
    assert lines is None


def test_blob_size_limit_before_content_read(monkeypatch):
    monkeypatch.setattr(preview, "MAX_BLOB_BYTES", 1)
    git = GitBlobs(b"abc")
    reader = preview.BlobReader(git)
    row, lines = reader.side(git.entry())
    assert row["preview_state"] == "blob_size_limit"
    assert lines is None and reader.read_bytes == 0
    assert len(git.calls) == 2


def test_aggregate_blob_budget_before_content_read(monkeypatch):
    monkeypatch.setattr(preview, "MAX_TOTAL_BLOB_BYTES", 1)
    git = GitBlobs(b"abc")
    reader = preview.BlobReader(git)
    row, lines = reader.side(git.entry())
    assert row["preview_state"] == "aggregate_blob_budget"
    assert lines is None and reader.read_bytes == 0
    assert len(git.calls) == 2


@pytest.mark.parametrize("field,limit,raw,state", [
    ("MAX_BLOB_LINES", 1, b"a\nb\n", "line_count_limit"),
    ("MAX_LINE_CHARS", 1, b"abc", "line_length_limit"),
])
def test_text_limits_are_explicit(monkeypatch, field, limit, raw, state):
    monkeypatch.setattr(preview, field, limit)
    git = GitBlobs(raw)
    row, lines = preview.BlobReader(git).side(git.entry())
    assert row["preview_state"] == state
    assert lines is None


def test_exact_blob_identity_mismatch_refused():
    git = GitBlobs(b"abc")
    entry = git.entry()
    git.raw = b"xyz"
    with pytest.raises(ValueError, match="exact blob bytes"):
        preview.BlobReader(git).side(entry)


def test_empty_file_and_absent_path_are_not_equivalent():
    git = GitBlobs(b"")
    reader = preview.BlobReader(git)
    absent, a = reader.side(None)
    empty, b = reader.side(git.entry())
    assert absent["preview_state"] == "path_absent"
    assert empty["preview_state"] == "text_available"
    assert a == b == []
    assert preview._diff(absent, empty, a, b, ("fork", "proposed"))["state"] == "same_text_different_entry"


def test_mode_only_change_retains_exact_entry_difference():
    git = GitBlobs(b"a\n")
    reader = preview.BlobReader(git)
    old, a = reader.side(git.entry())
    new, b = reader.side(git.entry("100755"))
    value = preview._diff(old, new, a, b, ("fork", "proposed"))
    assert value["state"] == "same_text_different_entry"
    assert value["from_entry"] != value["to_entry"]
    assert value["diff_lines"] == []


def test_diff_limit_refuses_partial_preview(monkeypatch):
    monkeypatch.setattr(preview, "MAX_DIFF_LINES", 1)
    a, b = {"entry": "a"}, {"entry": "b"}
    row = preview._diff(a, b, ["a\n"], ["b\n"], ("fork", "proposed"))
    assert row["state"] == "diff_line_limit"
    assert row["diff_lines"] is None


def test_cli_preview_private_exclusive_output(prepared, tmp_path, capsys):
    args = inputs(prepared)
    root, plan, plan_pin, value, value_pin, retained, retained_pin, roster, roster_pin = args
    paths = {key: tmp_path / (key+".json") for key in ("plan", "packet", "audit", "roster", "selected", "out", "verified")}
    for key, doc in (("packet", value), ("audit", retained), ("roster", roster),
                     ("selected", plan["payload"]["selected_task_ids"])):
        gate.write_json(paths[key], doc)
    packet_flags = ["--packet", str(paths["packet"]), "--packet-sha256", value_pin,
                    "--confirm-private-source-preview"]
    assert preview.main(["freeze", *packet_flags, "--selected-task-ids", str(paths["selected"]),
                         "--output", str(paths["plan"])]) == 0
    flags = [*packet_flags, "--repository", str(root), "--plan", str(paths["plan"]), "--plan-sha256", plan_pin,
             "--audit", str(paths["audit"]), "--audit-sha256", retained_pin,
             "--roster", str(paths["roster"]), "--roster-sha256", roster_pin]
    assert preview.main(["capture", *flags, "--output", str(paths["out"])]) == 0
    report = gate.read_json(paths["out"])
    assert preview.main(["verify", *flags, "--report", str(paths["out"]), "--report-sha256",
                         report["sha256"], "--output", str(paths["verified"])]) == 0
    assert gate.read_json(paths["verified"]) == report
    assert preview.main(["capture", *flags, "--output", str(paths["out"])]) == 2
    assert preview.main(["capture", *flags, "--output", str(root / "forbidden.json")]) == 2
    assert "original" not in capsys.readouterr().out
