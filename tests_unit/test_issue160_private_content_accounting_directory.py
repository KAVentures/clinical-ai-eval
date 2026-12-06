"""Complete accounting directories retain native components and exact byte commitments."""
import copy
import hashlib
import os

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_multi_dependency_content as content
from tools import issue160_native_content_accounting_view as accounting
from tools import issue160_native_source_reconciliation_view as view
from tools import issue160_private_combined_replay as bundle
from tools import issue160_private_content_accounting_directory as export
from tools import issue160_private_content_accounting_export as formats
from tools import issue160_private_review_directory as directory
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_native_content_accounting_view import explicit_spec
from tests_unit.test_issue160_native_source_reconciliation_view import overlapping
from tests_unit.test_issue160_private_review_notes import native, capture_args, event_chain, cli_files


def args(native, events=()):
    return capture_args(native, list(events))


def build(native, events=(), **kwargs):
    return export.build(*args(native, events), authorized=True, **kwargs)


def write(root, files):
    root.mkdir()
    for name, raw in files.items():
        (root / name).write_bytes(raw)


def recommit(value, files):
    p = copy.deepcopy(value["payload"])
    for row in p["members"]:
        raw = files[row["name"]]
        row.update(size_bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    changed = gate.seal(export.SCHEMA, p)
    files[export.MANIFEST] = directory._json(changed)
    return changed, files


def test_directory_reuses_canonical_component_replay_once(native, monkeypatch):
    original = accounting.capture_components
    calls = []

    def spy(*inputs, **kwargs):
        calls.append(True)
        return original(*inputs, **kwargs)

    monkeypatch.setattr(accounting, "capture_components", spy)
    manifest, files = build(native)
    assert len(calls) == 1
    v, plan, checked, report = original(*args(native), authorized=True)
    assert files[export.RECONCILIATION] == directory._json(v)
    assert files[export.PLAN] == directory._json(plan)
    assert files[export.CHECK] == directory._json(checked)
    assert files[export.ACCOUNTING] == directory._json(report)
    for fmt, name in export.FORMATS.items():
        assert files[name] == formats._render(report, fmt)
    p = manifest["payload"]
    assert p["reconciliation_sha256"] == v["sha256"]
    assert p["content_plan_sha256"] == plan["sha256"]
    assert p["content_check_sha256"] == checked["sha256"]
    assert p["accounting_view_sha256"] == report["sha256"]
    assert p["resolutions_sha256"] is None
    assert export.RESOLUTIONS not in files
    assert set(files) == {*export.REQUIRED, export.MANIFEST}
    assert [row["name"] for row in p["members"]] == sorted(export.REQUIRED)
    for row in p["members"]:
        data = files[row["name"]]
        assert row["size_bytes"] == len(data)
        assert row["sha256"] == hashlib.sha256(data).hexdigest()
    assert p["closed_task_count"] == p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in export.FLAGS)
    assert git(native[0][0], "status", "--porcelain") == ""


def test_optional_explicit_resolution_is_retained_and_replayed(overlapping, tmp_path):
    inputs, _, _, resolution = explicit_spec(overlapping)
    kw = dict(resolutions=resolution, resolutions_pin=resolution["sha256"], authorized=True)
    manifest, files = export.build(*inputs, **kw)
    p = manifest["payload"]
    assert p["resolutions_sha256"] == resolution["sha256"]
    assert files[export.RESOLUTIONS] == directory._json(resolution)
    assert p["exact_candidate_content_accounted_for"]
    assert p["candidate_tree_sha256"] == p["expected_tree_sha256"]
    assert p["candidate_difference_count"] == p["remaining_required_resolution_count"] == 0
    target = tmp_path / "resolved"
    assert export.prepare(target, *inputs, **kw) == manifest
    assert export.verify(target, manifest["sha256"], *inputs, **kw) == manifest
    receipt = export.inspect_custody(target, manifest["sha256"], authorized=True)["payload"]
    assert receipt["resolutions_sha256"] == resolution["sha256"]
    assert receipt["native_git_tree_replayed"] is False
    assert receipt["derived_html_and_csv_regenerated"] is False


