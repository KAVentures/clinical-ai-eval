"""One-command private review export uses the native validators and exact output bytes."""
import copy
import csv
import hashlib
import io
import os
from pathlib import Path
import stat

import pytest

from tools import issue160_ci_pytest_matrix as tested
from tools import issue160_integration_gate as gate
from tools import issue160_native_capability_matrix as matrix
from tools import issue160_native_capability_worklist as worklist
from tools import issue160_private_capability_review_html as html
from tools import issue160_private_review_directory as review
from tools import issue160_private_combined_replay as bundle
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_ci_pytest_matrix import fixture
from tests_unit.test_issue160_native_capability_matrix import inputs, ready


def capture(args):
    return review.build(*args, authorized=True)


def parse_csv(raw):
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"), newline="")))


def read_json(raw):
    return bundle._json(raw)


def write_files(root, files):
    root.mkdir()
    for name, raw in files.items():
        (root / name).write_bytes(raw)


def manifest_with_files(value, files):
    """Reseal all changed member byte commitments to test native replay."""
    p = copy.deepcopy(value["payload"])
    for row in p["members"]:
        raw = files[row["name"]]
        row.update(size_bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    changed = gate.seal(review.SCHEMA, p)
    return changed, dict(files, **{review.MANIFEST: review._json(changed)})


def test_build_matches_all_existing_canonical_review_outputs(ready):
    manifest, files = capture(ready)
    p = manifest["payload"]
    value = matrix.capture(*ready, authorized=True)
    tasks = worklist._project(value, value["sha256"])
    assert read_json(files[review.MATRIX]) == value
    assert read_json(files[review.WORKLIST]) == tasks
    assert files[review.HTML] == html.capture(*ready, authorized=True)
    assert read_json(files[review.MANIFEST]) == manifest
    assert p["identity"] == value["payload"]["identity"]
    assert p["matrix_sha256"] == value["sha256"]
    assert p["worklist_sha256"] == tasks["sha256"]
    assert p["package_sha256"] == ready[3]
    assert p["package_manifest_sha256"] == ready[2]
    assert p["combined_observation_sha256"] == value["payload"]["combined_observation_sha256"]
    assert p["requirement_count"] == value["payload"]["requirement_count"]
    assert p["open_advisory_task_count"] == tasks["payload"]["task_count"]
    assert p["unique_selected_artifact_count"] == value["payload"]["unique_selected_artifact_count"]
    assert p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in review.FLAGS)
    assert p["private_custody_required"]
    assert p["encrypted_by_tool"] is False
    assert p["supplemental_pytest_requested"] is False
    assert p["supplemental_pytest_sha256"] is None
    assert p["supplemental_observation_blockers"] is None
    assert p["supplemental_archive_roster"] == []
    assert sorted(files) == sorted((*review.REQUIRED, review.MANIFEST))
    assert [row["name"] for row in p["members"]] == sorted(review.REQUIRED)
    for row in p["members"]:
        assert row["size_bytes"] == len(files[row["name"]])
        assert row["sha256"] == hashlib.sha256(files[row["name"]]).hexdigest()
    assert git(ready[0], "status", "--porcelain") == ""


def test_exact_requirement_csv_denominator(ready):
    _, files = capture(ready)
    p = read_json(files[review.MATRIX])["payload"]
    w = read_json(files[review.WORKLIST])["payload"]
    rows = parse_csv(files[review.REQUIREMENTS_CSV])
    by_id = {row["id"]: row for row in p["requirements"]}
    tasks = {row["requirement_id"]: row for row in w["requirement_task_index"]}
    assert len(rows) == len(by_id) == p["requirement_count"]
    assert [row["requirement_id"] for row in rows] == [row["id"] for row in p["requirements"]]
    for row in rows:
        native = by_id[row["requirement_id"]]
        assert row["requirement"] == review._csv_cell(native["text"])
        assert row["source_state"] == native["source_state"]
        assert row["mapping_kind"] == native["mapping_kind"]
        assert row["remaining_gap"] == review._csv_cell(native["remaining_gap"])
        assert row["proposed_workflow"] == review._csv_cell(native["workflow_proposed"])
        assert int(row["declared_review_wave"]) == native["review_wave"]
        assert row["declared_prerequisites"] == review._join(native["prerequisites"])
        assert row["linked_capabilities"] == review._join(native["linked_capability_ids"])
        assert int(row["selected_path_count"]) == len(native["selected_paths"])
        assert row["selected_paths"] == review._join(native["selected_paths"])
        assert row["present_test_anchors"] == review._join(native["present_test_anchors"])
        assert row["unavailable_anchors"] == review._join(native["unavailable_anchors"])
        assert row["linked_gate_categories"] == review._join(native["linked_gate_categories"])
        assert int(row["open_advisory_task_count"]) == len(tasks[native["id"]]["task_ids"])
        assert row["software_maturity"] == native["software_maturity"]
        assert row["scientific_maturity"] == native["scientific_maturity"]
        assert row["requirement_closed"] == "no"


def test_task_csv_contains_all_global_and_requirement_obligations(ready):
    _, files = capture(ready)
    p = read_json(files[review.WORKLIST])["payload"]
    rows = parse_csv(files[review.TASKS_CSV])
    by_id = {row["task_id"]: row for row in p["tasks"]}
    assert len(rows) == len(by_id) == p["task_count"]
    assert set(row["task_id"] for row in rows) == set(by_id)
    for row in rows:
        native = by_id[row["task_id"]]
        subject = native["subject"]
        assert row["kind"] == native["kind"]
        assert row["proposed_role"] == review._csv_cell(native["proposed_role"])
        assert row["action"] == review._csv_cell(native["action"])
        assert row["requirement_id"] == review._csv_cell(subject.get("requirement_id"))
        assert row["dependency_pr"] == review._csv_cell(subject.get("dependency_pr"))
        assert row["checkout_blocker"] == review._csv_cell(subject.get("label"))
        assert row["independent_review_scope"] == review._csv_cell(subject.get("scope"))
        assert row["gate_category"] == review._csv_cell(subject.get("gate_category"))
        assert row["independent_review_required"] == "yes"
        assert row["task_closed"] == "no"
    global_ids = set(p["global_review_task_ids"])
    assert global_ids == {row["task_id"] for row in rows
                          if row["kind"] not in ("requirement_source", "requirement_qualification")}


