"""Exact cross-PR provider scope joins, not provider authentication."""
import copy
import subprocess
import sys

import pytest

from tools import issue160_cross_pr_native_acceptance as native
from tools import issue160_cross_pr_provider_review as review
from tools import issue160_integration_gate as gate
from tools import issue160_provider_roster as provider
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_cross_pr_native_acceptance import successor, inputs, build
from tests_unit.test_issue160_provider_roster import raw, snapshot, update_all


def provider_inputs(value, *, extra=(), edit=None, shared=None):
    roster, rp = value[3:5]
    identity = value[1]["payload"]["identity"]
    repo = {"id": identity["repository_id"], "full_name": identity["repository"]}
    if shared is None:
        items = [raw(row["number"], row["base_commit"], row["head_commit"],
                     title=row["title"], draft=row["draft"], base_ref=row["base_ref"])
                 for row in roster["branches"]]
        candidate = raw(identity["pr_number"], identity["base_sha"], identity["head_sha"])
        candidate["merge_commit_sha"] = identity["checkout_sha"]
        items.append(candidate)
        items.extend(copy.deepcopy(extra))
        for row in items:
            for side in ("base", "head"):
                row[side]["repo"] = dict(repo)
        items.sort(key=lambda row: row["number"])
        exported = {"schema": provider.EXPORT, "repository": repo,
                    "before": snapshot(items, identity["base_sha"]),
                    "after": snapshot(items, identity["base_sha"]), "details": copy.deepcopy(items)}
    else:
        exported = copy.deepcopy(shared)
    if edit:
        edit(exported)
    plan = provider.freeze(roster, rp, identity)
    ep = provider.export_pin(exported)
    observed = provider.assess(plan, plan["sha256"], roster, rp, exported, ep)
    pins = dict(zip(review.PIN_FIELDS, (plan["sha256"], observed["sha256"], ep)))
    return (plan, observed, exported), pins


def review_inputs(previous, current, *, left_kwargs=None, right_kwargs=None):
    ready = inputs(previous, current)
    root, plan, plan_pin, handoff, old, new = ready
    accepted = build(ready)
    left, lp = provider_inputs(previous, **(left_kwargs or {}))
    right, rp = provider_inputs(current, **(right_kwargs or {}))
    frozen = review.freeze(plan_pin, accepted["sha256"], lp, rp)
    return root, frozen, frozen["sha256"], plan, accepted, handoff, old, new, left, right


@pytest.fixture
def ready(prepared):
    return review_inputs(prepared, successor(prepared))


def capture(ready):
    return review.capture(*ready, authorized=True)


def subjects(value):
    return {row["number"]: row for row in value["payload"]["pr_subjects"]}


def test_complete_native_and_provider_comparison(ready):
    result = capture(ready)
    p = result["payload"]
    a, b = p["previous"], p["current"]
    assert a["identity"]["pr_number"] != b["identity"]["pr_number"]
    assert p["native_acceptance_reproduced"] and p["both_provider_observations_reproduced"]
    assert p["cross_export_pr_id_mapping_consistent"]
    assert p["no_reported_current_combined_or_provider_blockers"]
    assert p["current_blocker_count"] == 0
    assert a["combined_observation_complete"] and b["combined_observation_complete"]
    assert a["declared_provider_scope_metadata_matches_export"]
    assert b["declared_provider_scope_metadata_matches_export"]
    assert p["distinct_pr_count"] == 4
    rows = subjects(result)
    old = rows[a["identity"]["pr_number"]]
    new = rows[b["identity"]["pr_number"]]
    assert (old["previous_role"], old["current_role"]) == ("candidate", "not_observed")
    assert (new["previous_role"], new["current_role"]) == ("not_observed", "candidate")
    assert all(row["independent_review_required"] and not row["historical_obligation_resolved"]
               for row in rows.values())
    assert sum(row["count"] for row in p["role_transitions"]) == p["distinct_pr_count"]
    assert all(not p[key] for key in review.FLAGS)
    assert p["closed_requirement_count"] == 0
    assert review.verify(result, result["sha256"], *ready, authorized=True) == result
    assert git(ready[0], "status", "--porcelain") == ""


def test_old_candidate_observed_as_unclassified_not_automatically_relevant(prepared):
    current = successor(prepared)
    ident = prepared[1]["payload"]["identity"]
    prior = raw(ident["pr_number"], ident["base_sha"], ident["head_sha"])
    prior["merge_commit_sha"] = ident["checkout_sha"]
    value = capture(review_inputs(prepared, current, right_kwargs={"extra": [prior]}))
    p = value["payload"]
    row = subjects(value)[ident["pr_number"]]
    assert row["previous_role"] == "candidate" and row["current_role"] == "unclassified_open"
    assert row["current_unclassified_open_pr"]
    assert not row["historical_obligation_resolved"]
    assert p["current"]["combined_observation_complete"]
    assert not p["no_reported_current_combined_or_provider_blockers"]
    assert p["current"]["unclassified_open_pr_numbers"] == [ident["pr_number"]]
    assert p["current"]["observed_blockers"] == [
        {"origin": "provider_metadata", "label": "unclassified_open_pr:" + str(ident["pr_number"])}]
    assert p["current"]["refreshed_roster_proposal"]["independently_approved"] is False


