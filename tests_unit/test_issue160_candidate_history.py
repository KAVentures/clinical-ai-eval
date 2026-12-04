"""Ordered history tests with synthetic pinned source/CI observations."""
import copy

import pytest

from tools import issue160_candidate_history as history
from tools import issue160_candidate_continuity as continuity
from tools import issue160_combined_candidate_evidence as combined
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_combined_candidate_evidence import prepared, observe, reseal
from tests_unit.test_issue160_citation_traceability import graph, git


def scope(value):
    identity = value["payload"]["identity"]
    return {key: identity[key] for key in ("repository", "repository_id", "pr_number")}


def freeze(values):
    return history.freeze(scope(values[0]), [v["sha256"] for v in values])


def run(root, values):
    plan = freeze(values)
    return history.capture(root, plan, plan["sha256"], values)


@pytest.fixture
def observations(prepared):
    good = observe(prepared)
    modified = list(prepared)
    modified[13:] = [None, None, None]
    missing = observe(modified)
    return prepared[0], good, missing


def test_single_observation_retains_exact_pin(observations):
    root, good, _ = observations
    plan = freeze([good])
    value = history.capture(root, plan, plan["sha256"], [good])
    p = value["payload"]
    assert p["observation_count"] == 1
    assert p["transitions"] == []
    assert p["latest"]["report_sha256"] == good["sha256"]
    assert p["latest_observation_complete"]
    assert p["workflow_attempt_inventory"]["unique_attempt_count"] == 1
    assert p["workflow_attempt_inventory"]["attempts"][0]["observation_positions"] == [1]
    assert p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in history.FLAGS)
    assert history.verify(value, value["sha256"], root, plan, plan["sha256"], [good]) == value


def test_complete_then_missing_remains_incomplete(observations):
    root, good, missing = observations
    value = run(root, [good, missing])
    p = value["payload"]
    assert [row["observed_complete"] for row in p["observations"]] == [True, False]
    assert p["latest_observation_complete"] is False
    assert p["historical_success_carried_forward"] is False
    assert p["workflow_attempt_inventory"]["unique_attempt_count"] == 1
    assert p["workflow_attempt_inventory"]["attempts"][0]["observation_positions"] == [1, 2]
    transition = p["transitions"][0]
    assert transition["same_checkout_tree"]
    assert transition["same_workflow_attempt"]
    assert len(transition["blocker_delta"]["newly_observed"]) == 3
    assert transition["blocker_delta"]["no_longer_observed"] == []
    assert all(row["currently_observed"] for row in p["blocker_history"])
    assert all(row["first_observed_position"] == 2 for row in p["blocker_history"])
    assert all(row["latest_value"] is None for row in p["archive_report_history"])
    assert all(len(row["changes"]) == 2 for row in p["archive_report_history"])


def test_missing_then_complete_is_not_independent_resolution(observations):
    root, good, missing = observations
    p = run(root, [missing, good])["payload"]
    assert p["latest_observation_complete"]
    assert len(p["blocker_history"]) == 3
    assert all(not row["currently_observed"] for row in p["blocker_history"])
    assert all(not row["independently_resolved"] for row in p["blocker_history"])
    assert len(p["transitions"][0]["blocker_delta"]["no_longer_observed"]) == 3
    assert p["independent_review_required"]
    assert p["closed_requirement_count"] == 0


def test_retained_prefix_extension(observations):
    root, good, missing = observations
    original = freeze([good])
    prior = history.capture(root, original, original["sha256"], [good])
    extended = freeze([good, missing])
    inputs = (root, prior, prior["sha256"], original, original["sha256"],
              extended, extended["sha256"], [good, missing])
    report = history.extend(*inputs)
    p = report["payload"]
    assert p["preserved_prefix_count"] == 1
    assert p["appended_count"] == 1
    assert p["prior_history_sha256"] == prior["sha256"]
    assert p["current_history"] == run(root, [good, missing])
    assert not p["latest_observation_complete"]
    assert history.verify_extension(report, report["sha256"], *inputs) == report


def test_extension_rejects_replaced_prefix_before_git_access(observations, monkeypatch):
    root, good, missing = observations
    original = freeze([good])
    prior = history.capture(root, original, original["sha256"], [good])
    edited = freeze([missing, good])
    monkeypatch.setattr(continuity, "compare", lambda *a: pytest.fail("Git accessed"))
    with pytest.raises(ValueError, match="changes retained prefix"):
        history.extend(root, prior, prior["sha256"], original, original["sha256"],
                       edited, edited["sha256"], [missing, good])