def test_selected_artifact_csv_retains_exact_git_objects_and_links(ready):
    _, files = capture(ready)
    p = read_json(files[review.MATRIX])["payload"]
    rows = parse_csv(files[review.ARTIFACTS_CSV])
    by_path = {row["path"]: row for row in p["selected_artifacts"]}
    assert len(rows) == len(by_path) == p["unique_selected_artifact_count"]
    assert [row["selected_path"] for row in rows] == sorted(by_path)
    for row in rows:
        native = by_path[row["selected_path"]]
        base = native["base_entry"] or {}
        candidate = native["candidate_entry"] or {}
        assert row["reviewed_base_git_oid"] == review._csv_cell(base.get("oid"))
        assert row["candidate_git_oid"] == review._csv_cell(candidate.get("oid"))
        assert row["reviewed_base_mode"] == review._csv_cell(base.get("mode"))
        assert row["candidate_mode"] == review._csv_cell(candidate.get("mode"))
        assert row["candidate_state"] == native["candidate_state"]
        assert row["source_disposition"] == native["disposition"]
        assert row["linked_capabilities"] == review._join(native["linked_capability_ids"])
        assert row["linked_master_requirements"] == review._join(native["linked_master_requirement_ids"])


@pytest.mark.parametrize("value,expected", [
    (None, "Not observed"), (0, "0"), (False, "no"), (True, "yes"),
    ("ordinary source", "ordinary source"), ("001", "001"),
    ("=1+1", "'=1+1"), ("+1+2", "'+1+2"), ("-1+2", "'-1+2"),
    ("@SUM(1,2)", "'@SUM(1,2)"), ("  =1+1", "'  =1+1"),
    ("\t=1+1", "'\t=1+1"), ("\rhello", "'\rhello"),
    ("\nhello", "'\nhello"), ("a\tb", "'a\tb"),
    ("a,b", "a,b"), ('a"b', 'a"b'),
])
def test_csv_navigation_cell_formula_guard(value, expected):
    assert review._csv_cell(value) == expected
    raw = review._csv(("cell",), [(value,)])
    assert parse_csv(raw) == [{"cell": expected}]


@pytest.mark.parametrize("value", [[], {}, 1.5, b"secret"])
def test_csv_rejects_non_scalar_values(value):
    with pytest.raises(ValueError):
        review._csv_cell(value)


def test_csv_refuses_incorrect_row_width_and_excess_bytes(monkeypatch):
    with pytest.raises(ValueError, match="row width"):
        review._csv(("one", "two"), [("one",)])
    monkeypatch.setattr(review, "MAX_CSV_BYTES", 1)
    with pytest.raises(ValueError, match="exceeds limit"):
        review._csv(("one",), [("one",)])


def test_csv_escaping_preserves_delimiters_and_line_boundaries():
    raw = review._csv(("first", "second"), [('one, "two"', "line1\nline2"), ("next", "safe")])
    assert parse_csv(raw) == [
        {"first": 'one, "two"', "second": "'line1\nline2"},
        {"first": "next", "second": "safe"},
    ]


def test_optional_test_evidence_matches_existing_native_report(prepared):
    value, pin, args, archives = fixture(prepared, versions=("3.9", "3.11"),
                                          failure="3.9", supplied=("3.9",))
    expected = tested.capture(value, pin, args, archives, authorized=True)
    manifest, files = capture((*args, archives))
    p = manifest["payload"]
    assert p["supplemental_pytest_requested"]
    assert p["supplemental_pytest_sha256"] == expected["sha256"]
    assert read_json(files[review.TESTS]) == expected
    assert p["supplemental_archive_roster"] == [{
        "python_version": "3.9", "size_bytes": len(archives["3.9"]),
        "sha256": hashlib.sha256(archives["3.9"]).hexdigest(),
    }]
    assert p["supplemental_observation_blockers"] == expected["payload"]["supplemental_observation_blockers"]
    assert files[review.HTML] == html.capture(*args, archives, authorized=True)
    for raw in files.values():
        for private in (b"private-test-name", b"private captured output", b"private synthetic traceback"):
            assert private not in raw
    assert sorted(files) == sorted((*review.REQUIRED, *review.SUPPLEMENTAL, review.MANIFEST))


def test_explicit_empty_test_archive_roster_is_not_omission(prepared):
    _, _, args, _ = fixture(prepared, versions=())
    a, af = capture(args)
    b, bf = capture((*args, {}))
    assert a["sha256"] != b["sha256"]
    assert review.TESTS not in af and review.TESTS in bf
    assert a["payload"]["supplemental_pytest_requested"] is False
    assert b["payload"]["supplemental_pytest_requested"] is True
    assert b["payload"]["supplemental_archive_roster"] == []
    assert len(b["payload"]["supplemental_observation_blockers"]) == 3


def test_missing_combined_archives_stay_global_observations(prepared):
    changed = list(prepared)
    changed[13:] = [None, None, None]
    manifest, files = capture(inputs(changed))
    p = manifest["payload"]
    assert p["global_integration_blockers"]
    rows = parse_csv(files[review.TASKS_CSV])
    assert {row["checkout_blocker"] for row in rows if row["kind"] == "checkout_blocker"} == set(
        p["global_integration_blockers"])
    assert all(row["task_closed"] == "no" for row in rows)


