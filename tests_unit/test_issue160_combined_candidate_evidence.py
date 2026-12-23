"""Combined evidence uses actual pinned local Git objects and synthetic CI exports.

The synthetic source and receipt fixtures test associations only.
They neither authenticate GitHub nor demonstrate scientific qualification.
"""
import copy
import hashlib
from pathlib import Path

import pytest

from tools import issue160_ci_evidence as ci
from tools import issue160_citation_ci_evidence as citation
from tools import issue160_citation_wheel_acceptance as acceptance
from tools import issue160_combined_candidate_evidence as combined
from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_citation_traceability as source
from tools import issue160_release_evidence as release
from tests_unit.test_issue160_payload_receipts import make_reports
from tests_unit.test_issue160_release_payload import wheel, APP, META, DIST
from tools import issue160_release_payload as app
from tests_unit.test_issue160_citation_traceability import graph, git, write, commit
from tests_unit.test_issue160_citation_ci_evidence import fixture
from tests_unit.test_issue160_ci_evidence import receipt, native_receipts, receipt_members, archive


def reseal(value, edit):
    payload = copy.deepcopy(value["payload"])
    edit(payload)
    return gate.seal(value["schema"], payload)


def export_ci(identity, root, scratch):
    git_reader = gate.Git(root)
    actual_tree = git_reader.tree(identity["checkout_sha"])
    tree_digest = gate._tree_digest(actual_tree)
    expected_sources = app.expected_sources(actual_tree)
    args, report, _ = fixture()
    plan, _, run, jobs, artifacts, _, _ = args
    plan["ci_plan"]["identity"] = identity
    run["repository"] = {"id": identity["repository_id"], "full_name": identity["repository"]}
    for key in ("run_attempt", "head_sha"):
        run[key] = identity[key]
    run["id"] = identity["run_id"]
    run["pull_requests"] = [{
        "number": identity["pr_number"], "head": {"sha": identity["head_sha"]},
        "base": {"sha": identity["base_sha"], "ref": "main", "repo": {"id": identity["repository_id"]}},
    }]
    for job in jobs["jobs"]:
        for key in ("run_id", "run_attempt", "head_sha"):
            job[key] = identity[key]
    original = receipt(identity)
    retained = native_receipts(original)
    old = archive([("manifest.json", ci.make_manifest(identity, original, retained)),
                   ("report.json", original), *receipt_members(retained)])
    report = reseal(report, lambda p: p.update(source_commit=identity["checkout_sha"]))
    new = archive([("manifest.json", citation.make_manifest(identity, report)), ("report.json", report)])
    for item, name, raw in zip(artifacts["artifacts"],
                               (ci.artifact_name(identity), citation.artifact_name(identity)), (old, new)):
        item.update(name=name, digest="sha256:" + hashlib.sha256(raw).hexdigest(),
                    workflow_run={"id": identity["run_id"], "repository_id": identity["repository_id"],
                                  "head_sha": identity["head_sha"]})
    # Exercise the canonical payload validator with actual synthetic wheels
    # and internally consistent payload reports; bind them to this graph.
    application = scratch / "clinical_ai_eval-0.22.1-py3-none-any.whl"
    files = {path: git_reader._run("cat-file", "blob", row["git_blob_sha1"])
             for path, row in expected_sources.items()}
    digest = wheel(application, {**files, **META})
    wheel_rows = app.inspect_wheel(application, digest, DIST)
    reports = {**make_reports(scratch / "core", "core", application, digest),
               **make_reports(scratch / "signing", "signing", application, digest)}
    for key, value in list(reports.items()):
        profile = key.split("-", 1)[0]
        updated = dict(value["payload"], source_commit=identity["checkout_sha"],
                       release_id=plan[profile + "_release_id"])
        if key.endswith("-application.json"):
            updated["source_tree_sha256"] = tree_digest
            rows = app.compare_source(expected_sources, wheel_rows, DIST)
            updated["source_rows"] = rows
            updated.update(app.summarize(rows, updated["installed_rows"]))
        reports[key] = gate.seal(value["schema"], updated)
    payload_raw = archive(reports.items())
    wheel_job = next(row for row in jobs["jobs"] if row["name"] == "wheel")
    # Match the real workflow: original acceptance, payload comparisons,
    # then the separate citation rehearsal.
    steps = wheel_job["steps"]
    first = min(step["number"] for step in steps if step["name"] in citation.STEPS)
    for step in steps:
        if step["number"] >= first:
            step["number"] += len(release.STEPS)
    steps.extend({"number": first + i, "name": name, "status": "completed", "conclusion": "success"}
                 for i, name in enumerate(release.STEPS))
    steps.sort(key=lambda step: step["number"])
    artifacts["artifacts"].append({"id": 91, "name": release.artifact_name(identity), "expired": False,
        "digest": "sha256:" + hashlib.sha256(payload_raw).hexdigest(),
        "workflow_run": {"id": identity["run_id"], "repository_id": identity["repository_id"],
                         "head_sha": identity["head_sha"]}})
    artifacts["total_count"] += 1
    return plan, citation.pin_plan(plan), run, jobs, artifacts, old, new, payload_raw


