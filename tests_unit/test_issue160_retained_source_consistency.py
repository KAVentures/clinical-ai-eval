"""Retained source consistency is stricter than envelope integrity, not Git replay."""
import copy

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_dependency_roster_transition as transition
from tools import issue160_integration_gate as gate
from tools import issue160_provider_refresh_review as refresh
from tests_unit.test_issue160_citation_traceability import reseal
from tests_unit.test_issue160_dependency_branch_audit import graph, git
from tests_unit.test_issue160_dependency_roster_transition import refreshed
from tests_unit.test_issue160_provider_refresh_review import ready_refresh


def forbid_git(monkeypatch):
    monkeypatch.setattr(gate, "Git", lambda *a, **k: pytest.fail("retained validation accessed Git"))


def audit_value(graph):
    root, roster, _ = graph
    return audit.capture(root, roster, audit.pin_roster(roster))


def transition_value(refreshed):
    root, old, new = refreshed
    return transition.capture(root, old, audit.pin_roster(old), new, audit.pin_roster(new))


def test_retained_audit_reconstructs_exact_declared_scope(graph, monkeypatch):
    value = audit_value(graph)
    _, roster, _ = graph
    forbid_git(monkeypatch)
    p = audit.validate_retained(value, value["sha256"], "sha1")
    assert p == value["payload"]
    assert audit.retained_roster(p, "sha1") == audit.normalize(roster)
    assert p["roster_sha256"] == audit.pin_roster(roster)
    assert all(p[key] is False for key in audit.FLAGS)
    assert not p["live_pr_roster_verified"]


@pytest.mark.parametrize("kind", [
    "roster_pin", "candidate_pr", "scope_note", "branch_count", "source_count",
    "branch_order", "duplicate_branch", "path_count", "path_order", "duplicate_path",
    "main_state", "candidate_state", "kind", "counts", "whole_proposal", "empty",
    "shared", "prefix", "authority", "live", "executed", "ancestry_type",
    "ancestry_impossible", "fork_equality", "tree_pin", "extra_field",
    "mode", "oid", "unchanged_path", "branch_authority",
])
def test_resealed_audit_contradictions_refused_without_native_replay(graph, monkeypatch, kind):
    value = audit_value(graph)
    def edit(p):
        row = p["branches"][0]
        path = row["paths"][0]
        if kind == "roster_pin":
            p["roster_sha256"] = "f"*64
        elif kind == "candidate_pr":
            p["candidate_pr"] = 1234
        elif kind == "scope_note":
            p["scope_note"] = "Different scope"
        elif kind == "branch_count":
            p["branch_count"] += 1
        elif kind == "source_count":
            p["source_reference_count"] += 1
        elif kind == "branch_order":
            p["branches"].reverse()
        elif kind == "duplicate_branch":
            p["branches"][1] = copy.deepcopy(row)
        elif kind == "path_count":
            row["changed_path_count"] += 1
        elif kind == "path_order":
            row["paths"].reverse()
        elif kind == "duplicate_path":
            row["paths"][1] = copy.deepcopy(path)
        elif kind == "main_state":
            path["main_state"] = "different_from_both"
        elif kind == "candidate_state":
            path["candidate_state"] = "different_from_both"
        elif kind == "kind":
            path["change_kind"] = "removed" if path["change_kind"] != "removed" else "added"
        elif kind == "counts":
            row["main_counts"]["matches_proposal"] += 1
        elif kind == "whole_proposal":
            row["all_proposed_paths_match_candidate"] = not row["all_proposed_paths_match_candidate"]
        elif kind == "empty":
            row["empty_proposal"] = True
        elif kind == "shared":
            p["shared_proposal_paths"] = []
        elif kind == "prefix":
            p["file_directory_proposal_overlaps"] = [{"prefix": "fake", "descendant": "fake/child",
                "prefix_proposing_prs": [1], "descendant_proposing_prs": [2]}]
        elif kind == "authority":
            p["supersession_authorized"] = True
        elif kind == "live":
            p["live_pr_roster_verified"] = True
        elif kind == "executed":
            p["candidate_code_executed"] = True
        elif kind == "ancestry_type":
            row["head_is_ancestor_of_main"] = 0
        elif kind == "ancestry_impossible":
            row["head_is_ancestor_of_main"] = True
            row["head_is_ancestor_of_candidate"] = False
        elif kind == "fork_equality":
            row["fork_is_declared_base"] = not row["fork_is_declared_base"]
        elif kind == "tree_pin":
            p["main_tree_sha256"] = "invalid"
        elif kind == "extra_field":
            p["unexpected"] = True
        elif kind == "mode":
            next(path[key] for key in ("fork_entry", "proposed_entry") if path[key] is not None)["mode"] = "100000"
        elif kind == "oid":
            next(path[key] for key in ("fork_entry", "proposed_entry") if path[key] is not None)["oid"] = "HEAD"
        elif kind == "unchanged_path":
            path["proposed_entry"] = copy.deepcopy(path["fork_entry"])
        else:
            row["supersession_authorized"] = True
    forged = reseal(value, edit)
    forbid_git(monkeypatch)
    with pytest.raises(ValueError):
        audit.validate_retained(forged, forged["sha256"], "sha1")


