"""Actual Git object inventory tests; no clinical evidence or candidate execution."""
import copy
import json
import subprocess
from pathlib import Path

import pytest

from tools import issue160_capability_gate as c
from tools import issue160_integration_gate as g


def run(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.DEVNULL).decode().strip()


def write(root, path, text="fixture\n"):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    return target


def commit(root, name):
    run(root, "add", "-A")
    run(root, "commit", "-m", name)
    return run(root, "rev-parse", "HEAD")


@pytest.fixture
def spec():
    def row(ident, paths):
        return {"id": ident, "stage": "A", "requirement": "Section 12 A", "capability": "Synthetic "+ident,
                "owner_role_proposed": "Integration owner", "remaining_gate": "Run full acceptance",
                "gate_categories": ["runtime_acceptance", "integration_review"],
                "artifacts": [{"path": p, "kind": c._kind(p)} for p in paths]}
    return {"schema": c.SPEC, "issue": 160, "scope_note": "Selected source anchors, no completeness claim.",
            "requirements": [row("native", ["caeval/a.py", "tests_unit/test_a.py", "docs/a.md"]),
                             row("related", ["caeval/a.py", "caeval/b.py", "tests_unit/test_b.py"])]}


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    run(root, "init")
    run(root, "config", "user.name", "Synthetic test")
    run(root, "config", "user.email", "synthetic@example.invalid")
    write(root, "caeval/a.py", "raise RuntimeError('candidate must never execute')\n")
    write(root, "caeval/b.py")
    write(root, "tests_unit/test_a.py")
    write(root, "tests_unit/test_b.py")
    first = commit(root, "initial")
    write(root, "docs/a.md")
    write(root, "caeval/a.py", "raise RuntimeError('new candidate must never execute')\n")
    (root / "caeval/b.py").unlink()
    second = commit(root, "new")
    return root, first, second


def test_exact_inventory_counts_and_shared_artifacts(repository, spec):
    root, first, second = repository
    pin = c.pin_spec(spec)
    initial = c.capture(root, first, spec, pin)
    changed = c.capture(root, second, spec, pin)
    for result in (initial, changed):
        p = result["payload"]
        assert p["capability_row_count"] == 2
        assert p["unique_selected_artifact_count"] == 5
        assert p["selected_artifact_reference_count"] == 6
        assert p["unique_selected_artifact_states"] == {"present": 4, "missing": 1, "wrong_type": 0}
        assert p["capability_row_states"] == {"present_selected_sources_only": 1,
                                               "selected_source_missing": 1, "selected_source_wrong_type": 0}
        assert all(p[k] is False for k in c.AUTHORITY)
        assert c.verify(root, result, result["sha256"], spec, pin) == result
    assert initial != changed
    assert initial["payload"]["candidate_commit"] == first
    assert changed["payload"]["candidate_commit"] == second
    assert run(root, "rev-parse", "HEAD") == second
    assert not run(root, "status", "--porcelain")


def test_delta_reports_shared_change_missing_and_addition(repository, spec):
    root, first, second = repository
    pin = c.pin_spec(spec)
    a, b = [c.capture(root, x, spec, pin) for x in (first, second)]
    args = (a, a["sha256"], b, b["sha256"], spec, pin)
    result = c.compare(root, *args)
    p = result["payload"]
    assert p["previous_is_ancestor"]
    assert p["complete_tree_changed"]
    assert p["selected_artifact_change_counts"] == {"unchanged": 2, "added": 1, "removed": 1, "changed": 1, "missing_both": 0}
    by_id = {row["id"]: row for row in p["requirements"]}
    assert by_id["native"]["changed_paths"] == ["caeval/a.py", "docs/a.md"]
    assert by_id["related"]["changed_paths"] == ["caeval/a.py", "caeval/b.py"]
    assert by_id["related"]["unavailable_paths"] == ["caeval/b.py"]
    assert all(row["renewed_selected_source_review_required"] for row in by_id.values())
    assert c.verify_delta(root, result, result["sha256"], *args) == result
    for field in ("clinical_claims_reassessed", "all_code_reviewed", *c.AUTHORITY):
        assert p[field] is False


def test_unselected_change_does_not_claim_entire_tree_unchanged(repository, spec):
    root, _, second = repository
    pin = c.pin_spec(spec)
    write(root, "unselected.txt")
    third = commit(root, "other change")
    a, b = [c.capture(root, x, spec, pin) for x in (second, third)]
    result = c.compare(root, a, a["sha256"], b, b["sha256"], spec, pin)["payload"]
    assert result["complete_tree_changed"]
    assert result["selected_artifact_change_counts"]["unchanged"] == 4
    assert result["selected_artifact_change_counts"]["missing_both"] == 1
    assert not result["all_code_reviewed"]
    assert not result["requirements"][0]["renewed_selected_source_review_required"]
    assert result["requirements"][1]["renewed_selected_source_review_required"]