def prepare(graph, *, checkout_differs=False, source_checkout=False, run_attempt=2):
    root, roster, extension, baseline = graph
    roster = copy.deepcopy(roster)
    # Supply the required real application source layout on the combined head.
    # The source gate fixture's own modules are also packaged into the wheel.
    for path, raw in APP.items():
        file = root / path.removeprefix("caeval/_data/")
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(raw)
    roster["candidate_commit"] = commit(root, "add synthetic application sources")
    head, base = roster["candidate_commit"], roster["main_commit"]
    git(root, "checkout", "main")
    git(root, "merge", "--no-ff", "--no-edit", "combined")
    checkout = git(root, "rev-parse", "HEAD")
    if checkout_differs:
        write(root, "merge-only.py", "not executed\n")
        git(root, "add", "merge-only.py")
        tree = git(root, "write-tree")
        checkout = git(root, "commit-tree", tree, "-p", base, "-p", head, "-m", "different merge tree")
        git(root, "reset", "--hard", checkout)
    tree = git(root, "rev-parse", checkout + "^{tree}")
    identity = {"repository": roster["repository"], "repository_id": 13,
                "pr_number": roster["candidate_pr"], "head_sha": head, "base_sha": base,
                "checkout_sha": checkout, "checkout_tree_sha": tree, "run_id": 51,
                "run_attempt": run_attempt}
    if source_checkout:
        roster["candidate_commit"] = checkout
    plan, pin, run, jobs, artifacts, old, new, payload_raw = export_ci(identity, root, root.parent)
    inputs = (roster, audit.pin_roster(roster), extension, extension["sha256"], plan, pin)
    frozen = combined.freeze(*inputs, *baseline)
    return root, frozen, frozen["sha256"], *inputs, baseline, run, jobs, artifacts, old, new, payload_raw


@pytest.fixture
def prepared(graph):
    return prepare(graph)


def observe(prepared):
    return combined.assess(*prepared)


def test_same_candidate_complete_source_and_ci_replay(prepared):
    value = observe(prepared)
    p = value["payload"]
    assert p["declared_source_and_ci_observations_complete"]
    assert p["integration_observation_blockers"] == []
    assert p["source"]["all_declared_branch_proposals_match_candidate"]
    assert p["source"]["all_selected_anchors_present"]
    assert p["source"]["master_requirements_without_selected_anchors"]
    assert p["master_requirements_without_source_anchors_remain_open"]
    assert p["source"]["closed_requirement_count"] == p["closed_requirement_count"] == 0
    assert p["checkout_binding"]["head_tree_identical_to_checkout"]
    assert p["checkout_binding"]["source_candidate_kind"] == "pr_head"
    assert p["ci"]["required_success_evidence_observed"]
    assert p["ci"]["original_installed_archive_supplied"]
    assert p["ci"]["citation_installed_archive_supplied"]
    assert p["release_payload"]["payload_archive_supplied"]
    assert p["release_payload"]["required_combined_evidence_observed"]
    for item in p["release_payload"]["application_source_bindings"].values():
        assert item["all_declared_source_paths_and_blob_ids_match_checkout"]
        assert not item["original_wheel_bytes_independently_read"]
        assert item["source_path_count"] > 0
    assert p["core_release_id"] != p["signing_release_id"]
    assert p["independent_review_required"]
    assert all(p[k] is False for k in combined.FLAGS)
    assert combined.verify(value, value["sha256"], *prepared) == value
    assert git(prepared[0], "status", "--porcelain") == ""


