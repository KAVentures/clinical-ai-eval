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
    assert sorted(files) == sorted((*review.REQUIRED, review.TESTS, review.MANIFEST))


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