def test_private_deterministic_output_and_original_input_preservation(native, tmp_path):
    events = event_chain(native[2])
    manifest, files = build(native, events)
    a, b = tmp_path / "a", tmp_path / "b"
    for target in (a, b):
        assert export.prepare(target, *args(native, events), authorized=True) == manifest
        assert {file.name: file.read_bytes() for file in target.iterdir()} == files
        if os.name == "posix":
            assert target.stat().st_mode & 0o077 == 0
            assert all(file.stat().st_mode & 0o077 == 0 for file in target.iterdir())
        for event in events:
            for raw in files.values():
                assert event["payload"]["note"].encode() not in raw
                assert event["payload"]["reviewer_label"].encode() not in raw
    assert export.verify(a, manifest["sha256"], *args(native, events), authorized=True) == manifest
    assert git(native[0][0], "status", "--porcelain") == ""


@pytest.mark.parametrize("kind", ["existing", "file", "symlink", "in_repo", "ancestor", "protected", "missing_parent"])
def test_output_boundary_refused_before_native_replay(native, tmp_path, monkeypatch, kind):
    target = tmp_path / "new"
    protected = ()
    if kind == "existing":
        target.mkdir()
    elif kind == "file":
        target.write_text("unchanged")
    elif kind == "symlink":
        target.symlink_to(tmp_path / "missing", target_is_directory=True)
    elif kind == "in_repo":
        target = native[0][0] / "forbidden"
    elif kind == "ancestor":
        target = native[0][0].parent
    elif kind == "protected":
        protected = (tmp_path,)
    else:
        target = tmp_path / "missing" / "new"
    monkeypatch.setattr(export, "build", lambda *a, **k: pytest.fail("invalid output replayed"))
    with pytest.raises(ValueError):
        export.prepare(target, *args(native), protected=protected, authorized=True)
    if kind == "file":
        assert target.read_text() == "unchanged"


def test_interrupted_publication_never_has_completion_manifest(native, tmp_path, monkeypatch):
    target = tmp_path / "interrupted"
    original = bundle._write_private
    names = []

    def fail(path, raw):
        names.append(path.name)
        if len(names) == 3:
            raise OSError("synthetic write failure")
        return original(path, raw)

    monkeypatch.setattr(bundle, "_write_private", fail)
    with pytest.raises(OSError):
        export.prepare(target, *args(native), authorized=True)
    assert target.is_dir()
    assert export.MANIFEST not in names
    assert not (target / export.MANIFEST).exists()
    with pytest.raises(ValueError):
        export.inspect_custody(target, "f"*64, authorized=True)


def test_manifest_is_written_only_after_all_members(native, tmp_path, monkeypatch):
    original = bundle._write_private
    names = []

    def spy(path, raw):
        names.append(path.name)
        return original(path, raw)

    monkeypatch.setattr(bundle, "_write_private", spy)
    export.prepare(tmp_path / "review", *args(native), authorized=True)
    assert names[-1] == export.MANIFEST
    assert sorted(names[:-1]) == sorted(export.REQUIRED)


@pytest.mark.parametrize("mode", ["missing", "extra", "modified", "symlink", "directory",
                                  "wrong_pin", "noncanonical_manifest"])
def test_directory_bytes_checked_before_native_replay(native, tmp_path, monkeypatch, mode):
    target = tmp_path / "review"
    manifest = export.prepare(target, *args(native), authorized=True)
    pin = manifest["sha256"]
    path = target / export.FORMATS["paths"]
    if mode == "missing":
        path.unlink()
    elif mode == "extra":
        (target / "unexpected.json").write_text("{}")
    elif mode == "modified":
        path.write_bytes(path.read_bytes() + b"\n")
    elif mode == "symlink":
        raw = path.read_bytes()
        path.unlink()
        (tmp_path / "outside.csv").write_bytes(raw)
        path.symlink_to(tmp_path / "outside.csv")
    elif mode == "directory":
        path.unlink()
        path.mkdir()
    elif mode == "wrong_pin":
        pin = "f"*64
    else:
        path = target / export.MANIFEST
        path.write_bytes(path.read_bytes() + b" ")
    monkeypatch.setattr(export, "build", lambda *a, **k: pytest.fail("invalid directory replayed"))
    with pytest.raises(ValueError):
        export.verify(target, pin, *args(native), authorized=True)
    with pytest.raises(ValueError):
        export.inspect_custody(target, pin, authorized=True)


