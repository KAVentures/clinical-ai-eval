"""Native distinct-candidate acceptance: actual Git and synthetic CI archives.

No real provider identity, clinical outcome or deployment is attested.
"""
import copy
import subprocess
import sys

import pytest

from tools import issue160_candidate_continuity as continuity
from tools import issue160_combined_candidate_evidence as combined
from tools import issue160_cross_pr_native_acceptance as cross
from tools import issue160_cross_pr_source_handoff as handoff
from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_private_combined_replay as bundle
from tests_unit.test_issue160_combined_candidate_evidence import prepared, export_ci
from tests_unit.test_issue160_citation_traceability import graph, git, write, commit
from tests_unit.test_issue160_private_combined_replay import members


def successor(prepared, *, changed_head=False, missing_archives=False, pending=False):
    root, _, _, roster, _, extension, ep, ci_plan, _, baseline, *_ = prepared
    roster = copy.deepcopy(roster)
    roster["candidate_pr"] = 170 if roster["candidate_pr"] != 170 else 171
    identity = copy.deepcopy(ci_plan["ci_plan"]["identity"])
    identity["pr_number"] = roster["candidate_pr"]
    identity["run_id"] += 1
    if changed_head:
        git(root, "checkout", "-b", "successor", identity["head_sha"])
        write(root, "new-candidate-note.txt", "synthetic change outside proposals\n")
        head = commit(root, "successor change")
        tree = git(root, "rev-parse", head + "^{tree}")
        checkout = git(root, "commit-tree", tree, "-p", identity["base_sha"], "-p", head,
                       "-m", "synthetic successor merge")
        identity.update(head_sha=head, checkout_sha=checkout, checkout_tree_sha=tree)
        roster["candidate_commit"] = head
    scratch = root.parent / "successor-artifacts"
    scratch.mkdir()
    new_ci, cp, run, jobs, artifacts, original, citation, payload = export_ci(identity, root, scratch)
    rp = audit.pin_roster(roster)
    frozen = combined.freeze(roster, rp, extension, ep, new_ci, cp, *baseline)
    if pending:
        run = dict(run, status="in_progress", conclusion=None)
        jobs = {"jobs": [], "total_count": 0}
        artifacts = {"artifacts": [], "total_count": 0}
        original = citation = payload = None
    elif missing_archives:
        original = citation = payload = None
    return (root, frozen, frozen["sha256"], roster, rp, extension, ep, new_ci, cp,
            baseline, run, jobs, artifacts, original, citation, payload)


def package(value, *, retained=True):
    data, pins = members(value, prior=retained)
    manifest, raw = bundle.build(data, pins, authorized=True)
    return raw, manifest["sha256"], bundle._sha(raw)


def inputs(previous, current):
    root = previous[0]
    left, right = package(previous), package(current)
    a, b = [cross.describe(*row, authorized=True) for row in (left, right)]
    pair = handoff.capture(root, previous[3], previous[4], current[3], current[4], authorized=True)
    plan = cross.freeze(a, b, pair["sha256"])
    return root, plan, plan["sha256"], pair, left[0], right[0]


@pytest.fixture
def ready(prepared):
    return inputs(prepared, successor(prepared))


def build(ready):
    return cross.capture(*ready, authorized=True)


def test_same_checkout_different_pr_requires_independent_native_replay(ready):
    value = build(ready)
    p = value["payload"]
    a, b = p["previous"], p["current"]
    assert a["descriptor"]["identity"]["pr_number"] != b["descriptor"]["identity"]["pr_number"]
    assert a["descriptor"]["identity"]["run_id"] != b["descriptor"]["identity"]["run_id"]
    assert a["native_replay_sha256"] != b["native_replay_sha256"]
    assert a["source_audit_sha256"] != b["source_audit_sha256"]
    assert a["source_tree_sha256"] == b["source_tree_sha256"]
    assert p["candidate_relation"] == "identical"
    assert p["candidate_changed_path_count"] == 0
    assert p["native_source_handoff_reproduced"]
    assert p["previous_assessment_independently_replayed"]
    assert p["current_assessment_independently_replayed"]
    assert p["current_observation_complete"] and not p["current_blockers"]
    assert all(p["comparison"][key] for key in ("same_head_commit", "same_base_commit",
                                               "same_checkout_commit", "same_checkout_tree",
                                               "same_source_tree"))
    assert not any(row["changed"] for row in p["comparison"]["job_changes"])
    assert p["independent_review_required"] and p["new_pr_exact_review_required"]
    assert p["closed_requirement_count"] == 0
    assert all(p[k] is False for k in cross.FLAGS)
    assert cross.verify(value, value["sha256"], *ready, authorized=True) == value
    assert git(ready[0], "status", "--porcelain") == ""