def test_retained_cross_branch_entry_conflict_detected_even_with_adjusted_counts(graph, monkeypatch):
    value = audit_value(graph)
    def edit(p):
        first, second = p["branches"][:2]
        a = next(row for row in first["paths"] if row["path"] == "common.py")
        b = next(row for row in second["paths"] if row["path"] == "common.py")
        assert a["candidate_entry"] == b["candidate_entry"]
        b["candidate_entry"] = copy.deepcopy(b["proposed_entry"])
        b["candidate_state"] = audit._state(b["fork_entry"], b["proposed_entry"], b["candidate_entry"])
        second["candidate_counts"] = audit._counts(second["paths"], "candidate_state")
        second["all_proposed_paths_match_candidate"] = (
            second["candidate_counts"]["matches_proposal"] == second["changed_path_count"])
        p["branches_with_all_proposed_paths_matching_candidate"] = sum(
            row["all_proposed_paths_match_candidate"] for row in p["branches"])
    forged = reseal(value, edit)
    forbid_git(monkeypatch)
    with pytest.raises(ValueError, match="contradictory entries"):
        audit.validate_retained(forged, forged["sha256"], "sha1")


def test_retained_partial_tree_observations_distinguish_unknown_absent_and_present():
    index = audit.RetainedEntries("sha1")
    index.tree("1"*40, "a"*64, 2)
    index.tree("2"*40, "a"*64, 2)
    entry = {"mode": "100644", "type": "blob", "oid": "3"*40}
    index.entry("1"*40, "x", None)
    index.entry("2"*40, "x", None)
    index.entry("2"*40, "y", entry)
    index.entry("1"*40, "z", entry)
    assert index.count == 3
    index.finish()
    with pytest.raises(ValueError, match="contradictory entries"):
        index.entry("2"*40, "x", entry)
    with pytest.raises(ValueError, match="different tree commitments"):
        index.tree("1"*40, "b"*64)
    with pytest.raises(ValueError, match="different path counts"):
        index.tree("2"*40, "a"*64, 3)


def test_partial_tree_file_directory_collision_and_path_budget():
    entry = {"mode": "100644", "type": "blob", "oid": "3"*40}
    index = audit.RetainedEntries("sha1")
    index.tree("1"*40, "a"*64)
    index.entry("1"*40, "node", entry)
    index.entry("1"*40, "node/child", entry)
    with pytest.raises(ValueError, match="file/directory collision"):
        index.finish()
    index = audit.RetainedEntries("sha1", maximum=2)
    index.tree("1"*40, "a"*64, 1)
    index.entry("1"*40, "x", entry)
    index.entry("1"*40, "y", entry)
    with pytest.raises(ValueError, match="path budget"):
        index.finish()
    with pytest.raises(ValueError, match="observation budget"):
        index.entry("1"*40, "z", None)


@pytest.mark.parametrize("kind", [
    "candidate_pr", "scope_note", "roster_pin", "branch_snapshot", "branch_state",
    "changed_fields", "head_relation", "root_relation", "tree_digest", "tree_count",
    "tip_entry", "proposal_entry", "removed_pr", "forward_pr", "matched_pr", "limits",
])
def test_transition_scope_and_partial_observations_cannot_be_substituted(refreshed, monkeypatch, kind):
    value = transition_value(refreshed)
    def edit(p):
        row = p["branches"][0]
        if kind == "candidate_pr":
            p["candidate_pr"] = 999
        elif kind == "scope_note":
            p["previous_scope_note"] = "Changed old scope"
        elif kind == "roster_pin":
            p["current_roster_sha256"] = "f"*64
        elif kind == "branch_snapshot":
            row["previous"]["number"] = 99
        elif kind == "branch_state":
            row["roster_state"] = "newly_listed"
        elif kind == "changed_fields":
            row["changed_roster_fields"] = []
        elif kind == "head_relation":
            row["head_relation"] = "identical"
        elif kind == "root_relation":
            p["main_relation"] = "forward"
        elif kind == "tree_digest":
            p["current"]["main_tree_sha256"] = "f"*64
        elif kind == "tree_count":
            p["current"]["main_tree_path_count"] += 1
        elif kind == "tip_entry":
            item = next(item for item in row["changed_paths"] if item["tip_delta"] is not None)
            item["tip_delta"]["current_tip_entry"] = {"mode": "100644", "type": "blob", "oid": "f"*40}
        elif kind == "proposal_entry":
            item = next(item for item in row["changed_paths"] if item["current_proposal"] is not None)
            item["current_proposal"]["fork_entry"] = {"mode": "100644", "type": "blob", "oid": "f"*40}
        elif kind == "removed_pr":
            p["no_longer_listed_pr_numbers"] = []
        elif kind == "forward_pr":
            p["forward_head_pr_numbers"] = []
        elif kind == "matched_pr":
            p["nonempty_tip_delta_matching_candidate_pr_numbers"] = []
        else:
            p["limitations"] = []
    forged = reseal(value, edit)
    forbid_git(monkeypatch)
    with pytest.raises(ValueError):
        transition.validate_compact(forged, forged["sha256"])