@pytest.mark.parametrize("mode", ["authority", "negative_count", "bool_count", "wrong_type", "bad_digest",
                                  "extra_field", "bad_member", "bad_size", "duplicate_member",
                                  "reverse_members", "fake_resolutions", "limitations"])
def test_manifest_strict_shape(native, mode):
    value, _ = build(native)

    def edit(p):
        if mode == "authority":
            p["clinical_validation"] = True
        elif mode == "negative_count":
            p["candidate_difference_count"] = -1
        elif mode == "bool_count":
            p["remaining_required_resolution_count"] = True
        elif mode == "wrong_type":
            p["exact_candidate_content_accounted_for"] = 1
        elif mode == "bad_digest":
            p["content_plan_sha256"] = "HEAD"
        elif mode == "extra_field":
            p["note"] = "private"
        elif mode == "bad_member":
            p["members"][0]["name"] = "../outside"
        elif mode == "bad_size":
            p["members"][0]["size_bytes"] = 0
        elif mode == "duplicate_member":
            p["members"][1] = p["members"][0]
        elif mode == "reverse_members":
            p["members"].reverse()
        elif mode == "fake_resolutions":
            p["resolutions_sha256"] = "f"*64
        else:
            p["limitations"] = []

    changed = reseal(value, edit)
    with pytest.raises(ValueError):
        export._manifest(changed, changed["sha256"])


def test_custody_inspection_has_no_native_replay_claim(native, tmp_path, monkeypatch):
    value, files = build(native)
    target = tmp_path / "received"
    write(target, files)
    monkeypatch.setattr(accounting, "capture_components", lambda *a, **k: pytest.fail("transport replayed native inputs"))
    p = export.inspect_custody(target, value["sha256"], authorized=True)["payload"]
    assert p["member_count_including_manifest"] == len(files)
    assert p["total_retained_bytes"] == sum(map(len, files.values()))
    assert p["exact_retained_directory_bytes_match_independent_pin"]
    assert p["retained_report_scope_commitments_agree"]
    for field in ("native_git_tree_replayed", "native_provider_review_replayed",
                  "native_journal_replayed", "derived_html_and_csv_regenerated", *export.FLAGS):
        assert p[field] is False


@pytest.mark.parametrize("name,field,replacement,pin_field", [
    (export.PLAN, "candidate_tree_sha256", "f"*64, "content_plan_sha256"),
    (export.CHECK, "difference_count", 999, "content_check_sha256"),
    (export.ACCOUNTING, "review_journal_sha256", "f"*64, "accounting_view_sha256"),
    (export.RECONCILIATION, "native_provider_review_sha256", "f"*64, "reconciliation_sha256"),
    (export.ACCOUNTING, "clinical_validation", True, "accounting_view_sha256"),
])
def test_custody_rejects_resealed_inconsistent_inner_commitments(native, tmp_path, name, field, replacement, pin_field):
    value, files = build(native)
    child = bundle._json(files[name])
    altered = reseal(child, lambda p: p.update({field: replacement}))
    files[name] = directory._json(altered)
    changed = reseal(value, lambda p: p.update({pin_field: altered["sha256"]}))
    changed, files = recommit(changed, files)
    target = tmp_path / "received"
    write(target, files)
    with pytest.raises(ValueError):
        export.inspect_custody(target, changed["sha256"], authorized=True)


def test_resealed_display_bytes_require_full_native_verification(native, tmp_path):
    value, files = build(native)
    files[export.FORMATS["html"]] += b"<!-- altered display -->"
    changed, files = recommit(value, files)
    target = tmp_path / "received"
    write(target, files)
    p = export.inspect_custody(target, changed["sha256"], authorized=True)["payload"]
    assert p["exact_retained_directory_bytes_match_independent_pin"]
    assert not p["derived_html_and_csv_regenerated"]
    with pytest.raises(ValueError, match="does not reproduce"):
        export.verify(target, changed["sha256"], *args(native), authorized=True)
    with pytest.raises(ValueError):
        export.inspect_custody(target, value["sha256"], authorized=True)