def test_changed_source_commit_and_checkout_are_bound_to_native_handoff(prepared):
    value = build(inputs(prepared, successor(prepared, changed_head=True)))
    p = value["payload"]
    assert p["candidate_relation"] == "forward"
    assert p["candidate_changed_path_count"] == 1
    assert p["comparison"]["same_base_commit"]
    assert not p["comparison"]["same_head_commit"]
    assert not p["comparison"]["same_checkout_commit"]
    assert not p["comparison"]["same_checkout_tree"]
    assert not p["comparison"]["same_source_tree"]
    assert p["current_observation_complete"]


def test_missing_current_archives_not_replaced_by_complete_previous(prepared):
    p = build(inputs(prepared, successor(prepared, missing_archives=True)))["payload"]
    assert p["previous"]["native_snapshot"]["observed_complete"]
    assert not p["current_observation_complete"]
    assert p["previous"]["supplied_archives"] == list(bundle.ARCHIVES)
    assert p["current"]["supplied_archives"] == []
    assert set(p["current_blockers"]) == {
        "ci:installed_receipt_archive_not_supplied",
        "ci:citation_receipt_archive_not_supplied",
        "release:payload_comparison_archive_not_supplied",
    }
    assert set(p["comparison"]["blocker_delta"]["newly_observed"]) == set(p["current_blockers"])
    assert p["comparison"]["supplied_archive_delta"]["no_longer_observed"] == sorted(bundle.ARCHIVES)
    assert all(row["current"] is None and row["changed"]
               for row in p["comparison"]["archive_report_changes"])
    assert not p["historical_ci_transferred"]


def test_pending_current_run_retains_unobserved_job_state(prepared):
    p = build(inputs(prepared, successor(prepared, pending=True)))["payload"]
    assert p["comparison"]["current_workflow"] == {"status": "in_progress", "conclusion": None}
    assert all(row["current"]["status"] == "not_observed" for row in p["comparison"]["job_changes"])
    assert "ci:workflow_success_not_observed" in p["current_blockers"]
    assert not p["current_observation_complete"]


def test_disappearing_blocker_is_not_resolution(prepared):
    modified = list(prepared)
    modified[15] = None
    p = build(inputs(modified, successor(prepared)))["payload"]
    assert p["current_observation_complete"]
    assert p["comparison"]["blocker_delta"]["no_longer_observed"] == [
        "release:payload_comparison_archive_not_supplied"]
    assert not p["historical_blocker_independently_resolved"]
    assert not p["current_release_authorized"]


def test_reversed_observation_order_is_not_authenticated_chronology(ready):
    root, plan, _, pair, previous, current = ready
    p = plan["payload"]
    old = p["previous"]
    new = p["current"]
    _, a = cross._package(previous, old["manifest_sha256"], old["package_sha256"])
    _, b = cross._package(current, new["manifest_sha256"], new["package_sha256"])
    reverse = handoff.capture(root, b, new["dependency_roster_sha256"], a,
                              old["dependency_roster_sha256"], authorized=True)
    reversed_plan = cross.freeze(new, old, reverse["sha256"])
    result = build((root, reversed_plan, reversed_plan["sha256"], reverse, current, previous))["payload"]
    assert result["previous"]["descriptor"] == new
    assert result["current"]["descriptor"] == old
    assert not result["provider_chronology_authenticated"]