def test_mode_and_symlink_are_not_equivalent(repository, spec):
    root, _, second = repository
    pin = c.pin_spec(spec)
    p = root / "caeval/a.py"
    p.chmod(0o755)
    third = commit(root, "mode")
    p.unlink()
    p.symlink_to("b.py")
    fourth = commit(root, "symlink")
    a, b, d = [c.capture(root, x, spec, pin) for x in (second, third, fourth)]
    r = c.compare(root, a, a["sha256"], b, b["sha256"], spec, pin)["payload"]
    assert r["selected_artifact_change_counts"]["changed"] == 1
    assert d["payload"]["capability_row_states"]["selected_source_wrong_type"] == 2
    assert d["payload"]["unique_selected_artifact_states"]["wrong_type"] == 1


def test_divergent_history_is_reported_not_assumed(repository, spec):
    root, first, second = repository
    pin = c.pin_spec(spec)
    run(root, "checkout", "--detach", first)
    write(root, "docs/a.md", "different branch")
    third = commit(root, "divergent")
    a, b = [c.capture(root, x, spec, pin) for x in (second, third)]
    result = c.compare(root, a, a["sha256"], b, b["sha256"], spec, pin)
    assert result["payload"]["previous_is_ancestor"] is False
    assert run(root, "rev-parse", "HEAD") == third


def test_worktree_edits_do_not_change_pinned_snapshot(repository, spec):
    root, _, second = repository
    pin = c.pin_spec(spec)
    original = c.capture(root, second, spec, pin)
    write(root, "caeval/a.py", "uncommitted")
    write(root, "caeval/b.py", "untracked")
    assert c.capture(root, second, spec, pin) == original
    assert (root / "caeval/a.py").read_text() == "uncommitted"
    assert (root / "caeval/b.py").read_text() == "untracked"


def test_order_normalizes_but_scope_changes_do_not(spec):
    p = c.pin_spec(spec)
    reordered = copy.deepcopy(spec)
    reordered["requirements"].reverse()
    for r in reordered["requirements"]:
        r["artifacts"].reverse()
        r["gate_categories"].reverse()
    assert c.pin_spec(reordered) == p
    reordered["scope_note"] += " Different scope."
    assert c.pin_spec(reordered) != p


@pytest.mark.parametrize("mutation", ["extra", "wrong_issue", "bool_issue", "wrong_schema", "empty",
    "duplicate_row", "duplicate_path", "wrong_kind", "traversal", "control", "outside", "no_test",
    "no_impl", "bad_stage", "bad_id", "bad_gate", "duplicate_gate", "empty_gate", "blank_gate",
    "too_many_rows", "too_many_paths", "newline_scope", "empty_owner", "truthy_gate"])
def test_spec_rejects_malformed_rosters(spec, mutation):
    p = copy.deepcopy(spec)
    row = p["requirements"][0]
    if mutation == "extra": p["clinical_validation"] = True
    elif mutation == "wrong_issue": p["issue"] = 161
    elif mutation == "bool_issue": p["issue"] = True
    elif mutation == "wrong_schema": p["schema"] = "other"
    elif mutation == "empty": p["requirements"] = []
    elif mutation == "duplicate_row": p["requirements"].append(copy.deepcopy(row))
    elif mutation == "duplicate_path": row["artifacts"].append(copy.deepcopy(row["artifacts"][0]))
    elif mutation == "wrong_kind": row["artifacts"][0]["kind"] = "test"
    elif mutation == "traversal": row["artifacts"][0]["path"] = "caeval/../private.py"
    elif mutation == "control": row["artifacts"][0]["path"] = "caeval/a\n.py"
    elif mutation == "outside": row["artifacts"][0]["path"] = "private.txt"
    elif mutation == "no_test": row["artifacts"] = row["artifacts"][:1]
    elif mutation == "no_impl": row["artifacts"] = row["artifacts"][1:]
    elif mutation == "bad_stage": row["stage"] = "Z"
    elif mutation == "bad_id": row["id"] = "UPPER"
    elif mutation == "bad_gate": row["gate_categories"] = ["approved"]
    elif mutation == "duplicate_gate": row["gate_categories"] *= 2
    elif mutation == "empty_gate": row["gate_categories"] = []
    elif mutation == "blank_gate": row["remaining_gate"] = " "
    elif mutation == "too_many_rows": p["requirements"] *= c.MAX_ROWS
    elif mutation == "too_many_paths": row["artifacts"] *= c.MAX_PER_ROW
    elif mutation == "newline_scope": p["scope_note"] = "bad\nline"
    elif mutation == "empty_owner": row["owner_role_proposed"] = ""
    else: row["gate_categories"] = [True]
    with pytest.raises(g.GateError):
        c.pin_spec(p)