def test_resolution_pin_mismatch_refused_before_replay(overlapping, tmp_path, monkeypatch):
    inputs, _, _, resolution = explicit_spec(overlapping)
    target = tmp_path / "resolved"
    manifest = export.prepare(target, *inputs, resolutions=resolution, resolutions_pin=resolution["sha256"], authorized=True)
    monkeypatch.setattr(export, "build", lambda *a, **k: pytest.fail("wrong resolution replayed"))
    for kwargs in ({}, {"resolutions": resolution, "resolutions_pin": "f"*64},
                   {"resolutions_pin": resolution["sha256"]}):
        with pytest.raises(ValueError):
            export.verify(target, manifest["sha256"], *inputs, authorized=True, **kwargs)


def test_unapproved_or_oversized_directory_rejected(native, tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="authorization"):
        export.build(*args(native))
    with pytest.raises(ValueError, match="authorization"):
        export.prepare(tmp_path / "review", *args(native))
    with pytest.raises(ValueError, match="authorization"):
        export.inspect_custody(tmp_path / "received", "f"*64)
    monkeypatch.setattr(export, "MAX_DIRECTORY_BYTES", 1)
    with pytest.raises(ValueError, match="byte budget"):
        build(native)


def test_cli_prepare_verify_and_transport_inspection(native, tmp_path, capsys):
    flags, _ = cli_files(native, tmp_path, [])
    target = tmp_path / "accounting"
    flags += ["--directory", str(target)]
    assert export.main(["prepare", *flags]) == 0
    pin = capsys.readouterr().out.strip()
    manifest = gate.read_json(target / export.MANIFEST)
    assert manifest["sha256"] == pin
    assert export.main(["verify", *flags, "--accounting-manifest-sha256", pin]) == 0
    assert capsys.readouterr().out.strip() == pin
    output = tmp_path / "custody.json"
    common = ["inspect-custody", "--directory", str(target), "--accounting-manifest-sha256", pin,
              "--confirm-private-custody", "--output"]
    assert export.main([*common, str(output)]) == 0
    result = gate.read_json(output)
    assert capsys.readouterr().out.strip() == result["sha256"]
    assert result == export.inspect_custody(target, pin, authorized=True)
    assert export.main(["prepare", *flags]) == 2
    assert export.main([*common, str(output)]) == 2
    assert export.main([*common, str(target / "forbidden.json")]) == 2



def retained_payloads(native):
    value, files = build(native)
    return tuple(bundle._json(files[name])["payload"] for name in
                 (export.RECONCILIATION, export.PLAN, export.CHECK, export.ACCOUNTING))