def test_source_checkout_is_allowed_when_merge_tree_differs(graph):
    prepared = prepare(graph, checkout_differs=True, source_checkout=True)
    p = observe(prepared)["payload"]
    binding = p["checkout_binding"]
    assert not binding["head_tree_identical_to_checkout"]
    assert binding["source_candidate_kind"] == "pr_checkout"
    assert binding["source_candidate_commit"] == binding["checkout_commit"]
    assert p["declared_source_and_ci_observations_complete"]


def test_head_only_source_observation_refuses_different_merge_tree(graph, monkeypatch):
    prepared = prepare(graph, checkout_differs=True, source_checkout=False)
    monkeypatch.setattr(citation, "assess", lambda *a: pytest.fail("CI inspected under wrong source tree"))
    monkeypatch.setattr(source, "capture", lambda *a: pytest.fail("wrong source tree captured"))
    with pytest.raises(ValueError, match="head tree differs"):
        observe(prepared)


def test_git_checkout_binding_does_not_depend_on_worktree_head(prepared):
    root, plan = prepared[:2]
    binding = combined.checkout_binding(root, plan["payload"])
    git(root, "checkout", "combined")
    assert combined.checkout_binding(root, plan["payload"]) == binding


@pytest.mark.parametrize("field", ["checkout_tree_sha", "checkout_sha", "head_sha", "base_sha"])
def test_checkout_identity_mismatch_refused(prepared, field):
    p = copy.deepcopy(prepared[1]["payload"])
    p["identity"][field] = "f"*40
    with pytest.raises(ValueError):
        combined.checkout_binding(prepared[0], p)


def test_wrong_parent_order_refused_even_when_git_objects_exist(prepared):
    p = copy.deepcopy(prepared[1]["payload"])
    i = p["identity"]
    i["head_sha"], i["base_sha"] = i["base_sha"], i["head_sha"]
    with pytest.raises(ValueError, match="local merge parents differ"):
        combined.checkout_binding(prepared[0], p)


def test_one_parent_commit_cannot_be_substituted_for_synthetic_merge(prepared):
    p = copy.deepcopy(prepared[1]["payload"])
    i = p["identity"]
    i["checkout_sha"] = i["base_sha"]
    i["checkout_tree_sha"] = git(prepared[0], "rev-parse", i["base_sha"] + "^{tree}")
    with pytest.raises(ValueError, match="local merge parents differ"):
        combined.checkout_binding(prepared[0], p)


@pytest.mark.parametrize("position", [2, 4, 6, 8])
def test_bad_plan_or_input_pin_fails_before_git_access(prepared, monkeypatch, position):
    changed = list(prepared)
    changed[position] = "f"*64
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("Git accessed under wrong pin"))
    with pytest.raises(ValueError):
        observe(changed)


@pytest.mark.parametrize("field", ["repository", "candidate_pr", "main_commit", "candidate_commit"])
def test_freeze_requires_exact_roster_ci_association(prepared, field):
    _, _, _, roster, _, extension, ep, ci_plan, cp, baseline, *_ = prepared
    roster = copy.deepcopy(roster)
    roster[field] = {"repository": "other/repo", "candidate_pr": 999,
                     "main_commit": "a"*40, "candidate_commit": "a"*40}[field]
    with pytest.raises(ValueError):
        combined.freeze(roster, gate.digest(roster), extension, ep, ci_plan, cp, *baseline)


def test_pending_workflow_and_missing_archives_remain_visible(prepared):
    changed = list(prepared)
    changed[10] = dict(changed[10], status="in_progress", conclusion=None)
    changed[11] = {"jobs": [], "total_count": 0}
    changed[12] = {"artifacts": [], "total_count": 0}
    changed[13:] = [None, None, None]
    p = observe(changed)["payload"]
    assert not p["declared_source_and_ci_observations_complete"]
    assert "ci:workflow_success_not_observed" in p["integration_observation_blockers"]
    assert "ci:citation_receipt_artifact_not_observed" in p["integration_observation_blockers"]
    assert "ci:installed_receipt_artifact_not_observed" in p["integration_observation_blockers"]
    assert p["source"]["all_declared_branch_proposals_match_candidate"]
    assert p["closed_requirement_count"] == 0