def test_deterministic_outputs_and_private_publication(ready, tmp_path):
    expected, files = capture(ready)
    a, b = tmp_path / "review-a", tmp_path / "review-b"
    value = review.prepare(a, *ready, authorized=True)
    assert value == expected
    assert review.prepare(b, *ready, authorized=True) == expected
    for name, raw in files.items():
        assert (a / name).read_bytes() == (b / name).read_bytes() == raw
        if os.name == "posix":
            assert stat.S_IMODE((a / name).stat().st_mode) & 0o077 == 0
    if os.name == "posix":
        assert stat.S_IMODE(a.stat().st_mode) & 0o077 == 0
    assert review.verify(a, value["sha256"], *ready, authorized=True) == value


@pytest.mark.parametrize("mode", ["existing_file", "existing_dir", "symlink", "in_repo",
                                  "ancestor_of_input", "protected_dir", "missing_parent"])
def test_output_boundary_refused_before_replay(ready, tmp_path, monkeypatch, mode):
    root = ready[0]
    target = tmp_path / "review"
    protected = ()
    if mode == "existing_file":
        target.write_text("unchanged")
    elif mode == "existing_dir":
        target.mkdir()
    elif mode == "symlink":
        target.symlink_to(tmp_path / "unavailable")
    elif mode == "in_repo":
        target = root / "forbidden"
    elif mode == "ancestor_of_input":
        target = root.parent
    elif mode == "protected_dir":
        protected = (root.parent,)
    else:
        target = tmp_path / "missing" / "new"
    monkeypatch.setattr(review, "build", lambda *a, **k: pytest.fail("unsafe output replayed"))
    with pytest.raises(ValueError):
        review.prepare(target, *ready, protected=protected, authorized=True)
    if mode == "existing_file":
        assert target.read_text() == "unchanged"


def test_output_manifest_is_last_and_interruption_never_appears_complete(ready, tmp_path, monkeypatch):
    root = tmp_path / "review"
    original = bundle._write_private
    observed = []

    def interrupted(path, raw):
        observed.append(Path(path).name)
        if len(observed) == 3:
            raise OSError("synthetic interrupted publication")
        return original(path, raw)

    monkeypatch.setattr(bundle, "_write_private", interrupted)
    with pytest.raises(OSError):
        review.prepare(root, *ready, authorized=True)
    assert root.is_dir()
    assert not (root / review.MANIFEST).exists()
    assert review.MANIFEST not in observed
    with pytest.raises(ValueError):
        review.verify(root, "f"*64, *ready, authorized=True)


def test_manifest_written_after_all_members(ready, tmp_path, monkeypatch):
    original = bundle._write_private
    order = []

    def spy(path, raw):
        order.append(Path(path).name)
        return original(path, raw)

    monkeypatch.setattr(bundle, "_write_private", spy)
    review.prepare(tmp_path / "review", *ready, authorized=True)
    assert order[-1] == review.MANIFEST
    assert sorted(order[:-1]) == sorted(review.REQUIRED)


@pytest.mark.parametrize("mode", ["missing", "extra", "modified", "symlink", "directory",
                                  "wrong_pin", "noncanonical_manifest"])
def test_exact_directory_bytes_checked_before_native_replay(ready, tmp_path, monkeypatch, mode):
    root = tmp_path / "review"
    value = review.prepare(root, *ready, authorized=True)
    pin = value["sha256"]
    target = root / review.REQUIREMENTS_CSV
    if mode == "missing":
        target.unlink()
    elif mode == "extra":
        (root / "unexpected.json").write_text("{}")
    elif mode == "modified":
        target.write_bytes(target.read_bytes() + b"\n")
    elif mode == "symlink":
        raw = target.read_bytes()
        target.unlink()
        (tmp_path / "outside.csv").write_bytes(raw)
        target.symlink_to(tmp_path / "outside.csv")
    elif mode == "directory":
        target.unlink()
        target.mkdir()
    elif mode == "wrong_pin":
        pin = "f"*64
    else:
        path = root / review.MANIFEST
        path.write_bytes(path.read_bytes() + b" ")
    monkeypatch.setattr(review, "build", lambda *a, **k: pytest.fail("invalid directory replayed"))
    with pytest.raises(ValueError):
        review.verify(root, pin, *ready, authorized=True)


@pytest.mark.parametrize("mode", ["authority", "extra_field", "bad_count", "bad_member",
                                  "duplicate_member", "reverse_member_order", "bad_size",
                                  "bad_sha", "fake_supplemental", "bad_limitation"])
def test_manifest_preflight_refuses_invalid_shape(ready, mode):
    value, _ = capture(ready)

    def edit(p):
        if mode == "authority":
            p["clinical_validation"] = True
        elif mode == "extra_field":
            p["raw_notes"] = "private"
        elif mode == "bad_count":
            p["requirement_count"] = True
        elif mode == "bad_member":
            p["members"][0]["name"] = "../outside"
        elif mode == "duplicate_member":
            p["members"][1] = p["members"][0]
        elif mode == "reverse_member_order":
            p["members"].reverse()
        elif mode == "bad_size":
            p["members"][0]["size_bytes"] = 0
        elif mode == "bad_sha":
            p["members"][0]["sha256"] = "HEAD"
        elif mode == "fake_supplemental":
            p["supplemental_pytest_sha256"] = "f"*64
        else:
            p["limitations"] = []

    changed = reseal(value, edit)
    with pytest.raises(ValueError):
        review._manifest(changed, changed["sha256"])


def test_resealed_modified_csv_and_manifest_do_not_replace_native_replay(ready, tmp_path):
    value, files = capture(ready)
    files[review.REQUIREMENTS_CSV] += b'"invented requirement"\n'
    changed, files = manifest_with_files(value, files)
    root = tmp_path / "forged"
    write_files(root, files)
    with pytest.raises(ValueError, match="does not reproduce"):
        review.verify(root, changed["sha256"], *ready, authorized=True)


