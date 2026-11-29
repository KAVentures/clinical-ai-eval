"""Master checklist traceability tests with real local Git objects.

The fixture proves selected-source observation and fail-closed review boundaries,
not clinical correctness of any candidate or independent human review.
"""
import copy
import os
from pathlib import Path
import subprocess

import pytest

from tools import issue160_capability_gate as cap
from tools import issue160_integration_gate as gate
from tools import issue160_requirement_traceability as trace


CHECKLIST_PIN = "29212d31fc61e796eb7d85728f2e3ec3c169f0a369d61afb4487da673850d834"
MAP_PIN = "491973e7e2a7000ffdb1565497739336302c83b8bd0584edc995dbf6c58475fc"
SPEC_PIN = "38bdfcbba6ee708d1a5304fdb8cb1f621f4b99a4ae530d220e423351f7d8da7c"


def issue(n=4):
    return {"schema": trace.CHECKLIST, "issue": 160,
            "source_url": "https://github.com/KAVentures/clinical-ai-eval/issues/160",
            "source_updated_at": "2026-11-28T14:11:22Z",
            "requirements": [{"id": "r%03d" % i, "section": "Synthetic scope",
                              "text": "Synthetic requirement %d" % i} for i in range(1, n+1)]}


def specification():
    def row(ident, paths):
        return {"id": ident, "stage": "A", "requirement": "fixture", "capability": ident,
                "owner_role_proposed": "reviewer", "remaining_gate": "independent qualification",
                "gate_categories": ["runtime_acceptance", "clinical_study"],
                "artifacts": [{"path": p, "kind": cap._kind(p)} for p in paths]}
    return {"schema": cap.SPEC, "issue": 160, "scope_note": "Synthetic only",
            "requirements": [row("one", ["caeval/old.py", "caeval/new.py", "tests_unit/test_shared.py"]),
                             row("two", ["caeval/other.py", "tests_unit/test_shared.py"])]}


def mapping(original, spec):
    def row(ident, kind, links, deps):
        return {"id": ident, "kind": kind, "capabilities": links, "prerequisites": deps,
                "owner_role_proposed": "fixture review role", "workflow": "fixture workflow",
                "remaining_gap": "No independent acceptance established"}
    return {"schema": trace.MAPPING, "checklist_sha256": trace.pin_checklist(original),
            "capability_spec_sha256": cap.pin_spec(spec), "scope_note": "Proposed only",
            "rows": [row("r001", "candidate_anchors", ["one", "two"], []),
                     row("r002", "external_dependency", ["two"], ["r001"]),
                     row("r003", "process_gate", ["one"], ["r001", "r002"]),
                     row("r004", "unmapped_gap", [], ["r003"])]}


def documents():
    original, spec = issue(), specification()
    m = mapping(original, spec)
    return original, trace.pin_checklist(original), m, trace.pin_map(m, original, trace.pin_checklist(original),
                                                                    spec, cap.pin_spec(spec)), spec, cap.pin_spec(spec)


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.DEVNULL).decode().strip()


def write(root, path, value):
    p = root / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(value, encoding="utf-8")


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic reviewer")
    git(root, "config", "user.email", "synthetic@example.invalid")
    write(root, "caeval/old.py", "raise RuntimeError('not executed')\n")
    write(root, "caeval/other.py", "original\n")
    write(root, "tests_unit/test_shared.py", "synthetic\n")
    git(root, "add", ".")
    git(root, "commit", "-m", "base")
    base = git(root, "rev-parse", "HEAD")
    write(root, "caeval/old.py", "changed\n")
    write(root, "caeval/new.py", "added\n")
    git(root, "add", ".")
    git(root, "commit", "-m", "candidate")
    candidate = git(root, "rev-parse", "HEAD")
    return root, base, candidate