@pytest.mark.parametrize("index,blocker", [
    (13, "ci:installed_receipt_archive_not_supplied"),
    (14, "ci:citation_receipt_archive_not_supplied"),
    (15, "release:payload_comparison_archive_not_supplied"),
])
def test_missing_archive_cannot_be_replaced_by_green_jobs(prepared, index, blocker):
    changed = list(prepared)
    changed[index] = None
    p = observe(changed)["payload"]
    assert blocker in p["integration_observation_blockers"]
    assert not p["declared_source_and_ci_observations_complete"]


def test_wrong_ci_attempt_fails_before_source_capture(prepared, monkeypatch):
    changed = list(prepared)
    changed[10] = dict(changed[10], run_attempt=3)
    monkeypatch.setattr(source, "capture", lambda *a: pytest.fail("source captured under wrong run"))
    with pytest.raises(ValueError, match="workflow run identity differs"):
        observe(changed)


def test_resealed_source_tree_mismatch_refuses_observation(prepared, monkeypatch):
    original = source.capture
    def changed(*args):
        return reseal(original(*args), lambda p: p.update(candidate_tree_sha256="f"*64))
    monkeypatch.setattr(source, "capture", changed)
    with pytest.raises(ValueError, match="source observation tree differs"):
        observe(prepared)


def test_green_ci_does_not_hide_unpreserved_dependency_source(graph):
    root, roster, _, _ = graph
    write(root, "caeval/old.py", "not executed\n")
    roster["candidate_commit"] = commit(root, "reverted source")
    p = observe(prepare(graph))["payload"]
    assert p["ci"]["required_success_evidence_observed"]
    assert "source_dependency_review_required:1" in p["integration_observation_blockers"]
    assert not p["declared_source_and_ci_observations_complete"]
    assert not p["supersession_authorized"]


def test_green_ci_does_not_hide_missing_selected_source(graph):
    root, roster, _, _ = graph
    (root / "caeval/citation_fixture.py").unlink()
    roster["candidate_commit"] = commit(root, "removed source")
    p = observe(prepare(graph))["payload"]
    assert "source_anchor_unavailable:r001" in p["integration_observation_blockers"]
    assert "source_dependency_review_required:2" in p["integration_observation_blockers"]
    assert not p["declared_source_and_ci_observations_complete"]


@pytest.mark.parametrize("flag", combined.FLAGS)
def test_resealed_plan_authority_claim_fails_before_any_git(prepared, monkeypatch, flag):
    changed = list(prepared)
    changed[1] = reseal(changed[1], lambda p: p.update({flag: True}))
    changed[2] = changed[1]["sha256"]
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("unexpected Git access"))
    with pytest.raises(ValueError, match="unestablished authority"):
        observe(changed)


@pytest.mark.parametrize("flag", combined.FLAGS)
def test_resealed_observation_authority_claim_fails_before_replay(prepared, monkeypatch, flag):
    # A forged minimal report is sufficient to exercise the early authority gate.
    p = {"plan_sha256": prepared[2], **{name: False for name in combined.FLAGS}}
    p[flag] = True
    bad = gate.seal(combined.REPORT, p)
    monkeypatch.setattr(combined, "assess", lambda *a: pytest.fail("unexpected replay"))
    with pytest.raises(ValueError, match="unestablished authority"):
        combined.verify(bad, bad["sha256"], *prepared)


def test_resealed_observation_cannot_hide_source_or_ci_gap(prepared):
    value = observe(prepared)
    bad = reseal(value, lambda p: p["source"].update(master_requirements_without_selected_anchors=[]))
    with pytest.raises(ValueError, match="does not reproduce"):
        combined.verify(bad, bad["sha256"], *prepared)


def paths(tmp_path, prepared):
    root, frozen, pin, roster, rp, extension, ep, ci_plan, cp, baseline, run, jobs, artifacts, old, new, payload_raw = prepared
    def put(name, value):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        return str(path)
    flags = []
    for key, value, digest in zip(("checklist", "mapping", "spec", "roster", "extension", "ci-plan"),
                                  (*baseline[::2], roster, extension, ci_plan),
                                  (*baseline[1::2], rp, ep, cp)):
        flags.extend(("--" + key, put(key, value), "--" + key + "-sha256", digest))
    full = [*flags, "--repository", str(root), "--plan", put("plan", frozen), "--plan-sha256", pin]
    for key, value in (("run", run), ("jobs", jobs), ("artifacts", artifacts)):
        full.extend(("--" + key, put(key, value)))
    for key, raw in (("original-archive", old), ("citation-archive", new), ("payload-archive", payload_raw)):
        path = tmp_path / (key + ".zip")
        path.write_bytes(raw)
        full.extend(("--" + key, str(path)))
    return flags, full