def test_resealed_modified_html_cannot_claim_approval(ready, tmp_path):
    value, files = capture(ready)
    files[review.HTML] = files[review.HTML].replace(b"All requirements remain open.", b"Clinical approval granted.")
    changed, files = manifest_with_files(value, files)
    root = tmp_path / "forged"
    write_files(root, files)
    with pytest.raises(ValueError, match="does not reproduce"):
        review.verify(root, changed["sha256"], *ready, authorized=True)


def test_resealed_manifest_cannot_hide_reported_blockers(prepared, tmp_path):
    changed = list(prepared)
    changed[13:] = [None, None, None]
    args = inputs(changed)
    value, files = capture(args)
    forged = reseal(value, lambda p: p.update(global_integration_blockers=[]))
    files[review.MANIFEST] = review._json(forged)
    root = tmp_path / "forged"
    write_files(root, files)
    with pytest.raises(ValueError, match="does not reproduce"):
        review.verify(root, forged["sha256"], *args, authorized=True)


def test_verification_requires_exact_archive_selection_before_replay(prepared, tmp_path, monkeypatch):
    _, _, args, archives = fixture(prepared, versions=("3.12",))
    root = tmp_path / "review"
    value = review.prepare(root, *args, archives, authorized=True)
    monkeypatch.setattr(review, "build", lambda *a, **k: pytest.fail("incorrect archives replayed"))
    for changed in (None, {}, {"3.12": archives["3.12"] + b"alteration"}):
        with pytest.raises(ValueError):
            review.verify(root, value["sha256"], *args, changed, authorized=True)


def test_authorization_required_before_generation_or_directory_read(ready, tmp_path, monkeypatch):
    monkeypatch.setattr(matrix, "capture", lambda *a, **k: pytest.fail("unapproved replay"))
    monkeypatch.setattr(review, "_read", lambda *a, **k: pytest.fail("unapproved directory read"))
    with pytest.raises(ValueError, match="authorization"):
        review.build(*ready)
    with pytest.raises(ValueError, match="authorization"):
        review.prepare(tmp_path / "review", *ready)
    with pytest.raises(ValueError, match="authorization"):
        review.verify(tmp_path / "review", "f"*64, *ready)


def test_directory_size_limit(ready, monkeypatch):
    monkeypatch.setattr(review, "MAX_DIRECTORY_BYTES", 1)
    with pytest.raises(ValueError, match="budget exceeded"):
        capture(ready)


def test_cli_prepare_and_verify(ready, tmp_path, capsys):
    root, raw, mp, pp = ready
    package = tmp_path / "package.zip"
    package.write_bytes(raw)
    directory = tmp_path / "review"
    flags = ["--repository", str(root), "--package", str(package),
             "--manifest-sha256", mp, "--package-sha256", pp,
             "--directory", str(directory), "--confirm-private-custody"]
    assert review.main(["prepare", *flags]) == 0
    pin = capsys.readouterr().out.strip()
    assert pin == gate.read_json(directory / review.MANIFEST)["sha256"]
    assert review.main(["verify", *flags, "--review-manifest-sha256", pin]) == 0
    assert capsys.readouterr().out.strip() == pin
    assert review.main(["prepare", *flags]) == 2
    assert review.main(["verify", *flags, "--review-manifest-sha256", "f"*64]) == 2
    assert "private-test-name" not in capsys.readouterr().err



@pytest.mark.parametrize("value", ["\ufeff=1+1", "\u200b+1", "\u2060@SUM(1,2)", "＝1+1", "\u2003-1+2"])
def test_csv_guards_unicode_formatting_and_compatibility_prefixes(value):
    assert review._csv_cell(value) == "'" + value
    assert parse_csv(review._csv(("cell",), [(value,)])) == [{"cell": "'" + value}]


def test_capability_table_keeps_complete_selected_capability_denominator(ready):
    _, files = capture(ready)
    p = read_json(files[review.MATRIX])["payload"]
    rows = parse_csv(files[review.CAPABILITIES_CSV])
    caps = {row["id"]: row for row in p["capabilities"]}
    assert len(rows) == p["capability_count"] == len(caps)
    assert [row["capability_id"] for row in rows] == [row["id"] for row in p["capabilities"]]
    for row in rows:
        native = caps[row["capability_id"]]
        assert row["stage"] == native["stage"]
        assert row["requirement"] == review._csv_cell(native["requirement"])
        assert row["capability"] == review._csv_cell(native["capability"])
        assert row["proposed_owner"] == review._csv_cell(native["owner_role_proposed"])
        assert row["remaining_gate"] == review._csv_cell(native["remaining_gate"])
        assert row["candidate_source_state"] == native["candidate_source_state"]
        assert row["reviewed_base_source_state"] == native["base_source_state"]
        assert int(row["selected_path_count"]) == native["selected_path_count"]
        assert sum(int(row[key]) for key in ("present_candidate_anchors", "missing_candidate_anchors",
                                             "wrong_type_candidate_anchors")) == native["selected_path_count"]
        assert row["linked_master_requirements"] == review._join(native["linked_master_requirement_ids"])
        assert row["gate_categories"] == review._join(native["gate_categories"])
        assert row["exact_path_dependency_prs"] == review._join(native["exact_path_dependency_prs"])
        assert row["runtime_acceptance"] == native["runtime_acceptance"]
        assert row["software_maturity"] == native["software_maturity"]
        assert row["scientific_maturity"] == native["scientific_maturity"]
        assert row["independent_review_required"] == "yes"


