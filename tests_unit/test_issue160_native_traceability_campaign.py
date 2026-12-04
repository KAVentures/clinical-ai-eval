"""Traceability campaign uses the original pinned master map and native Git."""
import copy
import json

import pytest

from tools import issue160_citation_traceability as citation
from tools import issue160_integration_gate as gate
from tools import issue160_native_source_campaign as source
from tools import issue160_native_traceability_campaign as trace
from tests_unit.test_issue160_citation_traceability import baseline
from tests_unit.test_issue160_dependency_branch_audit import graph, git, put, commit
from tests_unit.test_issue160_native_source_campaign import spec
from tests_unit.test_issue160_stack_consolidation import build_target


def inputs(spec, baseline, *, add_anchor=True):
    root, value = spec
    value = copy.deepcopy(value)
    extension = citation.extend(*baseline)
    ext = extension["payload"]
    linked = {ident for row in ext["requirement_map"]["rows"] for ident in row["capabilities"]}
    selected = next(item["path"] for row in ext["capability_spec"]["requirements"] if row["id"] in linked
                    for item in row["artifacts"] if item["kind"] == "implementation")
    if add_anchor:
        put(root, selected, "synthetic source anchor; never imported\n")
        head = commit(root, "add one mapped anchor")
        current = value["candidates"][1]
        target = dict(build_target(root, current["target"]["base_sha"], head),
                      pr_number=current["target"]["pr_number"], head_ref=current["target"]["head_ref"])
        current["target"] = target
        current["roster"]["candidate_commit"] = target["checkout_sha"]
        value["stack"]["target"] = target
    source_plan = source.freeze(value, gate.digest(source.normalize(value)))
    repos = {"170": root, "172": root}
    source_report = source.capture(repos, source_plan, source_plan["sha256"], authorized=True)
    checklist, cp, mapping, mp, capability, sp = baseline
    plan = trace.freeze(source_plan["sha256"], source_report["sha256"], cp, mp, sp)
    return (repos, plan, plan["sha256"], source_plan, (checklist, mapping, capability)), selected


@pytest.fixture
def ready(spec, baseline):
    return inputs(spec, baseline)


def capture(args):
    return trace.capture(*args, authorized=True)


def test_all_frozen_rows_and_capabilities_retained_without_claims(ready, baseline):
    args, selected = ready
    p = capture(args)["payload"]
    a, b = p["previous"], p["current"]
    ext = citation.extend(*baseline)["payload"]
    assert a["requirement_count"] == b["requirement_count"] == 98
    assert a["capability_count"] == b["capability_count"] == ext["extended_capability_count"]
    assert a["mapping_kind_counts"] == b["mapping_kind_counts"] == {"candidate_anchors": 72,
        "external_dependency": 18, "process_gate": 8, "unmapped_gap": 0}
    assert [row["id"] for row in a["requirements"]] == [row["id"] for row in b["requirements"]]
    assert {row["id"] for row in b["capabilities"]} == {row["id"] for row in ext["capability_spec"]["requirements"]}
    assert a["unique_master_selected_anchor_count"] == b["unique_master_selected_anchor_count"]
    assert a["unique_master_selected_anchors_unavailable"] == b["unique_master_selected_anchors_unavailable"] + 1
    assert p["comparison"]["selected_master_candidate_delta_count"] == 1
    assert p["comparison"]["complete_candidate_delta_count"] == 5
    assert p["comparison"]["candidate_delta_outside_selected_master_anchors_count"] == 4
    assert p["comparison"]["candidate_selected_source_change_counts"]["added"] == 1
    assert p["comparison"]["open_requirement_count"] == 98
    assert sum(len(row["requirements"]) for row in p["comparison"]["review_waves"]) == 98
    assert all(not row["requirement_closed"] for row in b["requirements"])
    assert all(not p[key] for key in trace.FLAGS)
    assert selected not in json.dumps(p)
    assert p["closed_requirement_count"] == 0


def test_native_traceability_report_replays_exactly(ready):
    args, _ = ready
    value = capture(args)
    assert trace.verify(value, value["sha256"], *args, authorized=True) == value


def test_only_unselected_changes_still_change_complete_tree(spec, baseline):
    args, _ = inputs(spec, baseline, add_anchor=False)
    p = capture(args)["payload"]["comparison"]
    assert p["complete_tree_changed"]
    assert p["selected_master_candidate_delta_count"] == 0
    assert p["complete_candidate_delta_count"] == p["candidate_delta_outside_selected_master_anchors_count"] == 4
    assert p["all_source_review_still_required"]


@pytest.mark.parametrize("index", [0, 2, 3, 4])
def test_wrong_frozen_baseline_or_source_plan_refused_before_git(ready, monkeypatch, index):
    args, _ = ready
    args = list(args)
    p = args[1]["payload"]
    pins = [p[field] for field in trace.PIN_FIELDS]
    pins[index] = "f"*64
    args[1] = trace.freeze(*pins)
    args[2] = args[1]["sha256"]
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("invalid inputs accessed Git"))
    with pytest.raises(gate.GateError):
        capture(args)


def test_wrong_retained_native_campaign_pin_refused(ready):
    args, _ = ready
    args = list(args)
    pins = [args[1]["payload"][field] for field in trace.PIN_FIELDS]
    pins[1] = "f"*64
    args[1] = trace.freeze(*pins)
    args[2] = args[1]["sha256"]
    with pytest.raises(gate.GateError, match="native source campaign pin differs"):
        capture(args)


def test_resealed_report_does_not_close_requirement(ready):
    args, _ = ready
    result = capture(args)
    forged = gate.seal(trace.REPORT, dict(result["payload"], all_requirements_implemented=True))
    with pytest.raises(gate.GateError, match="does not reproduce"):
        trace.verify(forged, forged["sha256"], *args, authorized=True)


def test_cli_freeze_and_capture(ready, tmp_path, capsys):
    args, _ = ready
    repos, plan, pin, source_plan, documents = args
    paths = {}
    for key, value in zip(("source-plan", "checklist", "mapping", "capability-spec"), (source_plan, *documents)):
        path = tmp_path / (key + ".json")
        gate.write_json(path, value)
        paths[key] = str(path)
    frozen, report, replay = (tmp_path / name for name in ("plan.json", "report.json", "replay.json"))
    flags = ["freeze", "--output", str(frozen), "--confirm-private-custody"]
    for field in trace.PIN_FIELDS:
        flags.extend(("--" + field.replace("_", "-"), plan["payload"][field]))
    assert trace.main(flags) == 0
    assert capsys.readouterr().out.strip() == pin
    flags = ["--plan", str(frozen), "--plan-sha256", pin, "--previous-repository", str(repos["170"]),
             "--current-repository", str(repos["172"]), "--confirm-private-custody"]
    for key, path in paths.items():
        flags.extend(("--" + key, path))
    assert trace.main(["capture", *flags, "--output", str(report)]) == 0
    rp = capsys.readouterr().out.strip()
    assert trace.main(["verify", *flags, "--report", str(report), "--report-sha256", rp,
                       "--output", str(replay)]) == 0
    assert report.read_bytes() == replay.read_bytes()
