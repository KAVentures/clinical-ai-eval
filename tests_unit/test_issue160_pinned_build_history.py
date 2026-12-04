"""History comparison uses distinct native runner observations and frozen lock."""
import copy

import pytest

from tools import issue160_cross_runner_build as cross
from tools import issue160_pinned_build_history as history
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_cross_runner_build import ready, capture
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_controlled_application_build import rewrite_metadata


def campaign(args, run):
    root, plan, _, lock, lp, *_ = args
    p = plan["payload"]
    plan = cross.freeze(p["spec"], p["spec_sha256"], lock, lp, p["source_date_epoch"], run, 1)
    changed = list(args)
    changed[1:3] = [plan, plan["sha256"]]
    result = {"plan": plan}
    for side in cross.SIDES:
        result[side] = capture(changed, side, run_id=run)
    result["comparison"] = cross.compare(plan, plan["sha256"], lock, lp, result["first"],
                                        result["first"]["sha256"], result["second"], result["second"]["sha256"],
                                        authorized=True)
    return result


def pins(value):
    return {key: value[key]["sha256"] for key in history.NAMES}


def freeze(ready, previous, current):
    lock, lp = ready[3:5]
    return history.freeze(lock, lp, previous["plan"], pins(previous), current["plan"], pins(current))


def capture_history(ready, previous, current):
    lock, lp = ready[3:5]
    plan = freeze(ready, previous, current)
    return history.capture(plan, plan["sha256"], lock, lp, previous, current, authorized=True)


def test_all_four_cross_run_comparisons(ready):
    previous, current = campaign(ready, 123), campaign(ready, 124)
    value = capture_history(ready, previous, current)
    p = value["payload"]
    assert p["selected_distinct_run_reproduction_observed"]
    assert p["cross_run_pair_count"] == 4
    assert set(p["exact_observation_counts"].values()) == {4}
    assert p["history_blockers"] == []
    assert p["previous"]["run_id"] == 123 and p["current"]["run_id"] == 124
    assert p["previous_within_run_reproduction_observed"] and p["current_within_run_reproduction_observed"]
    assert all(not p[key] for key in history.FLAGS)
    assert p["closed_requirement_count"] == 0
    lock, lp = ready[3:5]
    plan = freeze(ready, previous, current)
    assert history.verify(value, value["sha256"], plan, plan["sha256"], lock, lp, previous, current,
                          authorized=True) == value


def test_within_run_matches_but_cross_run_container_differs(ready):
    previous = campaign(ready, 123)
    for path in ready[-2]:
        rewrite_metadata(path)
    current = campaign(ready, 124)
    p = capture_history(ready, previous, current)["payload"]
    assert p["previous_within_run_reproduction_observed"] and p["current_within_run_reproduction_observed"]
    assert p["exact_observation_counts"]["logical_member_commitments_exact"] == 4
    assert p["exact_observation_counts"]["archive_commitments_exact"] == 0
    assert p["exact_observation_counts"]["selected_zip_metadata_commitments_exact"] == 0
    assert not p["selected_distinct_run_reproduction_observed"]
    assert "cross_run:archive_commitments_exact:not_exact" in p["history_blockers"]


def test_nonmatching_within_run_retained_as_adverse(ready):
    previous = campaign(ready, 123)
    rewrite_metadata(ready[-2][1])
    current = campaign(ready, 124)
    p = capture_history(ready, previous, current)["payload"]
    assert p["previous_within_run_reproduction_observed"]
    assert not p["current_within_run_reproduction_observed"]
    assert p["exact_observation_counts"]["archive_commitments_exact"] == 2
    assert "current_within_run_reproduction_not_observed" in p["history_blockers"]


@pytest.mark.parametrize("kind", ["same_run", "reused_pin", "different_source", "tampered_comparison", "forged_report"])
def test_distinct_independent_campaign_scope_required(ready, kind):
    previous, current = campaign(ready, 123), campaign(ready, 124)
    lock, lp = ready[3:5]
    cp = pins(current)
    if kind == "same_run":
        current = campaign(ready, 123)
        cp = pins(current)
    elif kind == "reused_pin":
        cp["first"] = previous["first"]["sha256"]
    elif kind == "different_source":
        old = current["plan"]["payload"]
        spec = copy.deepcopy(old["spec"])
        spec["historical_artifact_id"] += 1
        current["plan"] = cross.freeze(spec, gate.digest(spec), lock, lp, old["source_date_epoch"], 124, 1)
        cp = pins(current)
    elif kind == "tampered_comparison":
        p = dict(current["comparison"]["payload"], closed_requirement_count=1)
        current["comparison"] = gate.seal(cross.REPORT, p)
        cp = pins(current)
    else:
        p = dict(current["second"]["payload"], runner_identity_independently_authenticated=True)
        current["second"] = gate.seal(cross.RUNNER, p)
        cp = pins(current)
    with pytest.raises(ValueError):
        plan = history.freeze(lock, lp, previous["plan"], pins(previous), current["plan"], cp)
        history.capture(plan, plan["sha256"], lock, lp, previous, current, authorized=True)


def test_cli_exclusive_and_exact_report_replay(ready, tmp_path, capsys):
    previous, current = campaign(ready, 123), campaign(ready, 124)
    lock, lp = ready[3:5]
    dirs = []
    for name, value in (("previous", previous), ("current", current)):
        root = tmp_path / name
        root.mkdir()
        for key in history.NAMES:
            gate.write_json(root / (key + ".json"), value[key])
        dirs.append(root)
        gate.write_json(tmp_path / (name + "-pins.json"), pins(value))
    lock_path = tmp_path / "lock.json"
    gate.write_json(lock_path, lock)
    common = ["--confirm-private-custody", "--lock", str(lock_path), "--lock-sha256", lp,
              "--previous", str(dirs[0]), "--current", str(dirs[1])]
    plan, report, replay = (tmp_path / name for name in ("history-plan.json", "history-report.json", "history-replay.json"))
    assert history.main(["freeze", *common, "--previous-pins", str(tmp_path / "previous-pins.json"),
                         "--current-pins", str(tmp_path / "current-pins.json"), "--output", str(plan)]) == 0
    pp = capsys.readouterr().out.strip()
    flags = [*common, "--plan", str(plan), "--plan-sha256", pp]
    assert history.main(["capture", *flags, "--output", str(report)]) == 0
    rp = capsys.readouterr().out.strip()
    assert history.main(["verify", *flags, "--report", str(report), "--report-sha256", rp,
                         "--output", str(replay)]) == 0
    assert report.read_bytes() == replay.read_bytes()
    assert history.main(["capture", *flags, "--output", str(report)]) == 2
    (dirs[0] / "extra.json").write_text("{}")
    with pytest.raises(ValueError, match="roster differs"):
        history.read_campaign(dirs[0])