def test_exact_capture_and_replay(repository):
    args = (*repository, *documents())
    result = trace.capture(*args)
    p = result["payload"]
    assert p["requirement_count"] == 4
    assert p["closed_requirement_count"] == 0
    assert all(p[k] is False for k in trace.FLAGS)
    paths = {row["path"]: row for row in p["unique_selected_artifacts"]}
    assert len(paths) == 4
    assert paths["caeval/old.py"]["location"] == "candidate_changed_source"
    assert paths["caeval/new.py"]["location"] == "candidate_only_source"
    assert paths["caeval/other.py"]["location"] == "same_selected_source"
    rows = p["requirements"]
    assert rows[0]["source_state"] == "selected_anchors_present_with_candidate_changes"
    assert rows[1]["source_state"] == "selected_anchors_present_on_base_and_candidate"
    assert rows[1]["kind"] == "external_dependency"
    assert rows[3]["source_state"] == "no_selected_source_anchors"
    assert all(r["requirement_closed"] is False for r in rows)
    assert all(r["scientific_maturity"] == "not_established_by_source_traceability" for r in rows)
    assert rows[0]["test_anchors_on_candidate"] == ["tests_unit/test_shared.py"]
    assert p["selected_artifact_reference_count"] == 9
    assert trace.verify(result, result["sha256"], *args) == result
    assert git(repository[0], "status", "--porcelain") == ""


def test_deleted_anchor_and_wrong_type_remain_visible(repository):
    root, base, candidate = repository
    (root / "caeval/other.py").unlink()
    git(root, "add", "-A")
    git(root, "commit", "-m", "remove selected anchor")
    removed = git(root, "rev-parse", "HEAD")
    p = trace.capture(root, base, removed, *documents())["payload"]
    assert p["requirements"][1]["source_state"] == "selected_anchors_unavailable"
    assert p["requirements"][1]["source_location_counts"]["base_only_source"] == 1
    if os.name == "posix":
        (root / "caeval/other.py").symlink_to("old.py")
        git(root, "add", "-A")
        git(root, "commit", "-m", "wrong type")
        wrong = git(root, "rev-parse", "HEAD")
        p = trace.capture(root, base, wrong, *documents())["payload"]
        assert p["requirements"][1]["source_location_counts"]["wrong_type"] == 1
        assert p["requirements"][1]["source_state"] == "selected_anchors_unavailable"
    assert candidate != removed


@pytest.mark.parametrize("mode", ["wrong_issue", "wrong_source", "duplicate", "gap", "empty", "bad_text",
                                  "bad_section", "extra_field", "wrong_schema", "boolean", "non_ascii_id"])
def test_checklist_refuses_bad_shape(mode):
    c = issue()
    if mode == "wrong_issue": c["issue"] = 161
    elif mode == "wrong_source": c["source_url"] = "https://example.invalid"
    elif mode == "duplicate": c["requirements"][1]["id"] = "r001"
    elif mode == "gap": c["requirements"][1]["id"] = "r099"
    elif mode == "empty": c["requirements"] = []
    elif mode == "bad_text": c["requirements"][0]["text"] = "embedded\nnewline"
    elif mode == "bad_section": c["requirements"][0]["section"] = ""
    elif mode == "extra_field": c["requirements"][0]["extra"] = "unreviewed"
    elif mode == "wrong_schema": c["schema"] = "other"
    elif mode == "boolean": c["issue"] = True
    else: c["requirements"][0]["id"] = "r٠٠١"
    with pytest.raises(ValueError):
        trace.pin_checklist(c)


@pytest.mark.parametrize("mode", ["missing_row", "duplicate_row", "unknown_row", "bad_checklist_pin", "bad_spec_pin",
                                  "unknown_link", "duplicate_link", "unknown_dep", "duplicate_dep", "self_dep",
                                  "cycle", "empty_candidate", "mapped_gap", "bad_kind", "bad_owner", "blank_workflow",
                                  "blank_gap", "extra_field", "extra_authority"])
def test_map_refuses_invalid_scope(mode):
    original, cp, m, _, spec, sp = documents()
    row = m["rows"][0]
    if mode == "missing_row": m["rows"].pop()
    elif mode == "duplicate_row": m["rows"].append(copy.deepcopy(row))
    elif mode == "unknown_row": row["id"] = "r999"
    elif mode == "bad_checklist_pin": m["checklist_sha256"] = "a" * 64
    elif mode == "bad_spec_pin": m["capability_spec_sha256"] = "a" * 64
    elif mode == "unknown_link": row["capabilities"] = ["unknown"]
    elif mode == "duplicate_link": row["capabilities"] = ["one", "one"]
    elif mode == "unknown_dep": row["prerequisites"] = ["r999"]
    elif mode == "duplicate_dep": m["rows"][1]["prerequisites"] = ["r001", "r001"]
    elif mode == "self_dep": row["prerequisites"] = ["r001"]
    elif mode == "cycle": row["prerequisites"] = ["r004"]
    elif mode == "empty_candidate": row["capabilities"] = []
    elif mode == "mapped_gap": row["kind"] = "unmapped_gap"
    elif mode == "bad_kind": row["kind"] = "complete"
    elif mode == "bad_owner": row["owner_role_proposed"] = " a"
    elif mode == "blank_workflow": row["workflow"] = ""
    elif mode == "blank_gap": row["remaining_gap"] = ""
    elif mode == "extra_field": row["unexpected"] = True
    else: row["clinical_validation"] = True
    with pytest.raises(ValueError):
        trace.pin_map(m, original, cp, spec, sp)