@pytest.mark.parametrize("kind", [
    "candidate_pr", "candidate_commit", "reviewed_main", "check_commit",
    "roster", "candidate_count", "expected_count", "branch_count", "proposal_count",
    "reference_count", "accounting_reference_count", "outside_count", "blockers",
    "provider_roster", "branch_head", "fork", "branch_ancestry", "duplicate_branch",
    "duplicate_dependency", "duplicate_proposal", "duplicate_navigation",
    "missing_navigation", "wrong_path_reference_count", "wrong_proposal_state",
    "wrong_proposal_reference", "wrong_proposal_entry", "wrong_candidate_difference",
    "unknown_task", "duplicate_task_link", "wrong_task_link_kind", "unlinked_task",
    "task_closed", "navigation_closed", "private_custody", "closed_count",
])
def test_transport_cross_report_relationship_checks(native, kind):
    v, plan, checked, report = retained_payloads(native)
    if kind == "candidate_pr":
        plan["candidate_pr"] = 999
    elif kind == "candidate_commit":
        plan["candidate_commit"] = "f"*40
    elif kind == "reviewed_main":
        v["reviewed_main_commit"] = "f"*40
    elif kind == "check_commit":
        checked["candidate_commit"] = "f"*40
    elif kind == "roster":
        checked["roster_sha256"] = "f"*64
    elif kind == "candidate_count":
        checked["candidate_path_count"] += 1
    elif kind == "expected_count":
        report["expected_path_count"] = 999999
    elif kind == "branch_count":
        plan["dependency_branch_count"] += 1
    elif kind == "proposal_count":
        plan["proposal_path_count"] += 1
    elif kind == "reference_count":
        plan["proposal_reference_count"] += 1
    elif kind == "accounting_reference_count":
        report["proposal_reference_count"] += 1
    elif kind == "outside_count":
        report["outside_proposal_candidate_change_count"] += 1
    elif kind == "blockers":
        report["observed_blockers"] = []
    elif kind == "provider_roster":
        report["unclassified_open_pr_numbers"] = []
    elif kind == "branch_head":
        v["branches"][0]["frozen_head_commit"] = "f"*40
    elif kind == "fork":
        plan["dependencies"][0]["fork_commit"] = "f"*40
    elif kind == "branch_ancestry":
        row = plan["dependencies"][0]
        row["head_is_ancestor_of_candidate"] = not row["head_is_ancestor_of_candidate"]
    elif kind == "duplicate_branch":
        v["branches"][1] = v["branches"][0]
    elif kind == "duplicate_dependency":
        plan["dependencies"][1] = plan["dependencies"][0]
    elif kind == "duplicate_proposal":
        plan["proposal_paths"][1] = plan["proposal_paths"][0]
    elif kind == "duplicate_navigation":
        report["navigation_paths"][1] = report["navigation_paths"][0]
    elif kind == "missing_navigation":
        idx = next(i for i, row in enumerate(report["navigation_paths"]) if row["proposal_references"])
        report["navigation_paths"].pop(idx)
        report["accounted_navigation_path_count"] -= 1
    elif kind == "wrong_path_reference_count":
        report["navigation_paths"][0]["proposal_reference_count"] += 1
    elif kind == "wrong_proposal_state":
        next(row for row in report["navigation_paths"] if row["proposal_references"])["proposal_state"] = "invented"
    elif kind == "wrong_proposal_reference":
        next(row for row in report["navigation_paths"] if row["proposal_references"])["proposal_references"][0]["dependency_pr"] = 999
    elif kind == "wrong_proposal_entry":
        row = next(row for row in report["navigation_paths"] if row["proposal_references"])
        row["proposal_references"][0]["proposed_entry"] = {"mode": "100644", "type": "blob", "oid": "f"*40}
    elif kind == "wrong_candidate_difference":
        next(row for row in report["navigation_paths"] if row["candidate_difference"])["candidate_difference"] = None
    elif kind == "unknown_task":
        report["navigation_paths"][0]["review_context_task_ids"].append("f"*64)
    elif kind == "duplicate_task_link":
        report["navigation_paths"][0]["review_context_task_ids"] *= 2
    elif kind == "wrong_task_link_kind":
        row = next(row for row in report["navigation_paths"] if row["direct_source_journal_task_ids"])
        row["direct_source_journal_task_ids"] = []
    elif kind == "unlinked_task":
        extra = copy.deepcopy(report["linked_journal_tasks"][0])
        extra["journal_task_id"] = "f"*64
        report["linked_journal_tasks"].append(extra)
        report["linked_distinct_journal_task_count"] += 1
    elif kind == "task_closed":
        report["linked_journal_tasks"][0]["task_closed"] = True
    elif kind == "navigation_closed":
        report["navigation_paths"][0]["review_task_closed"] = True
    elif kind == "private_custody":
        v["private_custody_required"] = False
    else:
        report["closed_requirement_count"] = 1
    with pytest.raises(ValueError):
        export._check_retained_links(v, plan, checked, report)


def test_transport_relationship_checker_accepts_native_unresolved_and_resolved_inputs(overlapping):
    args_, _, _, resolved = explicit_spec(overlapping)
    for kwargs in ({}, {"resolutions": resolved, "resolutions_pin": resolved["sha256"]}):
        manifest, files = export.build(*args_, authorized=True, **kwargs)
        payloads = [bundle._json(files[name])["payload"] for name in
                    (export.RECONCILIATION, export.PLAN, export.CHECK, export.ACCOUNTING)]
        export._check_retained_links(*payloads)


