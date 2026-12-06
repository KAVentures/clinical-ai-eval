"""Cross-PR supplemental test replay against exact synthetic native packages."""
import copy

import pytest

from tools import issue160_ci_pytest_matrix as tested
from tools import issue160_ci_pytest_transition as transition
from tools import issue160_cross_pr_native_acceptance as native
from tools import issue160_cross_pr_source_handoff as handoff
from tools import issue160_cross_pr_test_assurance as cross
from tools import issue160_integration_gate as gate
from tools import issue160_pytest_event_junit as events
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_cross_pr_native_acceptance import successor
from tests_unit.test_issue160_ci_pytest_matrix import fixture
from tests_unit.test_issue160_pytest_event_integration import fixture as event_fixture


def side(prepared, *, use_event_format=False, **kwargs):
    args = event_fixture(prepared, **kwargs)[0] if use_event_format else fixture(prepared, **kwargs)
    matrix, mp, package_inputs, archives = args
    observation = tested.capture(*args, authorized=True)
    root, package, manifest_pin, package_pin = package_inputs
    desc = native.describe(package, manifest_pin, package_pin, authorized=True)
    supplemental = cross.describe(observation, observation["sha256"], matrix, mp, archives,
                                  authorized=True)
    return desc, supplemental, package, (observation, matrix, archives), args


def inputs(previous, current, *, left_kwargs=None, right_kwargs=None):
    a, sa, ap, at, _ = side(previous, **(left_kwargs or {}))
    b, sb, bp, bt, _ = side(current, **(right_kwargs or {}))
    root = previous[0]
    value = handoff.capture(root, previous[3], previous[4], current[3], current[4], authorized=True)
    plan = native.freeze(a, b, value["sha256"])
    acceptance = native.capture(root, plan, plan["sha256"], value, ap, bp, authorized=True)
    frozen = cross.freeze(plan["sha256"], acceptance["sha256"], sa, sb)
    return root, frozen, frozen["sha256"], plan, acceptance, value, ap, bp, at, bt


@pytest.fixture
def ready(prepared):
    return inputs(prepared, successor(prepared))


def capture(args):
    return cross.capture(*args, authorized=True)


def envs(value):
    return {row["python_version"]: row for row in value["payload"]["test_projection"]["payload"]["environment_changes"]}


def test_complete_cross_pr_assurance_replays_both_native_and_supplemental(ready):
    value = capture(ready)
    p = value["payload"]
    assert p["native_acceptance_reproduced"] and p["both_native_test_observations_replayed"]
    assert p["current_native_observation_complete"] and p["current_supplemental_observation_complete"]
    assert not p["previous_supplemental_blockers"] and not p["current_supplemental_blockers"]
    assert p["previous_identity"]["pr_number"] != p["current_identity"]["pr_number"]
    assert p["previous_identity"]["run_id"] != p["current_identity"]["run_id"]
    assert p["test_projection_sha256"] == p["test_projection"]["sha256"]
    assert p["test_projection"]["schema"] == "issue160-cross-pr-pytest-projection/1"
    t = p["test_projection"]["payload"]
    assert t["same_checkout_tree"] and t["same_checkout_commit"]
    assert not t["same_workflow_attempt"]
    assert t["same_checklist"] and t["same_requirement_mapping"] and t["same_capability_spec"]
    assert all(row["observation_state"] == "same_reported_counts" for row in envs(value).values())
    assert all(row["same_reported_denominator"] for row in envs(value).values())
    assert p["independent_review_required"] and p["closed_requirement_count"] == 0
    assert all(not p[key] for key in cross.FLAGS)
    assert cross.verify(value, value["sha256"], *ready, authorized=True) == value
    assert git(ready[0], "status", "--porcelain") == ""