def test_map_normalizes_nonsemantic_order():
    c, cp, m, mp, spec, sp = documents()
    m["rows"].reverse()
    for row in m["rows"]:
        row["capabilities"].reverse()
        row["prerequisites"].reverse()
    assert trace.pin_map(m, c, cp, spec, sp) == mp


@pytest.mark.parametrize("index", [1, 3, 5])
def test_independent_pins_cannot_be_substituted(repository, index):
    args = list(documents())
    args[index] = "a" * 64
    with pytest.raises(ValueError):
        trace.capture(*repository, *args)


def test_nonancestor_rejected(repository):
    root, base, candidate = repository
    with pytest.raises(ValueError):
        trace.capture(root, candidate, base, *documents())


@pytest.mark.parametrize("flag", trace.FLAGS)
def test_resealed_overclaim_cannot_replay(repository, flag):
    args = (*repository, *documents())
    report = trace.capture(*args)
    forged = gate.seal(trace.REPORT, dict(report["payload"], **{flag: True}))
    with pytest.raises(ValueError):
        trace.verify(forged, forged["sha256"], *args)


@pytest.mark.parametrize("before,after,expected", [
    ("missing", "missing", "unavailable_both"), ("missing", "present", "candidate_only_source"),
    ("present", "missing", "base_only_source"), ("wrong_type", "present", "wrong_type"),
    ("present", "wrong_type", "wrong_type"), ("missing", "wrong_type", "wrong_type"),
    ("wrong_type", "missing", "wrong_type"), ("wrong_type", "wrong_type", "wrong_type"),
    ("present", "present", "same_selected_source"),
])
def test_location_state_cross_product(before, after, expected):
    def state(s):
        return {"state": s, "entry": None if s == "missing" else {"oid": "a"*40}}
    assert trace._location(state(before), state(after)) == expected


def test_cli_exclusive_capture_and_verify(repository, tmp_path):
    root, base, candidate = repository
    c, cp, m, mp, spec, sp = documents()
    inputs = []
    for name, value in [("checklist", c), ("mapping", m), ("spec", spec)]:
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        inputs.extend(["--" + name, str(path)])
    pins = ["--checklist-sha256", cp, "--mapping-sha256", mp, "--spec-sha256", sp]
    args = [*inputs, *pins, "--repository", str(root), "--base", base, "--candidate", candidate]
    path, replay = tmp_path / "capture.json", tmp_path / "replay.json"
    assert trace.main(["capture", *args, "--output", str(path)]) == 0
    pin = gate.read_json(path)["sha256"]
    assert trace.main(["verify", *args, "--output", str(replay), "--report", str(path), "--report-sha256", pin]) == 0
    assert path.read_bytes() == replay.read_bytes()
    assert trace.main(["capture", *args, "--output", str(path)]) == 2
    assert trace.main(["capture", *args, "--output", str(root / "unsafe.json")]) == 2
    assert not (root / "unsafe.json").exists()


def test_checked_in_master_map_exact_pins():
    """Full repository CI checks the actual 98-row inventory and its frozen pins."""
    root = Path(__file__).resolve().parents[1] / "docs"
    c = gate.read_json(root / "issue_160_master_checklist.json")
    m = gate.read_json(root / "issue_160_master_requirement_map.json")
    spec = gate.read_json(root / "issue_160_release_capability_spec.json")
    assert len(c["requirements"]) == len(m["rows"]) == 98
    assert trace.pin_checklist(c) == CHECKLIST_PIN
    assert cap.pin_spec(spec) == SPEC_PIN
    assert trace.pin_map(m, c, CHECKLIST_PIN, spec, SPEC_PIN) == MAP_PIN
    assert {row["kind"] for row in m["rows"]} == {"candidate_anchors", "external_dependency", "process_gate"}
    assert {link for row in m["rows"] for link in row["capabilities"]} == {r["id"] for r in spec["requirements"]}