def test_forged_cross_report_commitments_fail_even_with_resealed_all_byte_pins(native, tmp_path):
    value, files = build(native)
    source = bundle._json(files[export.PLAN])
    altered_plan = reseal(source, lambda p: p.update(candidate_commit="f"*40))
    checked = bundle._json(files[export.CHECK])
    altered_check = reseal(checked, lambda p: p.update(plan_sha256=altered_plan["sha256"],
                                                       candidate_commit="f"*40))
    report = bundle._json(files[export.ACCOUNTING])
    altered_report = reseal(report, lambda p: p.update(content_plan_sha256=altered_plan["sha256"],
                                                        content_check_sha256=altered_check["sha256"],
                                                        candidate_source_commit="f"*40))
    for name, child in ((export.PLAN, altered_plan), (export.CHECK, altered_check),
                        (export.ACCOUNTING, altered_report)):
        files[name] = directory._json(child)
    changed = reseal(value, lambda p: p.update(content_plan_sha256=altered_plan["sha256"],
                                               content_check_sha256=altered_check["sha256"],
                                               accounting_view_sha256=altered_report["sha256"]))
    changed, files = recommit(changed, files)
    target = tmp_path / "forged"
    write(target, files)
    with pytest.raises(ValueError, match="retained source commit differs"):
        export.inspect_custody(target, changed["sha256"], authorized=True)


def test_exact_transport_manifest_rejects_noncanonical_inner_json(native, tmp_path):
    value, files = build(native)
    files[export.PLAN] += b" "
    changed, files = recommit(value, files)
    target = tmp_path / "noncanonical"
    write(target, files)
    with pytest.raises(ValueError, match="noncanonical retained accounting JSON"):
        export.inspect_custody(target, changed["sha256"], authorized=True)



@pytest.fixture
def resolved_payloads(overlapping):
    inputs, _, _, resolution = explicit_spec(overlapping)
    _, files = export.build(*inputs, resolutions=resolution, resolutions_pin=resolution["sha256"],
                            authorized=True)
    return tuple(bundle._json(files[name])["payload"] for name in
                 (export.ACCOUNTING, export.PLAN, export.CHECK, export.RESOLUTIONS))


@pytest.mark.parametrize("kind", [
    "candidate", "roster", "tree_count", "duplicate_row", "missing_row",
    "required_count", "check_required_count", "check_edit_count", "remaining_required",
    "wrong_kind", "changed_specification", "wrong_basis", "basis_approval",
])
def test_transport_rejects_inconsistent_explicit_resolution_commitments(resolved_payloads, kind):
    value, plan, checked, resolution = resolved_payloads
    if kind == "candidate":
        resolution["candidate_commit"] = "f"*40
    elif kind == "roster":
        resolution["roster_sha256"] = "f"*64
    elif kind == "tree_count":
        resolution["expected_tree_path_count"] += 1
    elif kind == "duplicate_row":
        resolution["rows"][1] = resolution["rows"][0]
    elif kind == "missing_row":
        resolution["rows"].pop()
    elif kind == "required_count":
        resolution["required_resolution_count"] += 1
    elif kind == "check_required_count":
        checked["required_resolutions_specified"] += 1
    elif kind == "check_edit_count":
        checked["explicit_integration_edits_specified"] += 1
    elif kind == "remaining_required":
        checked["remaining_required_resolution_paths"] = ["caeval/old.py"]
    elif kind == "wrong_kind":
        row = next(row for row in resolution["rows"] if row["kind"] == "required_source_resolution")
        row["kind"] = "explicit_integration_edit"
    elif kind == "changed_specification":
        row = next(row for row in value["navigation_paths"] if row["explicit_specification"] is not None)
        row["explicit_specification"]["basis_sha256"] = "f"*64
    elif kind == "wrong_basis":
        row = next(row for row in value["navigation_paths"] if row["basis_observation"] is not None)
        row["basis_observation"]["basis_sha256"] = "f"*64
    else:
        row = next(row for row in value["navigation_paths"] if row["basis_observation"] is not None)
        row["basis_observation"]["basis_approval_established"] = True
    with pytest.raises(ValueError):
        export._check_retained_resolutions(value, plan, checked, resolution)