def test_cli_freeze_assess_and_verify_exact_inputs(tmp_path, prepared, capsys):
    flags, full = paths(tmp_path, prepared)
    frozen = tmp_path / "frozen.json"
    assert combined.main(["freeze", *flags, "--output", str(frozen)]) == 0
    assert gate.read_json(frozen) == prepared[1]
    out = tmp_path / "combined.json"
    assert combined.main(["assess", *full, "--output", str(out)]) == 0
    value = gate.read_json(out)
    assert value == observe(prepared)
    verified = tmp_path / "verified.json"
    assert combined.main(["verify", *full, "--report", str(out), "--report-sha256", value["sha256"],
                          "--output", str(verified)]) == 0
    assert gate.read_json(verified) == value
    assert str(tmp_path) not in capsys.readouterr().out


def test_cli_rejects_output_inside_reviewed_repository(tmp_path, prepared, monkeypatch):
    _, full = paths(tmp_path, prepared)
    monkeypatch.setattr(gate, "read_json", lambda *a: pytest.fail("unexpected input read"))
    out = prepared[0] / "forbidden.json"
    assert combined.main(["assess", *full, "--output", str(out)]) == 2
    assert not out.exists()


def test_cli_wrong_run_is_rejected_before_archive_reads(tmp_path, prepared, monkeypatch):
    _, full = paths(tmp_path, prepared)
    changed = tmp_path / "wrong-run.json"
    gate.write_json(changed, dict(prepared[10], run_attempt=9))
    full[full.index("--run") + 1] = str(changed)
    monkeypatch.setattr(ci, "_archive_bytes", lambda *a: pytest.fail("archive read under wrong attempt"))
    monkeypatch.setattr(citation, "archive_bytes", lambda *a: pytest.fail("archive read under wrong attempt"))
    out = tmp_path / "refused.json"
    assert combined.main(["assess", *full, "--output", str(out)]) == 2
    assert not out.exists()


def test_payload_report_must_describe_the_exact_tested_tree(prepared):
    from tools import issue160_payload_receipts as payload
    changed = list(prepared)
    artifacts = copy.deepcopy(changed[12])
    row = next(item for item in artifacts["artifacts"] if item["name"].startswith("issue160-payload-comparison-"))
    docs = payload.read_archive(changed[15], row["digest"][7:])
    for name in ("core-application.json", "signing-application.json"):
        docs[name] = reseal(docs[name], lambda p: p.update(source_tree_sha256="f"*64))
    raw = archive(docs.items())
    row["digest"] = "sha256:" + hashlib.sha256(raw).hexdigest()
    changed[12], changed[15] = artifacts, raw
    with pytest.raises(ValueError, match="payload source tree differs"):
        observe(changed)


def test_combined_source_does_not_replace_payload_acceptance(prepared):
    changed = list(prepared)
    changed[12] = copy.deepcopy(changed[12])
    changed[12]["artifacts"] = [r for r in changed[12]["artifacts"]
                               if not r["name"].startswith("issue160-payload-comparison-")]
    changed[12]["total_count"] -= 1
    changed[15] = None
    p = observe(changed)["payload"]
    assert p["ci"]["required_success_evidence_observed"]
    assert not p["release_payload"]["required_combined_evidence_observed"]
    assert "release:payload_comparison_artifact_not_observed" in p["integration_observation_blockers"]
    assert not p["declared_source_and_ci_observations_complete"]


def test_inconsistent_canonical_original_ci_reports_refuse(prepared, monkeypatch):
    original = release.assess
    def changed(*args):
        return reseal(original(*args), lambda p: p["original_ci_report"]["payload"].update(blockers=["mismatch"]))
    monkeypatch.setattr(release, "assess", changed)
    with pytest.raises(ValueError, match="canonical original CI observations differ"):
        observe(prepared)