def test_provider_drift_does_not_replace_native_frozen_source(prepared):
    current = successor(prepared)
    n = current[3]["branches"][0]["number"]
    def moved(export):
        for slot in ("before", "after"):
            next(row for row in export[slot]["pages"][0]["items"] if row["number"] == n)["head"]["sha"] = "9"*40
        next(row for row in export["details"] if row["number"] == n)["head"]["sha"] = "9"*40
    value = capture(review_inputs(prepared, current, right_kwargs={"edit": moved}))
    p = value["payload"]
    row = subjects(value)[n]
    assert row["previous_role"] == row["current_role"] == "declared_dependency"
    assert row["frozen_dependency_fields_changed_if_both_declared"] == []
    assert row["metadata_changes"]["detail"]["changed_fields_if_both_available"] == ["head"]
    assert not row["current"]["exact_scope_metadata_observed"]
    assert row["current"]["frozen_dependency"]["head_commit"] != "9"*40
    assert row["current"]["observation"]["detail"]["head"]["sha"] == "9"*40
    assert p["current"]["combined_observation_complete"]
    assert not p["no_reported_current_combined_or_provider_blockers"]
    assert any("frozen_field_changed:head_commit" in r["label"] for r in p["current"]["observed_blockers"])


def test_same_export_can_support_distinct_scope_projections(prepared):
    current = successor(prepared)
    ident = current[1]["payload"]["identity"]
    other = raw(ident["pr_number"], ident["base_sha"], ident["head_sha"])
    other["merge_commit_sha"] = ident["checkout_sha"]
    left, lp = provider_inputs(prepared, extra=[other])
    right, rp = provider_inputs(current, shared=left[2])
    assert lp["export_sha256"] == rp["export_sha256"]
    root, plan, pin, handoff, old, new = inputs(prepared, current)
    native_value = build((root, plan, pin, handoff, old, new))
    frozen = review.freeze(pin, native_value["sha256"], lp, rp)
    p = capture((root, frozen, frozen["sha256"], plan, native_value, handoff,
                 old, new, left, right))["payload"]
    assert p["previous"]["provider_export_sha256"] == p["current"]["provider_export_sha256"]
    assert p["previous"]["provider_observation_sha256"] != p["current"]["provider_observation_sha256"]
    assert not p["no_reported_current_combined_or_provider_blockers"]
    assert not p["historical_provider_scope_transferred"]


def test_current_native_missing_archive_not_overridden_by_exact_provider(prepared):
    p = capture(review_inputs(prepared, successor(prepared, missing_archives=True)))["payload"]
    assert p["current"]["declared_provider_scope_metadata_matches_export"]
    assert not p["current"]["combined_observation_complete"]
    assert {row["origin"] for row in p["current"]["observed_blockers"]} == {"combined"}
    assert p["current_blocker_count"] == 3


def test_provider_id_conflict_across_individually_consistent_exports_refused(prepared, monkeypatch):
    current = successor(prepared)
    n = current[3]["branches"][0]["number"]
    ready = review_inputs(prepared, current, right_kwargs={
        "edit": lambda export: update_all(export, n, id=900000)})
    def unexpected(*a, **k):
        pytest.fail("inconsistent cross-export PR identity reached native replay")
    monkeypatch.setattr(native, "_capture_preflight", unexpected)
    with pytest.raises(gate.GateError, match="PR number changed provider ID"):
        capture(ready)


def test_provider_id_reused_for_another_pr_refused(prepared, monkeypatch):
    current = successor(prepared)
    old_n = prepared[1]["payload"]["identity"]["pr_number"]
    new_n = current[1]["payload"]["identity"]["pr_number"]
    ready = review_inputs(prepared, current, right_kwargs={
        "edit": lambda export: update_all(export, new_n, id=old_n + 50000)})
    monkeypatch.setattr(native, "_capture_preflight",
                        lambda *a, **k: pytest.fail("conflicting IDs reached native replay"))
    with pytest.raises(gate.GateError, match="provider ID reused"):
        capture(ready)


@pytest.mark.parametrize("kind", ["authority", "plan_pin", "native_pin", "provider_plan",
                                  "provider_report", "provider_export", "swap_provider", "budget"])