def test_extension_rejects_same_length(observations):
    root, good, _ = observations
    plan = freeze([good])
    prior = run(root, [good])
    with pytest.raises(ValueError, match="must append"):
        history.extend(root, prior, prior["sha256"], plan, plan["sha256"],
                       plan, plan["sha256"], [good])


def test_extension_replays_prior_not_just_pin(observations):
    root, good, missing = observations
    old, new = freeze([good]), freeze([good, missing])
    prior = run(root, [good])
    forged = reseal(prior, lambda p: p.update(observation_count=9))
    with pytest.raises(ValueError, match="does not reproduce"):
        history.extend(root, forged, forged["sha256"], old, old["sha256"],
                       new, new["sha256"], [good, missing])


@pytest.mark.parametrize("pins", [[], ["a"*64, "a"*64], ["bad"], [True], "a"*64, None])
def test_invalid_frozen_pin_rosters(pins):
    with pytest.raises(ValueError):
        history.freeze({"repository": "example/clinical", "repository_id": 13, "pr_number": 162}, pins)


def test_maximum_observation_count_enforced(monkeypatch):
    monkeypatch.setattr(history, "MAX_OBSERVATIONS", 2)
    with pytest.raises(ValueError, match="bounded"):
        history.freeze({"repository": "example/clinical", "repository_id": 13, "pr_number": 162},
                       ["a"*64, "b"*64, "c"*64])


@pytest.mark.parametrize("bad_scope", [
    {"repository": "bad", "repository_id": 13, "pr_number": 162},
    {"repository": "example/clinical", "repository_id": True, "pr_number": 162},
    {"repository": "example/clinical", "repository_id": 13, "pr_number": 0},
    {"repository": "example/clinical", "repository_id": 13, "pr_number": 162, "extra": True},
])
def test_invalid_scope(bad_scope):
    with pytest.raises(ValueError):
        history.freeze(bad_scope, ["a"*64])


@pytest.mark.parametrize("mode", ["pin", "missing", "extra", "reordered", "wrong_scope", "authority"])
def test_input_preflight_before_git_access(observations, monkeypatch, mode):
    root, good, missing = observations
    values = [good, missing]
    plan = freeze(values)
    pin = plan["sha256"]
    if mode == "pin":
        pin = "f"*64
    elif mode == "missing":
        values.pop()
    elif mode == "extra":
        values.append(good)
    elif mode == "reordered":
        values.reverse()
    elif mode == "wrong_scope":
        values[1] = reseal(missing, lambda p: p["identity"].update(pr_number=999))
        plan = freeze(values)
        pin = plan["sha256"]
    elif mode == "authority":
        values[1] = reseal(missing, lambda p: p.update(merge_authorized=True))
        plan = freeze(values)
        pin = plan["sha256"]
    monkeypatch.setattr(continuity, "compare", lambda *a: pytest.fail("invalid inputs accessed Git"))
    with pytest.raises(ValueError):
        history.capture(root, plan, pin, values)


def test_total_input_limit_before_git_access(observations, monkeypatch):
    root, good, _ = observations
    plan = freeze([good])
    monkeypatch.setattr(history, "MAX_TOTAL_INPUT_BYTES", 1)
    monkeypatch.setattr(continuity, "_snapshot", lambda *a: pytest.fail("oversized input accessed Git"))
    with pytest.raises(ValueError, match="budget"):
        history.capture(root, plan, plan["sha256"], [good])