def test_missing_current_receipts_distinct_from_zero_cases(prepared):
    args = inputs(prepared, successor(prepared),
                  right_kwargs={"versions": ("3.9", "3.11"), "supplied": ("3.9",)})
    value = capture(args)
    p = value["payload"]
    assert p["current_native_observation_complete"]
    assert not p["current_supplemental_observation_complete"]
    assert p["current_supplemental_blockers"] == [
        "pytest_receipt_unavailable:3.11", "pytest_receipt_unavailable:3.12"]
    rows = envs(value)
    for version, state in (("3.11", "archive_not_supplied"), ("3.12", "not_observed")):
        row = rows[version]
        assert row["current_receipt_state"] == state
        assert row["current_counts"] is None
        assert row["current_reported_case_count"] is None
        assert row["reported_count_delta"] is None
        assert row["observation_state"] == "no_longer_available"
    assert not p["historical_test_evidence_transferred"]


def test_current_failure_not_obscured_by_previous_success(prepared):
    value = capture(inputs(prepared, successor(prepared), right_kwargs={"failure": "3.9"}))
    p = value["payload"]
    row = envs(value)["3.9"]
    assert row["current_job_conclusion"] == "failure"
    assert row["reported_count_delta"]["failed"] == 1
    assert row["previous_counts"]["failed"] == 0
    assert not p["current_native_observation_complete"]
    assert not p["current_supplemental_observation_complete"]
    assert p["current_supplemental_blockers"] == ["pytest_job_not_successful:3.9"]
    assert p["current_native_blockers"]
    assert not p["historical_test_failure_resolved"]


def test_disappearing_failure_is_not_resolved_by_new_candidate(prepared):
    value = capture(inputs(prepared, successor(prepared), left_kwargs={"failure": "3.9"}))
    p = value["payload"]
    row = envs(value)["3.9"]
    assert row["reported_count_delta"]["failed"] == -1
    assert p["current_native_observation_complete"] and p["current_supplemental_observation_complete"]
    assert p["previous_supplemental_blockers"] == ["pytest_job_not_successful:3.9"]
    assert not p["historical_test_failure_resolved"]
    assert not row["previous_failure_resolved"]


def test_distinct_source_tree_keeps_selected_test_scope_separate(prepared):
    value = capture(inputs(prepared, successor(prepared, changed_head=True)))
    t = value["payload"]["test_projection"]["payload"]
    assert not t["same_checkout_tree"]
    assert t["head_relation"] == "descendant"
    assert all(not row["historical_test_success_carried_forward"] for row in t["selected_test_path_changes"])
    assert sum(t["selected_test_source_state_counts"].values()) == t["selected_test_path_count"]
    assert all(sum(row["path_observation_state_counts"].values()) == t["selected_test_path_count"]
               for row in t["selected_path_environment_state_counts"])


def test_same_pr_public_transition_contract_unchanged(ready):
    root, _, _, native_plan, _, _, ap, bp, at, bt = ready
    def transition_inputs(side, raw, desc):
        obs, matrix, archives = side
        return obs, obs["sha256"], (matrix, matrix["sha256"],
                                    (root, raw, desc["manifest_sha256"], desc["package_sha256"]), archives)
    a, b = [native_plan["payload"][key] for key in ("previous", "current")]
    with pytest.raises(gate.GateError, match="different PRs"):
        transition.capture(root, *transition_inputs(at, ap, a), *transition_inputs(bt, bp, b),
                           authorized=True)
    # The outer public transition verifier cannot accept the cross-PR projection schema.
    result = capture(ready)["payload"]["test_projection"]
    with pytest.raises(gate.GateError, match="unsupported"):
        transition.verify(result, result["sha256"], authorized=True)


@pytest.mark.parametrize("kind", ["authority", "plan_pin", "acceptance_pin", "wrong_matrix_pin",
                                  "wrong_observation_pin", "archive_changed", "archive_missing",
                                  "swapped_sides", "archive_unknown", "package_swapped"])