def test_normalized_link_table_preserves_distinct_reference_and_unique_path_denominators(ready):
    _, files = capture(ready)
    p = read_json(files[review.MATRIX])["payload"]
    rows = parse_csv(files[review.LINKS_CSV])
    by_id = {row["id"]: row for row in p["requirements"]}
    by_path = {row["path"]: row for row in p["selected_artifacts"]}
    caps = {row["id"]: row for row in p["capabilities"]}
    expected = {(row["id"], path) for row in p["requirements"] for path in row["selected_paths"]}
    actual = {(row["requirement_id"], row["selected_path"]) for row in rows}
    assert len(rows) == len(actual) == p["master_artifact_reference_count"]
    assert actual == expected
    assert len({path for _, path in actual}) <= p["unique_selected_artifact_count"]
    for row in rows:
        ident, path = row["requirement_id"], row["selected_path"]
        native, req = by_path[path], by_id[ident]
        assert row["kind"] == native["kind"]
        assert row["candidate_source_state"] == native["candidate_state"]
        assert row["source_disposition"] == native["disposition"]
        assert row["linked_capabilities_for_path"] == review._join(
            key for key in req["linked_capability_ids"] if path in caps[key]["selected_paths"])
        assert row["exact_dependency_proposal_prs"] == review._join(
            ref["dependency_pr"] for ref in native["exact_dependency_proposals"])
    assert all(ident not in {row["requirement_id"] for row in rows}
               for ident in p["unanchored_requirement_ids"])


def test_normalized_link_table_rejects_mismatched_reference_count(ready):
    _, files = capture(ready)
    value = read_json(files[review.MATRIX])
    value["payload"]["master_artifact_reference_count"] += 1
    with pytest.raises(ValueError, match="denominator differs"):
        review._requirement_path_links(value)


def test_normalized_link_table_requires_explicit_capability_association(ready):
    _, files = capture(ready)
    value = read_json(files[review.MATRIX])
    row = next(row for row in value["payload"]["requirements"] if row["selected_paths"])
    row["linked_capability_ids"] = []
    with pytest.raises(ValueError, match="reference differs"):
        review._requirement_path_links(value)


def test_supplemental_environment_table_keeps_exact_attempt_receipts_and_denominators(prepared):
    _, _, args, archives = fixture(prepared, versions=("3.9", "3.11"), failure="3.9", supplied=("3.9",))
    _, files = capture((*args, archives))
    p = read_json(files[review.TESTS])["payload"]
    rows = parse_csv(files[review.TEST_ENVS_CSV])
    assert len(rows) == len(tested.VERSIONS)
    assert [row["python_version"] for row in rows] == list(tested.VERSIONS)
    for row, native in zip(rows, p["environments"]):
        receipt, artifact = native["receipt"], native["artifact"] or {}
        summary = {} if receipt is None else receipt["summary"]
        counts = summary.get("reported_outcome_counts", {})
        assert row["receipt_state"] == native["state"]
        assert row["job_status"] == native["job"]["status"]
        assert row["job_conclusion"] == review._csv_cell(native["job"]["conclusion"])
        assert row["required_success_observed"] == review._csv_cell(native["job"]["required_success_observed"])
        assert row["artifact_id"] == review._csv_cell(artifact.get("artifact_id"))
        assert row["archive_sha256"] == review._csv_cell(artifact.get("archive_sha256"))
        assert row["receipt_sha256"] == review._csv_cell(None if receipt is None else receipt["receipt_sha256"])
        assert row["reported_cases"] == review._csv_cell(summary.get("reported_case_count"))
        for key, label in (("passed", "passed"), ("failed", "failed"), ("error", "errored"), ("skipped", "skipped")):
            assert row[label] == review._csv_cell(counts.get(key))
        assert row["test_execution_independently_reproduced"] == "no"
    assert rows[0]["failed"] == "1"
    assert rows[1]["reported_cases"] == rows[2]["reported_cases"] == "Not observed"
    assert rows[1]["archive_sha256"] != "Not observed"
    assert rows[2]["archive_sha256"] == "Not observed"


def test_selected_test_path_environment_table_distinguishes_zero_from_unavailable(prepared):
    _, _, args, archives = fixture(prepared, versions=("3.12",))
    _, files = capture((*args, archives))
    p = read_json(files[review.TESTS])["payload"]
    rows = parse_csv(files[review.TEST_PATHS_CSV])
    expected = {(item["path"], env["python_version"]): (item, env)
                for item in p["selected_test_paths"] for env in item["environment_observations"]}
    assert len(rows) == len(expected) == p["selected_test_path_count"] * len(tested.VERSIONS)
    assert {(row["selected_test_path"], row["python_version"]) for row in rows} == set(expected)
    for row in rows:
        item, env = expected[(row["selected_test_path"], row["python_version"])]
        counts = env["reported_outcome_counts"] or {}
        assert row["candidate_source_state"] == item["candidate_source_state"]
        assert row["tracked_path_observed"] == review._csv_cell(env["tracked_path_observed"])
        assert row["reported_cases"] == review._csv_cell(env["reported_case_count"])
        assert row["passed"] == review._csv_cell(counts.get("passed"))
        assert row["failed"] == review._csv_cell(counts.get("failed"))
        assert row["errored"] == review._csv_cell(counts.get("error"))
        assert row["skipped"] == review._csv_cell(counts.get("skipped"))
        assert row["linked_master_requirements"] == review._join(item["linked_master_requirement_ids"])
        assert row["test_execution_verified"] == "no"
        if row["python_version"] != "3.12":
            assert row["reported_cases"] == "Not observed"
    assert any(row["reported_cases"] == "Not observed" for row in rows)


