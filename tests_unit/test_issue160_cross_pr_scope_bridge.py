"""Native source/provider/queue scope bridge regression tests."""
import copy

import pytest

from tools import issue160_cross_pr_provider_review as provider
from tools import issue160_cross_pr_review_queue as queue
from tools import issue160_cross_pr_review_worklist as source
from tools import issue160_cross_pr_scope_bridge as bridge
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_cross_pr_changed_test_paths import changed_successor
from tests_unit.test_issue160_cross_pr_native_acceptance import successor
from tests_unit.test_issue160_cross_pr_provider_review import provider_inputs
from tests_unit.test_issue160_cross_pr_review_queue import complete_inputs
from tests_unit.test_issue160_provider_roster import raw


def all_inputs(previous, current, *, left_kwargs=None, right_kwargs=None,
               left_provider=None, right_provider=None):
    q_inputs = complete_inputs(previous, current, left_kwargs=left_kwargs, right_kwargs=right_kwargs)
    root, qp, qpin, np, acceptance, handoff, old, new, *_ = q_inputs
    retained = queue.capture(*q_inputs, authorized=True)
    left, lp = provider_inputs(previous, **(left_provider or {}))
    right, rp = provider_inputs(current, **(right_provider or {}))
    pp = provider.freeze(np["sha256"], acceptance["sha256"], lp, rp)
    pr = provider.capture(root, pp, pp["sha256"], np, acceptance, handoff,
                          old, new, left, right, authorized=True)
    sw = source.capture(handoff, handoff["sha256"], root, previous[3], previous[4],
                        current[3], current[4], authorized=True)
    plan = bridge.freeze(qpin, retained["sha256"], pp["sha256"], pr["sha256"], sw["sha256"])
    return plan, plan["sha256"], q_inputs, retained, pp, pr, sw, left, right


@pytest.fixture
def ready(prepared):
    current, edited, removed = changed_successor(prepared)
    return all_inputs(prepared, current)


def project(args):
    return bridge._project(args[1], args[3], args[5], args[6])


def subjects(value, group):
    return [row for row in value["payload"]["subjects"] if row["group"] == group]


def test_full_native_bridge_exact_independent_obligations(ready):
    value = bridge.capture(*ready, authorized=True)
    p = value["payload"]
    q, pr, sw = (ready[i]["payload"] for i in (3, 5, 6))
    assert value == project(ready)
    assert p["native_queue_reproduced"] and p["native_provider_review_reproduced"]
    assert p["native_source_worklist_reproduced"]
    assert p["queue_task_count"] == q["task_count"]
    assert p["subject_group_counts"]["provider_subject"] == pr["distinct_pr_count"]
    assert p["subject_group_counts"]["source_branch"] == sw["branch_count"]
    assert p["scoped_proposal_reference_count"] == sw["proposal_union_path_reference_count"]
    assert p["unique_candidate_changed_path_count"] == sw["candidate_delta_count"] == 5
    assert p["subject_count"] == len(p["subjects"]) == sum(p["subject_group_counts"].values())
    assert p["unique_proposal_path_count"] <= p["scoped_proposal_reference_count"]
    assert p["unique_proposal_paths_with_queue_navigation_count"] <= p["unique_proposal_path_count"]
    assert p["closed_requirement_count"] == p["closed_dependency_count"] == 0
    assert all(not p[k] for k in bridge.FLAGS)
    assert all(r["independent_review_required"] and not r["subject_closed"] and
               not r["historical_approval_transferred"] for r in p["subjects"])
    assert bridge.verify(value, value["sha256"], *ready, authorized=True) == value
    assert git(ready[2][0], "status", "--porcelain") == ""


def test_all_scoped_proposals_have_exact_links_without_double_counting(ready):
    value = project(ready)
    p = value["payload"]
    q = {row["task_id"]: row for row in ready[3]["payload"]["tasks"]}
    subject_map = {row["subject_id"]: row for row in p["subjects"]}
    proposal_rows = {(branch["dependency_pr"], row["path"]): row
                     for branch in ready[6]["payload"]["branches"] for row in branch["paths"]}
    proposals = subjects(value, "source_proposal")
    assert len(proposals) == len(proposal_rows)
    for row in proposals:
        key = (row["subject"]["pr_number"], row["subject"]["path"])
        native = proposal_rows[key]
        ctx = row["context"]
        assert ctx["source_proposal_row_id"] == native["row_id"]
        assert ctx["previous_source_task_link"] == native["previous_link"]
        assert ctx["current_source_task_link"] == native["current_link"]
        assert ctx["exact_queue_path_task_ids"] == sorted(
            ident for ident, task in q.items() if task["group"] in
            ("candidate_path", "selected_anchor", "test_path_environment")
            and task["subject"]["path"] == key[1])
    links = p["navigation_links"]
    assert len(links) == p["navigation_link_count"]
    assert len({(r["from_subject_id"], r["to_id"], r["relation"]) for r in links}) == len(links)
    for row in links:
        a = subject_map[row["from_subject_id"]]
        if row["relation"] == "same_exact_queue_path":
            assert a["subject"]["path"] == q[row["to_id"]]["subject"]["path"]
        else:
            assert a["subject"]["pr_number"] == subject_map[row["to_id"]]["subject"]["pr_number"]
    assert any(r["relation"] == "same_exact_queue_path" for r in links)
    assert all(row["subject_id"] == bridge._id(ready[1], row["group"], row["subject"])
               for row in p["subjects"])