@pytest.mark.parametrize("kind", ["same_pr", "same_run", "repository", "repository_id",
                                  "package", "manifest", "plan", "observation", "roster", "source"])
def test_freeze_rejects_ambiguous_distinct_scope(ready, kind):
    p = ready[1]["payload"]
    a, b = copy.deepcopy(p["previous"]), copy.deepcopy(p["current"])
    if kind == "same_pr":
        b["identity"]["pr_number"] = a["identity"]["pr_number"]
    elif kind == "same_run":
        b["identity"]["run_id"] = a["identity"]["run_id"]
    elif kind == "repository":
        b["identity"]["repository"] = "other/repo"
    elif kind == "repository_id":
        b["identity"]["repository_id"] += 1
    elif kind == "source":
        b["source_candidate_commit"] = "a"*40
    else:
        key = {"package": "package_sha256", "manifest": "manifest_sha256",
               "plan": "combined_plan_sha256", "observation": "combined_observation_sha256",
               "roster": "dependency_roster_sha256"}[kind]
        b[key] = a[key]
    with pytest.raises(gate.GateError):
        cross.freeze(a, b, p["handoff_sha256"])


def test_package_without_retained_combined_observation_refused(prepared):
    raw, manifest_pin, package_pin = package(prepared, retained=False)
    with pytest.raises(gate.GateError, match="requires a retained"):
        cross.describe(raw, manifest_pin, package_pin, authorized=True)


@pytest.mark.parametrize("kind", ["auth", "plan_pin", "handoff_pin", "handoff_pr",
                                  "handoff_roster", "handoff_tree", "package_bytes",
                                  "swap_packages", "budget", "descriptor"])
def test_invalid_preflight_refused_before_any_native_git_access(ready, monkeypatch, kind):
    root, plan, pin, pair, old, new = ready
    allowed = True
    if kind == "auth":
        allowed = 1
    elif kind == "plan_pin":
        pin = "f"*64
    elif kind == "handoff_pin":
        pair = gate.seal(handoff.SCHEMA, dict(pair["payload"], requirements_closed=True))
    elif kind in ("handoff_pr", "handoff_roster", "handoff_tree"):
        payload = copy.deepcopy(pair["payload"])
        if kind == "handoff_pr":
            payload["current"]["pr"] = 999
        elif kind == "handoff_roster":
            payload["current"]["roster_sha256"] = "f"*64
        else:
            payload["current"]["candidate_commit"] = "f"*40
        pair = gate.seal(handoff.SCHEMA, payload)
        p = plan["payload"]
        plan = cross.freeze(p["previous"], p["current"], pair["sha256"])
        pin = plan["sha256"]
    elif kind == "package_bytes":
        new += b"x"
    elif kind == "swap_packages":
        old, new = new, old
    elif kind == "budget":
        monkeypatch.setattr(cross, "MAX_PAIR_BYTES", 1)
    else:
        p = copy.deepcopy(plan["payload"])
        p["current"]["combined_observation_sha256"] = "f"*64
        plan = cross.freeze(p["previous"], p["current"], p["handoff_sha256"])
        pin = plan["sha256"]
    def unexpected(*a, **k):
        pytest.fail("invalid inputs reached native replay")
    monkeypatch.setattr(handoff, "verify", unexpected)
    monkeypatch.setattr(bundle, "replay", unexpected)
    with pytest.raises(gate.GateError):
        cross.capture(root, plan, pin, pair, old, new, authorized=allowed)


def test_source_handoff_resealed_delta_requires_native_replay(ready):
    root, plan, _, pair, previous, current = ready
    p = copy.deepcopy(pair["payload"])
    p["candidate_delta"]["changed_path_count"] = 1
    pair = gate.seal(handoff.SCHEMA, p)
    plan = cross.freeze(plan["payload"]["previous"], plan["payload"]["current"], pair["sha256"])
    with pytest.raises(gate.GateError, match="does not reproduce"):
        cross.capture(root, plan, plan["sha256"], pair, previous, current, authorized=True)