def test_optional_csv_tables_are_not_in_an_omitted_supplemental_layer(prepared):
    _, _, args, _ = fixture(prepared, versions=())
    a, af = capture(args)
    b, bf = capture((*args, {}))
    for name in review.SUPPLEMENTAL:
        assert name not in af and name in bf
    assert not a["payload"]["supplemental_pytest_requested"]
    assert b["payload"]["supplemental_pytest_requested"]
    envs = parse_csv(bf[review.TEST_ENVS_CSV])
    assert all(row["reported_cases"] == "Not observed" for row in envs)
    paths = parse_csv(bf[review.TEST_PATHS_CSV])
    assert all(row["reported_cases"] == "Not observed" for row in paths)


def test_per_path_csv_rejects_reordered_environment_roster(prepared):
    value, pin, args, archives = fixture(prepared, versions=())
    result = tested.capture(value, pin, args, archives, authorized=True)
    result["payload"]["selected_test_paths"][0]["environment_observations"].reverse()
    with pytest.raises(ValueError, match="environment roster differs"):
        review._test_paths(result)


def test_environment_csv_rejects_duplicate_environment(prepared):
    value, pin, args, archives = fixture(prepared, versions=())
    result = tested.capture(value, pin, args, archives, authorized=True)
    result["payload"]["environments"][1]["python_version"] = "3.9"
    with pytest.raises(ValueError, match="environment roster differs"):
        review._test_environments(result)



def test_custody_inspection_without_native_repository_or_archive_replay(ready, tmp_path, monkeypatch):
    directory = tmp_path / "transported"
    manifest = review.prepare(directory, *ready, authorized=True)
    mp = manifest["payload"]
    monkeypatch.setattr(review, "build", lambda *a, **k: pytest.fail("native build during transport check"))
    monkeypatch.setattr(matrix, "capture", lambda *a, **k: pytest.fail("native capture during transport check"))
    value = review.inspect_custody(directory, manifest["sha256"], authorized=True)
    p = gate.open_envelope(value, review.CUSTODY_SCHEMA, value["sha256"])
    assert p["review_manifest_sha256"] == manifest["sha256"]
    assert p["identity"] == mp["identity"]
    for field in ("combined_observation_sha256", "package_sha256", "package_manifest_sha256",
                  "matrix_sha256", "worklist_sha256", "supplemental_pytest_sha256"):
        assert p[field] == mp[field]
    assert p["member_count_including_manifest"] == len(list(directory.iterdir()))
    assert p["total_retained_bytes"] == sum(path.stat().st_size for path in directory.iterdir())
    assert p["exact_retained_directory_bytes_match_independent_pin"]
    assert p["retained_report_scope_commitments_agree"]
    assert p["private_custody_required"]
    assert p["closed_requirement_count"] == 0
    for field in ("original_package_bytes_replayed", "supplemental_archive_bytes_replayed",
                  "native_matrix_replayed", "native_worklist_replayed", "derived_csv_and_html_regenerated",
                  "manifest_author_authenticated", "provider_export_authenticated",
                  "test_execution_independently_reproduced", *review.FLAGS):
        assert p[field] is False
    assert review.inspect_custody(directory, manifest["sha256"], authorized=True) == value


def test_custody_inspection_optional_archives_are_commitments_only(prepared, tmp_path, monkeypatch):
    _, _, args, archives = fixture(prepared, versions=("3.9", "3.11"), failure="3.9", supplied=("3.9",))
    directory = tmp_path / "transported"
    manifest = review.prepare(directory, *args, archives, authorized=True)
    monkeypatch.setattr(tested, "capture", lambda *a, **k: pytest.fail("unexpected archive replay"))
    p = review.inspect_custody(directory, manifest["sha256"], authorized=True)["payload"]
    assert p["supplemental_pytest_sha256"] == manifest["payload"]["supplemental_pytest_sha256"]
    assert p["exact_retained_directory_bytes_match_independent_pin"]
    assert p["supplemental_archive_bytes_replayed"] is False
    assert p["test_execution_independently_reproduced"] is False
    assert p["native_matrix_replayed"] is False


def test_custody_inspection_explicit_empty_optional_layer(prepared, tmp_path):
    _, _, args, _ = fixture(prepared, versions=())
    directory = tmp_path / "transported"
    value = review.prepare(directory, *args, {}, authorized=True)
    p = review.inspect_custody(directory, value["sha256"], authorized=True)["payload"]
    assert p["supplemental_pytest_sha256"] == value["payload"]["supplemental_pytest_sha256"]
    assert p["supplemental_pytest_sha256"] is not None
    assert not p["supplemental_archive_bytes_replayed"]


@pytest.mark.parametrize("mode", ["wrong_pin", "missing", "extra", "modified", "symlink", "incomplete"])
def test_custody_inspection_refuses_altered_transport_bytes(ready, tmp_path, mode):
    directory = tmp_path / "transported"
    value = review.prepare(directory, *ready, authorized=True)
    pin = value["sha256"]
    target = directory / review.HTML
    if mode == "wrong_pin":
        pin = "f"*64
    elif mode == "missing":
        target.unlink()
    elif mode == "extra":
        (directory / "uncommitted.txt").write_text("extra")
    elif mode == "modified":
        target.write_bytes(target.read_bytes() + b"\n")
    elif mode == "symlink":
        raw = target.read_bytes()
        target.unlink()
        (tmp_path / "outside.html").write_bytes(raw)
        target.symlink_to(tmp_path / "outside.html")
    else:
        (directory / review.MANIFEST).unlink()
    with pytest.raises(ValueError):
        review.inspect_custody(directory, pin, authorized=True)


def changed_child(value, files, name, pin_field, edit):
    original = read_json(files[name])
    edited = reseal(original, edit)
    files[name] = review._json(edited)
    p = copy.deepcopy(value["payload"])
    p[pin_field] = edited["sha256"]
    modified = gate.seal(review.SCHEMA, p)
    return manifest_with_files(modified, files)