def test_invalid_preflight_never_reaches_native_replay(ready, monkeypatch, kind):
    args = list(ready)
    allowed = True
    if kind == "authority":
        allowed = 1
    elif kind == "plan_pin":
        args[2] = "f"*64
    elif kind == "native_pin":
        args[4] = gate.seal(native.REPORT, dict(args[4]["payload"], current_release_authorized=True))
    elif kind == "swap_provider":
        args[8], args[9] = args[9], args[8]
    elif kind == "budget":
        monkeypatch.setattr(review, "MAX_PROVIDER_BYTES", 1)
    else:
        p = copy.deepcopy(args[1]["payload"])
        field = {"provider_plan": "plan_sha256", "provider_report": "observation_sha256",
                 "provider_export": "export_sha256"}[kind]
        p["current_provider"][field] = "f"*64
        args[1] = review.freeze(p["native_plan_sha256"], p["native_acceptance_sha256"],
                                p["previous_provider"], p["current_provider"])
        args[2] = args[1]["sha256"]
    monkeypatch.setattr(native, "_capture_preflight",
                        lambda *a, **k: pytest.fail("invalid inputs reached native replay"))
    with pytest.raises(gate.GateError):
        review.capture(*args, authorized=allowed)


def test_resealed_provider_observation_never_replaces_actual_replay(ready, monkeypatch):
    args = list(ready)
    plan, old_report, export = args[9]
    payload = dict(old_report["payload"], blockers=["fabricated"])
    bad = gate.seal(provider.REPORT, payload)
    args[9] = (plan, bad, export)
    p = args[1]["payload"]
    rp = dict(p["current_provider"], observation_sha256=bad["sha256"])
    args[1] = review.freeze(p["native_plan_sha256"], p["native_acceptance_sha256"],
                            p["previous_provider"], rp)
    args[2] = args[1]["sha256"]
    monkeypatch.setattr(native, "_capture_preflight",
                        lambda *a, **k: pytest.fail("forged provider reached native replay"))
    with pytest.raises(gate.GateError, match="does not reproduce"):
        capture(args)


@pytest.mark.parametrize("mutation", [
    lambda p: p.update(current_blocker_count=1),
    lambda p: p.update(current_provider_scope_independently_approved=True),
    lambda p: p.update(historical_review_obligation_closed=True),
    lambda p: p["pr_subjects"].pop(),
    lambda p: p["role_transitions"][0].update(count=999),
    lambda p: p["current"].update(provider_export_sha256="f"*64),
])
def test_resealed_comparison_does_not_replace_native_and_provider_replay(ready, mutation):
    value = capture(ready)
    p = copy.deepcopy(value["payload"])
    mutation(p)
    bad = gate.seal(review.REPORT, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        review.verify(bad, bad["sha256"], *ready, authorized=True)


def test_cli_freeze_capture_and_verify_private_output(ready, tmp_path):
    root, plan, pin, native_plan, accepted, pair, old, new, left, right = ready
    docs = {"native-plan": native_plan, "native-acceptance": accepted, "handoff": pair}
    for side, triple in (("previous", left), ("current", right)):
        for member, value in zip(("plan", "observation", "export"), triple):
            docs[side + "-provider-" + member] = value
    common = ["--repository", str(root)]
    for name, value in docs.items():
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        common.extend(("--" + name, str(path)))
    for name, data in (("previous-package", old), ("current-package", new)):
        path = tmp_path / (name + ".zip")
        path.write_bytes(data)
        common.extend(("--" + name, str(path)))
    p = plan["payload"]
    pins = ["--native-plan-sha256", p["native_plan_sha256"],
            "--native-acceptance-sha256", p["native_acceptance_sha256"]]
    for side in ("previous", "current"):
        for member in ("plan", "observation", "export"):
            pins.extend(("--" + side + "-provider-" + member + "-sha256",
                         p[side + "_provider"][member + "_sha256"]))
    frozen, report, replay = (tmp_path / name for name in ("plan.json", "report.json", "replay.json"))
    def run(action, target, *extra):
        return subprocess.run([sys.executable, "-m", "tools.issue160_cross_pr_provider_review",
                               action, *common, "--output", str(target), *extra],
                              capture_output=True, text=True, check=False)
    assert run("freeze", frozen, *pins).returncode == 2
    assert not frozen.exists()
    first = run("freeze", frozen, *pins, "--confirm-private-custody")
    assert first.returncode == 0, first.stderr
    assert gate.read_json(frozen) == plan
    capture_args = ["--plan", str(frozen), "--plan-sha256", pin, "--confirm-private-custody"]
    second = run("capture", report, *capture_args)
    assert second.returncode == 0, second.stderr
    assert run("capture", report, *capture_args).returncode == 2
    third = run("verify", replay, *capture_args, "--report", str(report),
                "--report-sha256", second.stdout.strip())
    assert third.returncode == 0, third.stderr
    assert replay.read_bytes() == report.read_bytes()