def test_invalid_preflight_refused_before_native_git_replay(ready, monkeypatch, kind):
    args = list(ready)
    allowed = True
    if kind == "authority":
        allowed = 1
    elif kind == "plan_pin":
        args[2] = "f"*64
    elif kind == "acceptance_pin":
        args[4] = gate.seal(native.REPORT, dict(args[4]["payload"], current_release_authorized=True))
    elif kind in ("wrong_matrix_pin", "wrong_observation_pin"):
        p = copy.deepcopy(args[1]["payload"])
        field = "matrix_sha256" if kind == "wrong_matrix_pin" else "observation_sha256"
        p["current"][field] = "f"*64
        args[1] = cross.freeze(p["native_plan_sha256"], p["native_acceptance_sha256"],
                               p["previous"], p["current"])
        args[2] = args[1]["sha256"]
    elif kind in ("archive_changed", "archive_missing", "archive_unknown"):
        obs, matrix, archives = args[9]
        archives = dict(archives)
        if kind == "archive_changed":
            archives["3.9"] += b"x"
        elif kind == "archive_missing":
            del archives["3.9"]
        else:
            archives["3.13"] = archives["3.9"]
        args[9] = (obs, matrix, archives)
    elif kind == "swapped_sides":
        args[8], args[9] = args[9], args[8]
    else:
        args[6], args[7] = args[7], args[6]
    monkeypatch.setattr(native, "_capture_preflight",
                        lambda *a, **k: pytest.fail("invalid inputs reached native replay"))
    with pytest.raises(gate.GateError):
        cross.capture(*args, authorized=allowed)


def test_resealed_supplemental_observation_cannot_replace_exact_archive_replay(ready):
    args = list(ready)
    observation, matrix, archives = args[9]
    p = copy.deepcopy(observation["payload"])
    p["supplemental_observation_blockers"] = ["forged"]
    bad = gate.seal(tested.REPORT, p)
    args[9] = (bad, matrix, archives)
    plan = args[1]["payload"]
    desc = cross.describe(bad, bad["sha256"], matrix, matrix["sha256"], archives, authorized=True)
    args[1] = cross.freeze(plan["native_plan_sha256"], plan["native_acceptance_sha256"],
                           plan["previous"], desc)
    args[2] = args[1]["sha256"]
    with pytest.raises(gate.GateError, match="does not reproduce"):
        capture(args)