def test_resealed_history_cannot_promote_authority(observations):
    root, good, _ = observations
    plan = freeze([good])
    value = run(root, [good])
    changed = reseal(value, lambda p: p.update(historical_success_carried_forward=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        history.verify(changed, changed["sha256"], root, plan, plan["sha256"], [good])


def snapshot(run_id, attempt, head="1"):
    return {"identity": {"run_id": run_id, "run_attempt": attempt, "head_sha": head*40,
                         "base_sha": "2"*40, "checkout_sha": "3"*40, "checkout_tree_sha": "4"*40}}


def test_interleaved_attempts_preserve_distinct_denominators():
    p = history._attempts([snapshot(8, 1), snapshot(9, 1), snapshot(8, 2), snapshot(9, 1)])
    assert p["unique_run_count"] == 2
    assert p["unique_attempt_count"] == 3
    assert p["runs"][0]["observation_count"] == 2
    assert p["runs"][0]["first_position"] == 1
    assert p["runs"][0]["last_position"] == 3
    assert p["runs"][0]["last_attempt"] == 2
    assert p["attempts"][-1]["observation_positions"] == [2, 4]


def test_interleaved_run_cannot_hide_attempt_reversal():
    with pytest.raises(ValueError, match="order reversed"):
        history._attempts([snapshot(8, 2), snapshot(9, 1), snapshot(8, 1)])


def test_interleaved_run_cannot_change_checkout_identity():
    with pytest.raises(ValueError, match="checkout changed"):
        history._attempts([snapshot(8, 1), snapshot(9, 1), snapshot(8, 2, head="5")])


def test_blocker_intervals_reappearance_and_absence():
    rows = history._label_history([["a", "b"], ["a"], [], ["a"], ["b"], ["b"]])
    assert rows == [
        {"label": "a", "first_observed_position": 1, "last_observed_position": 4,
         "observation_count": 3, "currently_observed": False,
         "observed_intervals": [{"first_position": 1, "last_position": 2},
                                {"first_position": 4, "last_position": 4}],
         "reappearance_count": 1, "independently_resolved": False},
        {"label": "b", "first_observed_position": 1, "last_observed_position": 6,
         "observation_count": 3, "currently_observed": True,
         "observed_intervals": [{"first_position": 1, "last_position": 1},
                                {"first_position": 5, "last_position": 6}],
         "reappearance_count": 1, "independently_resolved": False},
    ]


def test_numeric_dependency_ids_keep_numeric_order():
    assert [r["label"] for r in history._label_history([[42, 2, 100]])] == [2, 42, 100]


def test_label_budget_enforced(monkeypatch):
    monkeypatch.setattr(history, "MAX_TRACKED_LABELS", 2)
    with pytest.raises(ValueError, match="budget"):
        history._label_history([["a", "b"], ["c"]])


def test_state_series_preserves_none_and_reappearance():
    rows = history._state_series([{"archives": {"a": None}}, {"archives": {"a": "x"}},
                                  {"archives": {"a": "x"}}, {"archives": {"a": None}}], "archives")
    assert rows == [{"name": "a", "changes": [{"position": 1, "value": None},
                     {"position": 2, "value": "x"}, {"position": 4, "value": None}],
                     "latest_value": None}]


def test_changed_state_roster_rejected():
    with pytest.raises(ValueError, match="roster differs"):
        history._state_series([{"jobs": {"a": 1}}, {"jobs": {"b": 1}}], "jobs")


def write_inputs(tmp_path, values):
    root = tmp_path / "observations"
    root.mkdir()
    for i, value in enumerate(values, 1):
        gate.write_json(root / ("observation-%03d.json" % i), value)
    return root


@pytest.mark.parametrize("mode", ["extra", "missing", "symlink", "wrong_order"])
def test_exact_input_directory(observations, tmp_path, mode):
    _, good, missing = observations
    plan = freeze([good, missing])
    root = write_inputs(tmp_path, [good, missing])
    if mode == "extra":
        gate.write_json(root / "extra.json", {})
    elif mode == "missing":
        (root / "observation-002.json").unlink()
    elif mode == "symlink":
        (root / "observation-002.json").unlink()
        (root / "observation-002.json").symlink_to(root / "observation-001.json")
    else:
        first = root / "observation-001.json"
        first.unlink()
        gate.write_json(first, missing)
    with pytest.raises((ValueError, OSError)):
        history.read_observations(root, plan, plan["sha256"])


def test_cli_freeze_capture_verify_and_output_boundary(observations, tmp_path, capsys):
    root, good, missing = observations
    values = [good, missing]
    directory = write_inputs(tmp_path, values)
    scope_path, pins_path, plan_path = [tmp_path / name for name in ("scope.json", "pins.json", "plan.json")]
    gate.write_json(scope_path, scope(good))
    gate.write_json(pins_path, [v["sha256"] for v in values])
    assert history.main(["freeze", "--scope", str(scope_path), "--pins", str(pins_path),
                         "--output", str(plan_path)]) == 0
    plan = gate.read_json(plan_path)
    flags = ["--repository", str(root), "--plan", str(plan_path), "--plan-sha256", plan["sha256"],
             "--observations", str(directory)]
    out = tmp_path / "history.json"
    assert history.main(["capture", *flags, "--output", str(out)]) == 3
    value = gate.read_json(out)
    verified = tmp_path / "verified.json"
    assert history.main(["verify", *flags, "--report", str(out), "--report-sha256", value["sha256"],
                         "--output", str(verified)]) == 3
    assert gate.read_json(verified) == value
    assert history.main(["capture", *flags, "--output", str(out)]) == 2
    assert history.main(["capture", *flags, "--output", str(directory / "forbidden.json")]) == 2
    assert history.main(["capture", *flags, "--output", str(root / "forbidden.json")]) == 2
    assert not (directory / "forbidden.json").exists()
    assert not (root / "forbidden.json").exists()
    assert str(root) not in capsys.readouterr().out