@pytest.mark.parametrize("mode", ["identity", "combined", "count", "package", "manifest",
                                  "artifact_count", "blockers", "clinical", "private", "review"])
def test_custody_inspection_refuses_inconsistent_matrix_scope_even_with_resealed_members(ready, tmp_path, mode):
    value, files = capture(ready)

    def edit(p):
        if mode == "identity":
            p["identity"]["head_sha"] = "f"*40
        elif mode == "combined":
            p["combined_observation_sha256"] = "f"*64
        elif mode == "count":
            p["requirement_count"] += 1
        elif mode == "package":
            p["package_sha256"] = "f"*64
        elif mode == "manifest":
            p["manifest_sha256"] = "f"*64
        elif mode == "artifact_count":
            p["unique_selected_artifact_count"] += 1
        elif mode == "blockers":
            p["global_integration_blockers"] = ["invented"]
        elif mode == "clinical":
            p["clinical_validation"] = True
        elif mode == "private":
            p["private_custody_required"] = False
        else:
            p["independent_review_required"] = False

    changed, files = changed_child(value, files, review.MATRIX, "matrix_sha256", edit)
    directory = tmp_path / "transported"
    write_files(directory, files)
    with pytest.raises(ValueError):
        review.inspect_custody(directory, changed["sha256"], authorized=True)


@pytest.mark.parametrize("field,replacement", [
    ("matrix_sha256", "f"*64), ("task_count", 999999), ("closed_requirement_count", 1),
    ("review_tasks_executed", True), ("independent_review_required", False),
    ("global_integration_blockers", ["invented"]),
])
def test_custody_inspection_refuses_inconsistent_worklist_scope(ready, tmp_path, field, replacement):
    value, files = capture(ready)
    changed, files = changed_child(value, files, review.WORKLIST, "worklist_sha256",
                                   lambda p: p.update({field: replacement}))
    directory = tmp_path / "transported"
    write_files(directory, files)
    with pytest.raises(ValueError):
        review.inspect_custody(directory, changed["sha256"], authorized=True)


@pytest.mark.parametrize("mode", ["matrix", "package", "manifest", "blockers", "authority",
                                  "archive_sha", "missing_artifact"])
def test_custody_inspection_refuses_inconsistent_supplemental_commitments(prepared, tmp_path, mode):
    _, _, args, archives = fixture(prepared, versions=("3.12",))
    value, files = capture((*args, archives))

    def edit(p):
        if mode == "matrix":
            p["matrix_sha256"] = "f"*64
        elif mode == "package":
            p["package_sha256"] = "f"*64
        elif mode == "manifest":
            p["manifest_sha256"] = "f"*64
        elif mode == "blockers":
            p["supplemental_observation_blockers"] = ["invented"]
        elif mode == "authority":
            p["test_execution_independently_reproduced"] = True
        else:
            env = next(row for row in p["environments"] if row["python_version"] == "3.12")
            if mode == "archive_sha":
                env["artifact"]["archive_sha256"] = "f"*64
            else:
                env["artifact"] = None

    changed, files = changed_child(value, files, review.TESTS, "supplemental_pytest_sha256", edit)
    directory = tmp_path / "transported"
    write_files(directory, files)
    with pytest.raises(ValueError):
        review.inspect_custody(directory, changed["sha256"], authorized=True)


def test_custody_inspection_does_not_regenerate_resealed_display_files(ready, tmp_path):
    # This deliberately supplies a newly resealed pin. The transport check
    # cannot prove that the sender derived the HTML from native inputs.
    value, files = capture(ready)
    files[review.HTML] += b"<!-- changed bytes -->"
    changed, files = manifest_with_files(value, files)
    directory = tmp_path / "transported"
    write_files(directory, files)
    p = review.inspect_custody(directory, changed["sha256"], authorized=True)["payload"]
    assert p["exact_retained_directory_bytes_match_independent_pin"]
    assert not p["derived_csv_and_html_regenerated"]
    assert not p["native_matrix_replayed"]
    with pytest.raises(ValueError, match="does not reproduce"):
        review.verify(directory, changed["sha256"], *ready, authorized=True)
    with pytest.raises(ValueError):
        review.inspect_custody(directory, value["sha256"], authorized=True)


def test_custody_inspection_requires_authorization_before_read(tmp_path, monkeypatch):
    monkeypatch.setattr(review, "_read", lambda *a, **k: pytest.fail("unapproved directory read"))
    with pytest.raises(ValueError, match="authorization"):
        review.inspect_custody(tmp_path / "transported", "f"*64)


def test_custody_cli_writes_separate_exclusive_receipt(ready, tmp_path, capsys):
    directory = tmp_path / "transported"
    manifest = review.prepare(directory, *ready, authorized=True)
    output = tmp_path / "custody.json"
    flags = ["inspect-custody", "--directory", str(directory), "--review-manifest-sha256",
             manifest["sha256"], "--confirm-private-custody", "--output"]
    assert review.main([*flags, str(output)]) == 0
    value = gate.read_json(output)
    assert capsys.readouterr().out.strip() == value["sha256"]
    assert value == review.inspect_custody(directory, manifest["sha256"], authorized=True)
    assert review.main([*flags, str(output)]) == 2
    assert review.main([*flags, str(directory / "custody.json")]) == 2
    assert not (directory / "custody.json").exists()
    assert "private-test-name" not in capsys.readouterr().err



@pytest.mark.parametrize("archives", [
    [], {"3.10": b"archive"}, {"3.9": b""}, {"3.11": "not bytes"},
    {"3.12": bytearray(b"archive")},
])
def test_bad_archive_selection_refused_before_native_capture(ready, archives, monkeypatch):
    monkeypatch.setattr(matrix, "capture", lambda *a, **k: pytest.fail("invalid archive selection replayed"))
    with pytest.raises(ValueError):
        review.build(*ready, archives, authorized=True)