def test_original_version_is_retained_even_when_citation_archive_missing(prepared):
    changed = list(prepared)
    changed[14] = None
    p = observe(changed)["payload"]
    assert p["ci"]["original_installed_version"] == "0.22.1"
    assert p["ci"]["citation_installed_version"] is None
    assert not p["declared_source_and_ci_observations_complete"]


def test_citation_steps_must_follow_payload_comparison_steps(prepared):
    changed = list(prepared)
    changed[11] = copy.deepcopy(changed[11])
    steps = next(row["steps"] for row in changed[11]["jobs"] if row["name"] == "wheel")
    left = [s for s in steps if s["name"] in release.STEPS]
    right = [s for s in steps if s["name"] in citation.STEPS]
    # Both component validators still see their individual steps in
    # order, but the combined workflow has been reordered.
    for a, b in zip(left, right):
        a["number"], b["number"] = b["number"], a["number"]
    steps.sort(key=lambda s: s["number"])
    with pytest.raises(ValueError, match="citation acceptance precedes"):
        observe(changed)


def test_partial_payload_archive_still_checks_present_application_source(prepared):
    from tools import issue160_payload_receipts as payload
    changed = list(prepared)
    artifacts = copy.deepcopy(changed[12])
    row = next(item for item in artifacts["artifacts"] if item["name"].startswith("issue160-payload-comparison-"))
    docs = payload.read_archive(changed[15], row["digest"][7:])
    del docs["core-dependencies.json"]
    raw = archive(docs.items())
    row["digest"] = "sha256:" + hashlib.sha256(raw).hexdigest()
    changed[12], changed[15] = artifacts, raw
    p = observe(changed)["payload"]
    assert "release:payload:missing_receipt:core-dependencies.json" in p["integration_observation_blockers"]
    assert p["release_payload"]["application_source_bindings"]["core"]["all_declared_source_paths_and_blob_ids_match_checkout"]
    assert not p["declared_source_and_ci_observations_complete"]


def test_source_binding_refuses_incomplete_claim_even_when_native_arithmetic_is_consistent(prepared):
    from tools import issue160_payload_receipts as payload
    result = observe(prepared)["payload"]
    binding = result["checkout_binding"]
    artifact = next(item for item in prepared[12]["artifacts"] if item["name"].startswith("issue160-payload-comparison-"))
    docs = payload.read_archive(prepared[15], artifact["digest"][7:])
    document = docs["core-application.json"]
    # Removing a source row can make a smaller internally consistent
    # declaration. The native source-roster binding must still reject it.
    raw = copy.deepcopy(document["payload"])
    raw["source_rows"] = [row for row in raw["source_rows"] if row["path"] != "caeval/analysis.py"]
    raw.update(app.summarize(raw["source_rows"], raw["installed_rows"]))
    docs["core-application.json"] = gate.seal(document["schema"], raw)
    with pytest.raises(ValueError):
        combined._source_payload_binding(prepared[0], binding, docs,
                                        {"core": result["core_release_id"], "signing": result["signing_release_id"]})


@pytest.mark.parametrize("archive_flag", ["original-archive", "citation-archive", "payload-archive"])
def test_cli_assess_missing_single_archive_retains_incomplete_observation(tmp_path, prepared, archive_flag):
    _, full = paths(tmp_path, prepared)
    index = full.index("--" + archive_flag)
    del full[index:index + 2]
    out = tmp_path / "incomplete.json"
    assert combined.main(["assess", *full, "--output", str(out)]) == 3
    result = gate.read_json(out)
    assert result["payload"]["declared_source_and_ci_observations_complete"] is False
    assert result["payload"]["integration_observation_blockers"]
    verify = tmp_path / "verified-incomplete.json"
    assert combined.main(["verify", *full, "--report", str(out), "--report-sha256",
                          result["sha256"], "--output", str(verify)]) == 3
    assert gate.read_json(verify) == result


def test_cli_verify_refuses_retained_report_with_changed_payload_archive(tmp_path, prepared):
    _, full = paths(tmp_path, prepared)
    report = tmp_path / "retained.json"
    value = observe(prepared)
    gate.write_json(report, value)
    archive_path = Path(full[full.index("--payload-archive") + 1])
    archive_path.write_bytes(archive_path.read_bytes() + b"altered")
    out = tmp_path / "refused.json"
    assert combined.main(["verify", *full, "--report", str(report), "--report-sha256",
                          value["sha256"], "--output", str(out)]) == 2
    assert not out.exists()