@pytest.mark.parametrize("mutation", ["extra", "missing_row", "wrong_blob", "false_presence",
    "promote", "wrong_count", "wrong_tree", "wrong_spec", "wrong_candidate", "wrong_mode"])
def test_resealed_fabricated_snapshot_is_rejected(repository, spec, mutation):
    root, first, second = repository
    pin = c.pin_spec(spec)
    snapshot = c.capture(root, second, spec, pin)
    p = copy.deepcopy(snapshot["payload"])
    row = p["requirements"][0]
    item = row["artifacts"][0]
    if mutation == "extra": p["new"] = True
    elif mutation == "missing_row": p["requirements"].pop()
    elif mutation == "wrong_blob": item["entry"]["oid"] = "0" * 40
    elif mutation == "false_presence": item["state"] = "missing"
    elif mutation == "promote": p["clinical_validation"] = True
    elif mutation == "wrong_count": p["complete_tree_path_count"] += 1
    elif mutation == "wrong_tree": p["complete_tree_sha256"] = "0" * 64
    elif mutation == "wrong_spec": p["spec_sha256"] = "0" * 64
    elif mutation == "wrong_candidate": p["candidate_commit"] = first
    else: item["entry"]["mode"] = "100755"
    forged = g.seal(c.SNAPSHOT, p)
    with pytest.raises(g.GateError):
        c.verify(root, forged, forged["sha256"], spec, pin)


def test_pin_mismatch_symbolic_ref_and_wrong_spec_rejected(repository, spec):
    root, _, second = repository
    pin = c.pin_spec(spec)
    result = c.capture(root, second, spec, pin)
    for ref, expected in (("HEAD", pin), (second, "0"*64), ("0"*40, pin)):
        with pytest.raises(g.GateError):
            c.capture(root, ref, spec, expected)
    with pytest.raises(g.GateError):
        c.verify(root, result, "0"*64, spec, pin)
    wrong = copy.deepcopy(spec)
    wrong["scope_note"] += " Other scope."
    with pytest.raises(g.GateError):
        c.verify(root, result, result["sha256"], wrong, c.pin_spec(wrong))


def test_resealed_delta_mutation_is_rejected(repository, spec):
    root, first, second = repository
    pin = c.pin_spec(spec)
    a, b = [c.capture(root, x, spec, pin) for x in (first, second)]
    args = (a, a["sha256"], b, b["sha256"], spec, pin)
    result = c.compare(root, *args)
    for key, value in (("all_code_reviewed", True), ("previous_is_ancestor", False),
                       ("requirements", []), ("selected_artifacts", [])):
        changed = copy.deepcopy(result["payload"])
        changed[key] = value
        forged = g.seal(c.DELTA, changed)
        with pytest.raises(g.GateError):
            c.verify_delta(root, forged, forged["sha256"], *args)


def test_cli_exclusive_capture_verify_compare_and_safe_errors(repository, spec, tmp_path, capsys):
    root, first, second = repository
    s = tmp_path / "spec.json"
    s.write_text(json.dumps(spec))
    base = ["--repository", str(root)]
    assert c.main([*base, "pin-spec", "--spec", str(s)]) == 0
    pin = capsys.readouterr().out.strip()
    assert pin == c.pin_spec(spec)
    common = ["--spec", str(s), "--spec-sha256", pin]
    files = [tmp_path / "first.json", tmp_path / "second.json"]
    for ref, path in zip((first, second), files):
        args = [*base, "capture", *common, "--candidate", ref, "--output", str(path)]
        assert c.main(args) == 0
        original = path.read_bytes()
        assert c.main(args) == 2
        assert path.read_bytes() == original
    a, b = [g.read_json(p) for p in files]
    verified = tmp_path / "verified.json"
    assert c.main([*base, "verify", *common, "--snapshot", str(files[0]), "--snapshot-sha256",
                   a["sha256"], "--output", str(verified)]) == 0
    assert g.read_json(verified) == a
    delta = tmp_path / "delta.json"
    pins = ["--previous", str(files[0]), "--previous-sha256", a["sha256"],
            "--current", str(files[1]), "--current-sha256", b["sha256"]]
    assert c.main([*base, "compare", *common, *pins, "--output", str(delta)]) == 0
    checked = tmp_path / "delta-check.json"
    assert c.main([*base, "verify-delta", *common, *pins, "--delta", str(delta), "--delta-sha256",
                   g.read_json(delta)["sha256"], "--output", str(checked)]) == 0
    assert g.read_json(delta) == g.read_json(checked)
    assert c.main([*base, "capture", *common, "--candidate", "SECRET-UNSUPPORTED-REF",
                   "--output", str(tmp_path / "bad.json")]) == 2
    assert "SECRET-UNSUPPORTED-REF" not in capsys.readouterr().err
    assert not (tmp_path / "bad.json").exists()