def test_source_audit_mismatch_cannot_be_substituted_after_replay(ready, monkeypatch):
    original = continuity._snapshot
    def changed(*a):
        value = original(*a)
        value["checkout_binding"]["checkout_complete_tree_sha256"] = "f"*64
        return value
    monkeypatch.setattr(continuity, "_snapshot", changed)
    with pytest.raises(gate.GateError, match="tested tree differs"):
        build(ready)


@pytest.mark.parametrize("edit", [
    lambda p: p.update(current_observation_complete=False),
    lambda p: p.update(current_release_authorized=True),
    lambda p: p.update(historical_ci_transferred=True),
    lambda p: p["comparison"].update(same_checkout_tree=False),
    lambda p: p["comparison"]["job_changes"].pop(),
    lambda p: p["current"].update(native_replay_sha256="f"*64),
    lambda p: p["current"].update(source_audit_sha256="f"*64),
])
def test_resealed_report_never_replaces_native_reproduction(ready, edit):
    value = build(ready)
    p = copy.deepcopy(value["payload"])
    edit(p)
    forged = gate.seal(cross.REPORT, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        cross.verify(forged, forged["sha256"], *ready, authorized=True)
    with pytest.raises(gate.GateError):
        cross.verify(forged, value["sha256"], *ready, authorized=True)


def test_same_pr_continuity_contract_not_weakened(ready):
    root, plan, _, _, old, new = ready
    values = []
    for key, raw in (("previous", old), ("current", new)):
        p = plan["payload"][key]
        report = bundle.replay(root, raw, p["manifest_sha256"], authorized=True,
                               expected_package_sha256=p["package_sha256"])
        values.append(report["payload"]["native_combined_observation"])
    with pytest.raises(gate.GateError, match="different PRs"):
        continuity.compare(root, values[0], values[0]["sha256"], values[1], values[1]["sha256"])


def test_cli_freeze_capture_verify_with_exclusive_output(ready, tmp_path):
    root, plan, pin, pair, old, new = ready
    a, b = plan["payload"]["previous"], plan["payload"]["current"]
    previous, current = tmp_path / "old.zip", tmp_path / "new.zip"
    previous.write_bytes(old)
    current.write_bytes(new)
    pair_path = tmp_path / "pair.json"
    gate.write_json(pair_path, pair)
    frozen, report, replay = (tmp_path / name for name in ("plan.json", "report.json", "replay.json"))
    common = ["--repository", str(root), "--previous-package", str(previous),
              "--current-package", str(current), "--handoff", str(pair_path)]
    def run(action, target, *extra):
        return subprocess.run([sys.executable, "-m", "tools.issue160_cross_pr_native_acceptance",
                               action, *common, "--output", str(target), *extra],
                              capture_output=True, text=True, check=False)
    pins = ["--previous-manifest-sha256", a["manifest_sha256"],
            "--previous-package-sha256", a["package_sha256"],
            "--current-manifest-sha256", b["manifest_sha256"],
            "--current-package-sha256", b["package_sha256"], "--handoff-sha256", pair["sha256"]]
    assert run("freeze", frozen, *pins).returncode == 2
    assert not frozen.exists()
    assert run("freeze", root / "unsafe.json", *pins, "--confirm-private-custody").returncode == 2
    first = run("freeze", frozen, *pins, "--confirm-private-custody")
    assert first.returncode == 0, first.stderr
    assert first.stdout.strip() == pin
    assert gate.read_json(frozen) == plan
    capture_args = ["--plan", str(frozen), "--plan-sha256", pin, "--confirm-private-custody"]
    second = run("capture", report, *capture_args)
    assert second.returncode == 0, second.stderr
    assert run("capture", report, *capture_args).returncode == 2
    assert run("capture", replay, *capture_args, *pins).returncode == 2
    third = run("verify", replay, *capture_args, "--report", str(report),
                "--report-sha256", second.stdout.strip())
    assert third.returncode == 0, third.stderr
    assert replay.read_bytes() == report.read_bytes()