def test_native_explicit_resolution_roster_reproduces_without_inferred_approval(resolved_payloads):
    value, plan, checked, resolution = resolved_payloads
    export._check_retained_resolutions(value, plan, checked, resolution)
    assert value["exact_candidate_content_accounted_for"]
    assert all(row["basis_observation"]["basis_approval_established"] is False
               for row in value["navigation_paths"] if row["basis_observation"] is not None)


@pytest.mark.parametrize("kind", ["specification_without_resolution", "required_count", "edit_count", "unresolved_roster"])
def test_transport_without_resolution_document_refuses_implicit_choices(overlapping, kind):
    _, plan, checked, value = retained_payloads(overlapping)
    if kind == "specification_without_resolution":
        value["navigation_paths"][0]["explicit_specification"] = {"path": "invented"}
    elif kind == "required_count":
        checked["required_resolutions_specified"] = 1
    elif kind == "edit_count":
        checked["explicit_integration_edits_specified"] = 1
    else:
        checked["remaining_required_resolution_paths"] = []
    with pytest.raises(ValueError):
        export._check_retained_resolutions(value, plan, checked, None)


def test_resealed_resolved_basis_approval_rejected_even_when_all_outer_pins_match(overlapping, tmp_path):
    inputs, _, _, resolution = explicit_spec(overlapping)
    value, files = export.build(*inputs, resolutions=resolution, resolutions_pin=resolution["sha256"], authorized=True)
    report = bundle._json(files[export.ACCOUNTING])

    def edit(p):
        row = next(row for row in p["navigation_paths"] if row["basis_observation"] is not None)
        row["basis_observation"]["basis_approval_established"] = True

    altered = reseal(report, edit)
    files[export.ACCOUNTING] = directory._json(altered)
    changed = reseal(value, lambda p: p.update(accounting_view_sha256=altered["sha256"]))
    changed, files = recommit(changed, files)
    target = tmp_path / "forged"
    write(target, files)
    with pytest.raises(ValueError, match="basis claims approval"):
        export.inspect_custody(target, changed["sha256"], authorized=True)


@pytest.mark.parametrize("kind", ["extra", "removed", "identical_replacement"])
def test_accounting_custody_refuses_mutation_after_last_read(native, tmp_path, monkeypatch, kind):
    manifest, files = build(native)
    root = tmp_path / "accounting"
    write(root, files)
    original = bundle._read_regular
    reads = []

    def mutate(path, maximum):
        raw = original(path, maximum)
        reads.append(path)
        if len(reads) == len(files):
            victim = root / export.MANIFEST
            if kind == "extra":
                (root / "unexpected.json").write_bytes(b"{}")
            elif kind == "removed":
                victim.unlink()
            else:
                replacement = tmp_path / "replacement"
                replacement.write_bytes(victim.read_bytes())
                replacement.replace(victim)
        return raw

    monkeypatch.setattr(bundle, "_read_regular", mutate)
    with pytest.raises(gate.GateError):
        export._read(root, manifest["sha256"])
    assert len(reads) == len(files)


@pytest.mark.parametrize("kind", ["changed_member_size", "aggregate"])
def test_manifest_directory_preflight_refuses_before_payload_reads(native, tmp_path, monkeypatch, kind):
    value, files = build(native)
    root = tmp_path / "accounting"
    write(root, files)
    manifest_name = export.MANIFEST
    if kind == "changed_member_size":
        victim = root / next(name for name in sorted(files) if name != manifest_name)
        victim.write_bytes(victim.read_bytes() + b"x")
    else:
        monkeypatch.setattr(export, "MAX_DIRECTORY_BYTES", sum(map(len, files.values())) - 1)
    original = export.bundle._read_regular
    reads = []

    def spy(path, maximum):
        reads.append(path.name)
        assert path.name == manifest_name, "payload read before full size preflight"
        return original(path, maximum)

    monkeypatch.setattr(export.bundle, "_read_regular", spy)
    with pytest.raises(gate.GateError):
        export._read(root, value["sha256"])
    assert reads == ([manifest_name] if kind == "changed_member_size" else [])