def test_refresh_partial_source_validation_rejects_mismatched_provider_identity(ready_refresh, monkeypatch):
    components = refresh.capture_components(*ready_refresh, authorized=True)
    value, delta, *rest = components
    p = value["payload"]
    metadata = {"identity": dict(p["identity"], pr_number=999), "blockers": p["provider_metadata_blockers"]}
    forbid_git(monkeypatch)
    with pytest.raises(ValueError, match="candidate PR differs"):
        refresh._project(metadata, p["provider_plan_sha256"], p["provider_report_sha256"],
                         p["provider_export_sha256"], p["previous_roster_sha256"],
                         p["proposed_roster_sha256"], delta, *rest)



def test_cross_receipt_reconciliation_refuses_hidden_changed_source_path(refreshed, monkeypatch):
    root, old, new = refreshed
    delta, prior, current = transition.capture_components(root, old, audit.pin_roster(old),
                                                           new, audit.pin_roster(new))
    p = delta["payload"]
    branch = p["branches"][0]
    # Remove a changed candidate observation and pretend it was one of
    # the compact report's unchanged paths. The original audits retain it.
    forged = copy.deepcopy(branch)
    forged["changed_paths"] = [item for item in forged["changed_paths"] if item["path"] != "base.py"]
    forged["expanded_changed_path_count"] -= 1
    forged["unchanged_observation_path_count"] += 1
    def indexed(value):
        row = value["payload"]["branches"][0]
        return {"paths": {path["path"]: path for path in row["paths"]}}
    forbid_git(monkeypatch)
    with pytest.raises(ValueError, match="changed retained source observation missing"):
        refresh._reconcile_paths(forged, indexed(prior), indexed(current), p, None)


def test_same_tree_digest_cannot_report_conflicting_observations_between_audits(refreshed, monkeypatch):
    root, old, new = refreshed
    # Hold the reviewed candidate fixed; branch heads differ between the
    # two audits. Repeated observations of its tree must still agree.
    old = copy.deepcopy(old)
    old["candidate_commit"] = new["candidate_commit"]
    first = audit.capture(root, old, audit.pin_roster(old))
    second = audit.capture(root, new, audit.pin_roster(new))
    def edit(p):
        row = p["branches"][0]
        item = next(item for item in row["paths"] if item["path"] == "base.py")
        item["candidate_entry"] = copy.deepcopy(item["proposed_entry"])
        item["candidate_state"] = audit._state(item["fork_entry"], item["proposed_entry"], item["candidate_entry"])
        row["candidate_counts"] = audit._counts(row["paths"], "candidate_state")
        row["all_proposed_paths_match_candidate"] = row["candidate_counts"]["matches_proposal"] == row["changed_path_count"]
        p["branches_with_all_proposed_paths_matching_candidate"] = sum(
            row["all_proposed_paths_match_candidate"] for row in p["branches"])
    forged = reseal(second, edit)
    forbid_git(monkeypatch)
    observed = audit.RetainedEntries("sha1")
    audit.validate_retained(first, first["sha256"], "sha1", observed=observed)
    with pytest.raises(ValueError, match="contradictory entries"):
        audit.validate_retained(forged, forged["sha256"], "sha1", observed=observed)


def test_partial_entry_index_never_infers_unobserved_path_absence():
    index = audit.RetainedEntries("sha1")
    index.tree("1"*40, "a"*64, 10)
    entry = {"mode": "100644", "type": "blob", "oid": "3"*40}
    index.entry("1"*40, "one", entry)
    index.finish()
    # The receipt is sparse. New consistent observations are allowed even
    # after checking the previously supplied paths.
    index.entry("1"*40, "previously-unobserved", entry)
    index.finish()
    assert index.count == 2


def test_refresh_validates_retained_audit_before_using_task_links(ready_refresh, monkeypatch):
    value, delta, old, new, old_packets, new_packets = refresh.capture_components(*ready_refresh, authorized=True)
    p = value["payload"]
    metadata = {"identity": p["identity"], "blockers": p["provider_metadata_blockers"]}
    bad = reseal(old, lambda x: x.update(source_reference_count=x["source_reference_count"] + 1))
    forbid_git(monkeypatch)
    with pytest.raises(ValueError, match="source reference denominator"):
        refresh._project(metadata, p["provider_plan_sha256"], p["provider_report_sha256"],
                         p["provider_export_sha256"], p["previous_roster_sha256"],
                         p["proposed_roster_sha256"], delta, bad, new, old_packets, new_packets)