def test_unclassified_prior_candidate_and_metadata_drift_remain_obligations(prepared):
    current = successor(prepared)
    old = prepared[1]["payload"]["identity"]
    prior = raw(old["pr_number"], old["base_sha"], old["head_sha"])
    prior["merge_commit_sha"] = old["checkout_sha"]
    n = current[3]["branches"][0]["number"]

    def moved(export):
        for slot in ("before", "after"):
            next(row for row in export[slot]["pages"][0]["items"] if row["number"] == n)["head"]["sha"] = "9"*40
        next(row for row in export["details"] if row["number"] == n)["head"]["sha"] = "9"*40

    args = all_inputs(prepared, current, right_provider={"extra": [prior], "edit": moved})
    value = project(args)
    p = value["payload"]
    rows = {r["subject"]["pr_number"]: r for r in subjects(value, "provider_subject")}
    assert rows[old["pr_number"]]["context"]["current_role"] == "unclassified_open"
    assert "current_open_pr_not_classified_by_frozen_roster" in rows[old["pr_number"]]["reasons"]
    assert p["current_unclassified_open_pr_count"] == 1
    assert not p["current_declared_scope_metadata_matches_export"]
    assert rows[n]["context"]["current_role"] == "declared_dependency"
    assert "current_exact_scope_metadata_not_observed" in rows[n]["reasons"]
    branch = next(r for r in subjects(value, "source_branch") if r["subject"]["pr_number"] == n)
    assert branch["context"]["current"]["head_commit"] != "9"*40
    assert branch["context"]["provider_subject_id"] == rows[n]["subject_id"]
    assert any("frozen_field_changed:head_commit" in r["subject"]["label"]
               for r in subjects(value, "provider_blocker"))
    assert not p["provider_scope_approved"] and not p["source_proposals_resolved"]


def test_combined_blocker_correspondence_is_not_a_second_blocker_subject(prepared):
    args = all_inputs(prepared, successor(prepared), left_kwargs={"failure": "3.9"},
                      right_kwargs={"failure": "3.12"})
    value = project(args)
    p = value["payload"]
    q = {row["task_id"]: row for row in args[3]["payload"]["tasks"]}
    rows = p["combined_blocker_queue_correspondence"]
    assert rows
    assert any(row["current_observed"] for row in rows)
    for row in rows:
        task = q[row["queue_task_id"]]
        assert task["subject"]["origin"] == "native"
        assert task["subject"]["label"] == row["label"]
        assert task["group"] == ("current_blocker" if row["current_observed"] else "historical_blocker")
    assert subjects(value, "provider_blocker") == []
    assert p["current_provider_metadata_blocker_count"] == 0


@pytest.mark.parametrize("kind", ["authority", "plan_pin", "queue_pin", "provider_pin", "source_pin",
                                  "different_provider_plan", "source_scope_authority"])
def test_bad_preflight_refused_before_queue_replay(ready, monkeypatch, kind):
    args = list(ready)
    authorized = True
    if kind == "authority":
        authorized = 1
    elif kind == "plan_pin":
        args[1] = "f"*64
    else:
        p = dict(args[0]["payload"])
        if kind == "different_provider_plan":
            original = args[4]["payload"]
            args[4] = provider.freeze("f"*64, original["native_acceptance_sha256"],
                                      original["previous_provider"], original["current_provider"])
            p["provider_plan_sha256"] = args[4]["sha256"]
        elif kind == "source_scope_authority":
            s = dict(args[6]["payload"], closed_dependency_count=1)
            args[6] = gate.seal(source.SCHEMA, s)
            p["source_worklist_sha256"] = args[6]["sha256"]
        else:
            p[{"queue_pin": "queue_sha256", "provider_pin": "provider_review_sha256",
               "source_pin": "source_worklist_sha256"}[kind]] = "f"*64
        args[0] = bridge.freeze(*(p[key] for key in bridge.PIN_FIELDS))
        args[1] = args[0]["sha256"]
    monkeypatch.setattr(queue, "verify", lambda *a, **k: pytest.fail("invalid inputs reached native replay"))
    with pytest.raises(gate.GateError):
        bridge.capture(*args, authorized=authorized)


def test_resealed_bridge_cannot_replace_native_replay(ready):
    value = project(ready)
    p = copy.deepcopy(value["payload"])
    p["subjects"][0]["subject_closed"] = True
    bad = gate.seal(bridge.REPORT, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        bridge.verify(bad, bad["sha256"], *ready, authorized=True)


def test_descriptor_requires_exact_absolute_paths(tmp_path):
    d = {name: str(tmp_path / name) for name in bridge.INPUT_FIELDS}
    d["queue_plan_sha256"] = "a"*64
    assert bridge._descriptor(d) == d
    for bad in (dict(d, repository="relative"), dict(d, extra="x"),
                dict(d, queue_plan_sha256="bad")):
        with pytest.raises(gate.GateError):
            bridge._descriptor(bad)


def test_cli_freeze_exclusive_output_and_independent_pins(tmp_path, capsys):
    pins = [str(n)*64 for n in range(1, 6)]
    expected = bridge.freeze(*pins)
    out = tmp_path / "bridge-plan.json"
    flags = ["freeze", "--output", str(out)]
    for name, value in zip(bridge.PIN_FIELDS, pins):
        flags.extend(("--" + name.replace("_", "-"), value))
    assert bridge.main(flags) == 2
    assert not out.exists()
    assert bridge.main([*flags, "--confirm-private-custody"]) == 0
    assert capsys.readouterr().out.strip() == expected["sha256"]
    assert gate.read_json(out) == expected
    assert bridge.main([*flags, "--confirm-private-custody"]) == 2