@pytest.mark.parametrize("kind", ["closure", "historical", "current_complete", "projection", "scope"])
def test_resealed_outer_report_requires_native_replay(ready, kind):
    value = capture(ready)
    p = copy.deepcopy(value["payload"])
    if kind == "closure":
        p["closed_requirement_count"] = 1
    elif kind == "historical":
        p["historical_test_evidence_transferred"] = True
    elif kind == "current_complete":
        p["current_supplemental_observation_complete"] = False
    elif kind == "projection":
        p["test_projection_sha256"] = "f"*64
    else:
        p["current_identity"]["run_id"] += 1
    forged = gate.seal(cross.REPORT, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        cross.verify(forged, forged["sha256"], *ready, authorized=True)


def test_cli_freeze_capture_verify_exact_private_inputs(ready, tmp_path, capsys):
    root, plan, pin, native_plan, accepted, pair, old, new, left, right = ready
    common = ["--repository", str(root)]
    for name, value in (("native-plan", native_plan), ("native-acceptance", accepted), ("handoff", pair)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        common.extend(("--" + name, str(path)))
    for name, data in (("previous-package", old), ("current-package", new)):
        path = tmp_path / (name + ".zip")
        path.write_bytes(data)
        common.extend(("--" + name, str(path)))
    for side, triple in (("previous", left), ("current", right)):
        observation, matrix, archives = triple
        directory = tmp_path / side
        directory.mkdir()
        gate.write_json(directory / "observation.json", observation)
        gate.write_json(directory / "matrix.json", matrix)
        (directory / "archives").mkdir()
        for version, data in archives.items():
            (directory / "archives" / ("pytest-" + version + ".zip")).write_bytes(data)
        common.extend(("--" + side + "-test-directory", str(directory)))
    p = plan["payload"]
    pins = ["--native-plan-sha256", p["native_plan_sha256"],
            "--native-acceptance-sha256", p["native_acceptance_sha256"]]
    for side in ("previous", "current"):
        for member in ("observation", "matrix"):
            pins.extend(("--" + side + "-" + member + "-sha256", p[side][member + "_sha256"]))
    frozen, report, replay = (tmp_path / name for name in ("plan.json", "report.json", "replay.json"))
    def run(action, target, *extra):
        code = cross.main([action, *common, "--output", str(target), *extra])
        output = capsys.readouterr()
        return code, output.out.strip()
    assert run("freeze", frozen, *pins)[0] == 2
    assert not frozen.exists()
    assert run("freeze", tmp_path / "previous" / "unsafe.json", *pins, "--confirm-private-custody")[0] == 2
    assert run("freeze", frozen, *pins, "--confirm-private-custody") == (0, pin)
    assert gate.read_json(frozen) == plan
    capture_args = ["--plan", str(frozen), "--plan-sha256", pin, "--confirm-private-custody"]
    code, report_pin = run("capture", report, *capture_args)
    assert code == 0
    assert run("capture", report, *capture_args)[0] == 2
    assert run("verify", replay, *capture_args, "--report", str(report), "--report-sha256", report_pin) == (0, report_pin)
    assert replay.read_bytes() == report.read_bytes()


def test_mixed_reporting_formats_never_subtract_incomparable_denominators(prepared):
    value = capture(inputs(prepared, successor(prepared),
                           right_kwargs={"use_event_format": True}))
    projection = value["payload"]["test_projection"]
    assert projection["schema"] == "issue160-cross-pr-pytest-projection/2"
    row = envs(value)["3.12"]
    assert row["previous_report_format"] == tested.LEGACY_FORMAT
    assert row["current_report_format"] == events.FORMAT
    assert row["previous_reported_case_count"] == 3
    assert row["current_reported_case_count"] == 6
    assert row["observation_state"] == "different_report_formats"
    assert row["reported_count_delta"] is None
    assert row["reported_case_count_delta"] is None
    assert row["same_reported_denominator"] is None
    assert envs(value)["3.9"]["observation_state"] == "same_reported_counts"
    for path in projection["payload"]["selected_test_path_changes"]:
        obs = path["environment_changes"][2]
        if obs["previous_counts"] is not None and obs["current_counts"] is not None:
            assert obs["observation_state"] == "different_report_formats"
            assert obs["reported_count_delta"] is None


def test_event_to_event_changes_are_descriptive_not_test_identity_pairs(prepared):
    value = capture(inputs(prepared, successor(prepared),
                           left_kwargs={"use_event_format": True, "subtests": 4},
                           right_kwargs={"use_event_format": True, "subtests": 5}))
    row = envs(value)["3.12"]
    assert row["previous_report_format"] == row["current_report_format"] == events.FORMAT
    assert row["observation_state"] == "changed_reported_counts"
    assert row["reported_case_count_delta"] == 1
    assert row["reported_count_delta"]["passed"] == 1
    assert not row["paired_test_identity_established"]
    assert not value["payload"]["test_identity_pairing_established"]


def synthetic_side(root):
    root.mkdir()
    gate.write_json(root / "observation.json", {"synthetic": "observation"})
    gate.write_json(root / "matrix.json", {"synthetic": "matrix"})
    archives = root / "archives"
    archives.mkdir()
    (archives / "pytest-3.9.zip").write_bytes(b"fixture")
    return archives


def test_supplemental_side_retains_nested_archive_roster(tmp_path):
    root = tmp_path / "side"
    synthetic_side(root)
    assert cross._read_side(root) == ({"synthetic": "observation"}, {"synthetic": "matrix"}, {"3.9": b"fixture"})


@pytest.mark.parametrize("kind", ["extra_archive", "replace_archive", "replace_outer_json", "remove_archive"])
def test_supplemental_side_refuses_mutation_between_outer_and_inner_reads(tmp_path, monkeypatch, kind):
    root = tmp_path / "side"
    archives = synthetic_side(root)
    original = gate.read_json
    reads = []

    def interrupted(path):
        value = original(path)
        reads.append(path)
        if len(reads) == 2:
            victim = archives / "pytest-3.9.zip"
            if kind == "extra_archive":
                (archives / "pytest-3.12.zip").write_bytes(b"fixture")
            elif kind == "remove_archive":
                victim.unlink()
            else:
                if kind == "replace_outer_json":
                    victim = root / "observation.json"
                replacement = tmp_path / "replacement"
                replacement.write_bytes(victim.read_bytes())
                replacement.replace(victim)
        return value

    monkeypatch.setattr(gate, "read_json", interrupted)
    with pytest.raises(gate.GateError):
        cross._read_side(root)
    assert len(reads) == 2