def test_archive_aggregate_limit_checked_before_native_capture(ready, monkeypatch):
    monkeypatch.setattr(tested, "MAX_TOTAL_ARCHIVE_BYTES", 3)
    monkeypatch.setattr(matrix, "capture", lambda *a, **k: pytest.fail("oversized archive selection replayed"))
    with pytest.raises(ValueError, match="archive budget exceeded"):
        review.build(*ready, {"3.9": b"ab", "3.11": b"cd"}, authorized=True)


@pytest.mark.parametrize("mode", ["unknown_version", "duplicate_version", "reverse_order",
                                  "boolean_size", "zero_size", "invalid_digest"])
def test_supplemental_archive_manifest_requires_exact_bounded_roster(prepared, mode):
    _, _, args, archives = fixture(prepared, versions=("3.9", "3.12"))
    value, _ = capture((*args, archives))

    def edit(p):
        rows = p["supplemental_archive_roster"]
        if mode == "unknown_version":
            rows[0]["python_version"] = "3.10"
        elif mode == "duplicate_version":
            rows[1]["python_version"] = rows[0]["python_version"]
        elif mode == "reverse_order":
            rows.reverse()
        elif mode == "boolean_size":
            rows[0]["size_bytes"] = True
        elif mode == "zero_size":
            rows[0]["size_bytes"] = 0
        else:
            rows[0]["sha256"] = "HEAD"

    changed = reseal(value, edit)
    with pytest.raises(ValueError):
        review._manifest(changed, changed["sha256"])


def test_manifest_rejects_member_larger_than_type_specific_bound(ready):
    value, _ = capture(ready)

    def edit(p):
        item = next(row for row in p["members"] if row["name"] == review.HTML)
        item["size_bytes"] = review.LIMITS[review.HTML] + 1

    changed = reseal(value, edit)
    with pytest.raises(ValueError, match="invalid review member size"):
        review._manifest(changed, changed["sha256"])


def test_custody_inspection_rejects_noncanonical_inner_report(ready, tmp_path):
    value, files = capture(ready)
    files[review.MATRIX] += b" "
    changed, files = manifest_with_files(value, files)
    directory = tmp_path / "transported"
    write_files(directory, files)
    with pytest.raises(ValueError, match="noncanonical matrix bytes"):
        review.inspect_custody(directory, changed["sha256"], authorized=True)


@pytest.mark.parametrize("mode", ["extra", "removed", "identical_replacement", "changed"])
def test_review_read_rejects_directory_mutation_after_last_member(ready, tmp_path, monkeypatch, mode):
    value, files = capture(ready)
    root = tmp_path / "review"
    write_files(root, files)
    original = bundle._read_regular
    reads = []

    def mutate(path, maximum):
        raw = original(path, maximum)
        reads.append(Path(path).name)
        if len(reads) == len(files):
            victim = root / review.MANIFEST
            if mode == "extra":
                (root / "unexpected.json").write_bytes(b"{}")
            elif mode == "removed":
                victim.unlink()
            elif mode == "identical_replacement":
                replacement = tmp_path / "replacement"
                replacement.write_bytes(victim.read_bytes())
                replacement.replace(victim)
            else:
                victim.write_bytes(victim.read_bytes() + b" ")
        return raw

    monkeypatch.setattr(bundle, "_read_regular", mutate)
    with pytest.raises(ValueError):
        review.inspect_custody(root, value["sha256"], authorized=True)
    assert len(reads) == len(files)


def test_review_read_observes_roster_before_manifest(ready, tmp_path, monkeypatch):
    value, files = capture(ready)
    root = tmp_path / "review"
    write_files(root, files)
    original = bundle._read_regular

    def mutate(path, maximum):
        raw = original(path, maximum)
        if Path(path).name == review.MANIFEST:
            victim = root / review.MANIFEST
            replacement = tmp_path / "replacement"
            replacement.write_bytes(raw)
            replacement.replace(victim)
        return raw

    monkeypatch.setattr(bundle, "_read_regular", mutate)
    with pytest.raises(ValueError, match="changed"):
        review._read(root, value["sha256"])


def test_review_publication_detects_readback_roster_mutation(ready, tmp_path, monkeypatch):
    root = tmp_path / "review"
    original = bundle._read_regular
    count = []

    def mutate(path, maximum):
        raw = original(path, maximum)
        count.append(path)
        if len(count) == len(review.REQUIRED):
            (root / "unexpected.json").write_bytes(b"{}")
        return raw

    monkeypatch.setattr(bundle, "_read_regular", mutate)
    with pytest.raises(ValueError):
        review.prepare(root, *ready, authorized=True)
    assert not (root / review.MANIFEST).exists()


@pytest.mark.parametrize("kind", ["changed_member_size", "aggregate"])
def test_manifest_directory_preflight_refuses_before_payload_reads(ready, tmp_path, monkeypatch, kind):
    value, files = capture(ready)
    root = tmp_path / "review"
    write_files(root, files)
    manifest_name = review.MANIFEST
    if kind == "changed_member_size":
        victim = root / next(name for name in sorted(files) if name != manifest_name)
        victim.write_bytes(victim.read_bytes() + b"x")
    else:
        monkeypatch.setattr(review, "MAX_DIRECTORY_BYTES", sum(map(len, files.values())) - 1)
    original = review.bundle._read_regular
    reads = []

    def spy(path, maximum):
        reads.append(path.name)
        assert path.name == manifest_name, "payload read before full size preflight"
        return original(path, maximum)

    monkeypatch.setattr(review.bundle, "_read_regular", spy)
    with pytest.raises(gate.GateError):
        review._read(root, value["sha256"])
    assert reads == ([manifest_name] if kind == "changed_member_size" else [])
