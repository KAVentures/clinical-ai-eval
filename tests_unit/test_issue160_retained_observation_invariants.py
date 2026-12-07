"""Consistency of retained ancestry and complete tree delta assertions.

The direct unit cases exercise logical implications, not real provider or
Git authentication. Native fixture cases additionally check that all actual
Git observations from existing capture tools satisfy the new constraints.
"""
import copy
import itertools

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_dependency_roster_transition as transition
from tools import issue160_integration_gate as gate
from tools import issue160_provider_refresh_review as refresh
from tests_unit.test_issue160_citation_traceability import reseal
from tests_unit.test_issue160_dependency_branch_audit import graph
from tests_unit.test_issue160_dependency_roster_transition import refreshed
from tests_unit.test_issue160_provider_refresh_review import ready_refresh


A, B, C, D, E = (digit * 40 for digit in "12345")


def blob(digit, mode="100644"):
    return {"mode": mode, "type": "blob", "oid": digit * 40}


def ancestry():
    return audit.RetainedAncestry("sha1")


def forbid_git(monkeypatch):
    monkeypatch.setattr(gate, "Git", lambda *a, **k: pytest.fail("retained checks invoked Git"))


def test_unknown_relations_are_not_negative_assertions():
    evidence = ancestry()
    evidence.assertion(A, B, True)
    evidence.assertion(B, C, True)
    evidence.assertion(D, E, True)
    evidence.finish()
    # No claim about disconnected components has been made.
    evidence.assertion(C, D, True)
    evidence.finish()
    evidence.assertion(A, E, False)
    with pytest.raises(ValueError, match="negative ancestry contradicts"):
        evidence.finish()


@pytest.mark.parametrize("edges", [
    [(A, B), (B, A)],
    [(A, B), (B, C), (C, A)],
    [(A, B), (B, C), (C, D), (D, E), (E, A)],
])
def test_distinct_commits_cannot_form_ancestry_cycle(edges):
    evidence = ancestry()
    for before, after in edges:
        evidence.assertion(before, after, True)
    with pytest.raises(ValueError, match="directed cycle"):
        evidence.finish()


@pytest.mark.parametrize("before,after,relation", [
    (A, A, "identical"), (A, B, "forward"), (A, B, "rewound"), (A, B, "diverged"),
])
def test_relations_encode_both_directional_observations(before, after, relation):
    evidence = ancestry()
    evidence.relation(before, after, relation)
    evidence.finish()
    for a, b, expected in (
        (before, after, relation in ("identical", "forward")),
        (after, before, relation in ("identical", "rewound")),
    ):
        evidence.assertion(a, b, expected)
        with pytest.raises(ValueError):
            evidence.assertion(a, b, not expected)
    evidence.finish()


@pytest.mark.parametrize("before,after,relation", [
    (A, B, "identical"), (A, A, "forward"), (A, A, "rewound"), (A, A, "diverged"),
    (A, B, "unknown"), (A, "HEAD", "forward"),
])
def test_bad_relation_rejected(before, after, relation):
    with pytest.raises(ValueError):
        ancestry().relation(before, after, relation)


@pytest.mark.parametrize("negative_first", [False, True])
def test_direct_negative_assertion_conflicts_in_either_order(negative_first):
    evidence = ancestry()
    evidence.assertion(A, B, not negative_first)
    with pytest.raises(ValueError, match="contradictory"):
        evidence.assertion(A, B, negative_first)


def test_transitive_conflict_order_independence():
    assertions = [(A, B, True), (B, C, True), (C, D, True), (A, D, False)]
    for ordering in itertools.permutations(assertions):
        evidence = ancestry()
        for row in ordering:
            evidence.assertion(*row)
        with pytest.raises(ValueError, match="negative ancestry contradicts"):
            evidence.finish()


def test_reflexivity_and_strict_boolean():
    evidence = ancestry()
    evidence.assertion(A, A, True)
    with pytest.raises(ValueError, match="own ancestor"):
        evidence.assertion(A, A, False)
    with pytest.raises(ValueError, match="Boolean"):
        evidence.assertion(A, B, 1)


def test_merge_base_common_ancestor_observations_and_unrelated_branches():
    evidence = ancestry()
    evidence.merge_base(B, C, A)
    evidence.relation(B, C, "diverged")
    evidence.assertion(B, D, True)
    evidence.assertion(C, D, True)
    evidence.merge_base(B, D, B)
    evidence.merge_base(C, D, C)
    evidence.finish()


@pytest.mark.parametrize("reverse", [False, True])
def test_merge_base_must_equal_ancestral_input(reverse):
    evidence = ancestry()
    evidence.merge_base(B, C, A)
    evidence.assertion(C if reverse else B, B if reverse else C, True)
    with pytest.raises(ValueError, match="merge base contradicts"):
        evidence.finish()


def test_merge_base_cannot_ignore_known_better_common_ancestor():
    evidence = ancestry()
    evidence.merge_base(C, D, A)
    evidence.assertion(B, C, True)
    evidence.assertion(B, D, True)
    evidence.assertion(A, B, True)
    with pytest.raises(ValueError, match="better common ancestor"):
        evidence.finish()


def test_merge_base_does_not_infer_order_of_incomparable_claims():
    # A and B have no stated ancestry. A better common ancestor is not
    # established merely by observing two positive common-ancestor claims.
    evidence = ancestry()
    evidence.merge_base(C, D, A)
    evidence.assertion(B, C, True)
    evidence.assertion(B, D, True)
    evidence.finish()


def test_node_limit_is_checked_before_addition():
    evidence = audit.RetainedAncestry("sha1", maximum=2)
    evidence.assertion(A, B, True)
    with pytest.raises(ValueError, match="node budget"):
        evidence.assertion(A, C, True)
    assert evidence.nodes == {A, B}


def tree_pair(left_count=None, right_count=None):
    observed = audit.RetainedEntries("sha1")
    observed.tree(A, "a"*64, left_count)
    observed.tree(B, "b"*64, right_count)
    return observed


def pair_entry(observed, path, before, after):
    observed.entry(A, path, before)
    observed.entry(B, path, after)


def test_exact_delta_tracks_additions_deletions_modifications_and_mode_changes():
    observed = tree_pair(5, 6)
    pair_entry(observed, "added", None, blob("1"))
    pair_entry(observed, "added2", None, blob("2"))
    pair_entry(observed, "deleted", blob("3"), None)
    pair_entry(observed, "modified", blob("4"), blob("5"))
    pair_entry(observed, "mode", blob("6"), blob("6", "100755"))
    pair_entry(observed, "unchanged", blob("7"), blob("7"))
    roster = ["added", "added2", "deleted", "mode", "modified"]
    observed.delta(A, B, roster)
    observed.delta(B, A, roster)
    assert observed.delta_references == 5
    observed.finish()


def test_unknown_sparse_entry_is_not_inferred_to_be_deleted():
    observed = tree_pair()
    pair_entry(observed, "changed", blob("1"), blob("2"))
    observed.entry(A, "only-known-on-left", blob("3"))
    observed.entry(B, "only-known-on-right", blob("4"))
    observed.delta(A, B, ["changed"])
    observed.finish()


def test_delta_missing_change_becomes_visible_after_other_receipt():
    observed = tree_pair()
    pair_entry(observed, "changed", blob("1"), blob("2"))
    observed.entry(A, "hidden", blob("3"))
    observed.delta(A, B, ["changed"])
    observed.finish()
    observed.entry(B, "hidden", blob("4"))
    with pytest.raises(ValueError, match="omitted from retained delta"):
        observed.finish()


def test_explicit_absent_entry_is_not_unknown():
    observed = tree_pair()
    pair_entry(observed, "changed", blob("1"), blob("2"))
    observed.entry(A, "deleted", blob("3"))
    observed.delta(A, B, ["changed"])
    observed.finish()
    observed.entry(B, "deleted", None)
    with pytest.raises(ValueError, match="omitted from retained delta"):
        observed.finish()


def test_identical_tree_commitment_has_empty_delta_for_distinct_commits():
    observed = audit.RetainedEntries("sha1")
    observed.tree(A, "a"*64, 10)
    observed.tree(B, "a"*64, 10)
    observed.delta(A, B, [])
    observed.finish()
    with pytest.raises(ValueError, match="digest equality"):
        observed.delta(A, B, ["not-a-change"])


def test_distinct_tree_commitments_cannot_have_empty_complete_delta():
    observed = tree_pair()
    with pytest.raises(ValueError, match="digest equality"):
        observed.delta(A, B, [])


def test_delta_roster_must_be_identical_for_reversed_and_same_tree_aliases():
    observed = tree_pair()
    observed.tree(C, "a"*64)
    observed.tree(D, "b"*64)
    pair_entry(observed, "a", blob("1"), blob("2"))
    pair_entry(observed, "b", blob("3"), blob("4"))
    observed.delta(A, B, ["a", "b"])
    observed.delta(D, C, ["a", "b"])
    with pytest.raises(ValueError, match="contradictory delta rosters"):
        observed.delta(C, D, ["a"])


@pytest.mark.parametrize("kind", ["duplicate", "unsorted", "unchanged", "missing", "unknown_tree"])
def test_malformed_delta_roster_fails_before_finish(kind):
    observed = tree_pair()
    pair_entry(observed, "a", blob("1"), blob("2"))
    pair_entry(observed, "b", blob("3"), blob("4"))
    pair_entry(observed, "same", blob("5"), blob("5"))
    observed.entry(A, "missing", blob("6"))
    paths = {"duplicate": ["a", "a"], "unsorted": ["b", "a"],
             "unchanged": ["same"], "missing": ["missing"], "unknown_tree": ["a"]}[kind]
    with pytest.raises(ValueError):
        observed.delta(A, C if kind == "unknown_tree" else B, paths)


def test_delta_path_count_balance_checks_additions_and_deletions():
    observed = tree_pair(10, 10)
    pair_entry(observed, "added", None, blob("1"))
    observed.delta(A, B, ["added"])
    with pytest.raises(ValueError, match="endpoint path counts"):
        observed.finish()


def test_delta_path_count_balance_checks_when_counts_arrive_later():
    observed = tree_pair()
    pair_entry(observed, "added", None, blob("1"))
    observed.delta(A, B, ["added"])
    observed.finish()
    observed.tree(A, "a"*64, 10)
    observed.tree(B, "b"*64, 9)
    with pytest.raises(ValueError, match="endpoint path counts"):
        observed.finish()


def test_delta_reference_budget_and_comparison_budget(monkeypatch):
    observed = tree_pair()
    pair_entry(observed, "a", blob("1"), blob("2"))
    pair_entry(observed, "b", blob("3"), blob("4"))
    monkeypatch.setattr(audit, "MAX_DELTA_REFERENCES", 1)
    with pytest.raises(ValueError, match="delta reference budget"):
        observed.delta(A, B, ["a", "b"])
    monkeypatch.setattr(audit, "MAX_DELTA_REFERENCES", 2)
    observed.delta(A, B, ["a", "b"])
    monkeypatch.setattr(audit, "MAX_DELTA_COMPARISONS", 1)
    with pytest.raises(ValueError, match="delta comparison budget"):
        observed.finish()


def test_actual_native_audit_and_transition_receipts_satisfy_invariants(refreshed, monkeypatch):
    root, old, new = refreshed
    delta, previous, current = transition.capture_components(root, old, audit.pin_roster(old),
                                                             new, audit.pin_roster(new))
    observed = audit.RetainedEntries("sha1", maximum=8 * audit.MAX_REFERENCES)
    forbid_git(monkeypatch)
    assert transition.validate_compact(delta, delta["sha256"], observed=observed) == delta["payload"]
    for value in (previous, current):
        assert audit.validate_retained(value, value["sha256"], "sha1", observed=observed) == value["payload"]
    observed.finish()
    assert observed.deltas
    assert observed.ancestry.merge_bases


def test_same_native_audit_can_be_revalidated_without_multiplying_delta_references(graph, monkeypatch):
    root, roster, _ = graph
    value = audit.capture(root, roster, audit.pin_roster(roster))
    observed = audit.RetainedEntries("sha1")
    forbid_git(monkeypatch)
    audit.validate_retained(value, value["sha256"], "sha1", observed=observed)
    counts = observed.count, observed.delta_references, len(observed.ancestry.nodes)
    audit.validate_retained(value, value["sha256"], "sha1", observed=observed)
    observed.finish()
    assert counts == (observed.count, observed.delta_references, len(observed.ancestry.nodes))


def test_refresh_shared_context_reproduces_without_git_after_native_capture(ready_refresh, monkeypatch):
    value, delta, *rest = refresh.capture_components(*ready_refresh, authorized=True)
    p = value["payload"]
    metadata = {"identity": p["identity"], "blockers": p["provider_metadata_blockers"]}
    forbid_git(monkeypatch)
    assert refresh._project(metadata, p["provider_plan_sha256"], p["provider_report_sha256"],
                            p["provider_export_sha256"], p["previous_roster_sha256"],
                            p["proposed_roster_sha256"], delta, *rest) == value



def test_same_commit_pair_must_have_one_unique_merge_base_even_when_reversed():
    evidence = ancestry()
    evidence.merge_base(C, D, A)
    evidence.merge_base(D, C, A)
    with pytest.raises(ValueError, match="contradictory unique merge bases"):
        evidence.merge_base(D, C, B)
    assert len(evidence.merge_bases) == 1
    evidence.finish()



def chain():
    observed = tree_pair()
    observed.tree(C, "c"*64)
    observed.tree(D, "d"*64)
    observed.entry(A, "ab", blob("1"))
    observed.entry(B, "ab", blob("2"))
    observed.entry(B, "bc", blob("3"))
    observed.entry(C, "bc", blob("4"))
    observed.entry(C, "cd", blob("5"))
    observed.entry(D, "cd", blob("6"))
    observed.delta(A, B, ["ab"])
    observed.delta(B, C, ["bc"])
    observed.delta(C, D, ["cd"])
    return observed


@pytest.mark.parametrize("left,right", [(blob("7"), blob("8")), (None, blob("8")), (blob("7"), None)])
def test_unchanged_delta_chain_detects_conflicting_nonadjacent_observations(left, right):
    observed = chain()
    observed.entry(A, "hidden", left)
    observed.entry(D, "hidden", right)
    with pytest.raises(ValueError, match="unchanged delta chain"):
        observed.finish()


def test_unchanged_delta_chain_does_not_materialize_unknown_intermediate_entries():
    observed = chain()
    observed.entry(A, "hidden", None)
    observed.entry(D, "hidden", None)
    before = observed.count
    observed.finish()
    assert observed.count == before
    assert "hidden" not in observed.entries["b"*64]
    assert "hidden" not in observed.entries["c"*64]


def test_declared_path_change_breaks_equality_chain():
    observed = tree_pair()
    observed.tree(C, "c"*64)
    observed.entry(A, "x", blob("1"))
    observed.entry(B, "x", blob("2"))
    observed.entry(B, "other", blob("3"))
    observed.entry(C, "other", blob("4"))
    observed.entry(C, "x", blob("2"))
    observed.delta(A, B, ["x"])
    observed.delta(B, C, ["other"])
    observed.finish()


def test_disconnected_delta_components_do_not_constrain_path_equality():
    observed = tree_pair()
    observed.tree(C, "c"*64)
    observed.tree(D, "d"*64)
    pair_entry(observed, "ab", blob("1"), blob("2"))
    observed.entry(C, "cd", blob("3"))
    observed.entry(D, "cd", blob("4"))
    observed.entry(A, "same-name", blob("5"))
    observed.entry(D, "same-name", blob("6"))
    observed.delta(A, B, ["ab"])
    observed.delta(C, D, ["cd"])
    observed.finish()


def test_delta_chain_resource_limit_fails_closed(monkeypatch):
    observed = chain()
    monkeypatch.setattr(audit, "MAX_DELTA_CHAIN_STEPS", 1)
    with pytest.raises(ValueError, match="chain comparison budget"):
        observed.finish()


@pytest.mark.parametrize("kind", ["branch_extra", "branch_missing", "path_extra", "path_missing", "tip_extra", "tip_missing"])
def test_retained_compact_records_require_exact_schema(refreshed, monkeypatch, kind):
    root, old, new = refreshed
    value = transition.capture(root, old, audit.pin_roster(old), new, audit.pin_roster(new))
    def edit(p):
        branch = p["branches"][0]
        path = branch["changed_paths"][0]
        tip = next(row["tip_delta"] for row in branch["changed_paths"] if row["tip_delta"] is not None)
        if kind == "branch_extra":
            branch["extra"] = True
        elif kind == "branch_missing":
            del branch["supersession_authorized"]
        elif kind == "path_extra":
            path["extra"] = True
        elif kind == "path_missing":
            del path["semantic_review_still_required"]
        elif kind == "tip_extra":
            tip["extra"] = True
        else:
            del tip["change_kind"]
    forged = reseal(value, edit)
    forbid_git(monkeypatch)
    with pytest.raises(ValueError):
        transition.validate_compact(forged, forged["sha256"])



def test_native_refresh_projects_each_canonical_packet_once(ready_refresh, monkeypatch):
    from tools import issue160_source_review_packets as packets

    original = packets._project
    calls = []

    def tracked(value):
        calls.append(value["sha256"])
        return original(value)

    monkeypatch.setattr(packets, "_project", tracked)
    value, _, previous, current, previous_packets, current_packets = refresh.capture_components(
        *ready_refresh, authorized=True)
    assert calls == [previous["sha256"], current["sha256"]]
    assert value["payload"]["previous_source_review_packets_sha256"] == previous_packets["sha256"]
    assert value["payload"]["proposed_source_review_packets_sha256"] == current_packets["sha256"]


def test_custody_refuses_inconsistent_source_before_any_packet_projection(ready_refresh, monkeypatch):
    from tools import issue160_source_review_packets as packets

    value, delta, old, new, old_packets, new_packets = refresh.capture_components(
        *ready_refresh, authorized=True)
    p = value["payload"]
    bad = reseal(new, lambda x: x.update(source_reference_count=x["source_reference_count"] + 1))
    forbid_git(monkeypatch)
    monkeypatch.setattr(packets, "_project", lambda *a: pytest.fail("invalid source reached packet projection"))
    with pytest.raises(ValueError, match="source reference denominator"):
        refresh._project({"identity": p["identity"], "blockers": p["provider_metadata_blockers"]},
                         p["provider_plan_sha256"], p["provider_report_sha256"],
                         p["provider_export_sha256"], p["previous_roster_sha256"],
                         p["proposed_roster_sha256"], delta, old, bad, old_packets, new_packets)


def test_custody_replays_each_canonical_packet_once(ready_refresh, monkeypatch):
    from tools import issue160_source_review_packets as packets

    value, delta, old, new, old_packets, new_packets = refresh.capture_components(
        *ready_refresh, authorized=True)
    p = value["payload"]
    original = packets._project
    calls = []

    def tracked(value):
        calls.append(value["sha256"])
        return original(value)

    forbid_git(monkeypatch)
    monkeypatch.setattr(packets, "_project", tracked)
    actual = refresh._project({"identity": p["identity"], "blockers": p["provider_metadata_blockers"]},
                              p["provider_plan_sha256"], p["provider_report_sha256"],
                              p["provider_export_sha256"], p["previous_roster_sha256"],
                              p["proposed_roster_sha256"], delta, old, new, old_packets, new_packets)
    assert actual == value
    assert calls == [old["sha256"], new["sha256"]]


def test_workspace_aggregate_serialization_budget_stops_before_later_components(ready_refresh, monkeypatch):
    from tools import issue160_provider_refresh_directory as workspace

    components = refresh.capture_components(*ready_refresh, authorized=True)
    original = workspace.directory._json
    seen = []

    def tracked(value):
        seen.append(value["sha256"])
        return original(value)

    monkeypatch.setattr(workspace.directory, "_json", tracked)
    monkeypatch.setattr(workspace, "MAX_DIRECTORY_BYTES", 1)
    monkeypatch.setattr(workspace, "_branch_csv", lambda *a: pytest.fail("over-budget source reached CSV rendering"))
    with pytest.raises(ValueError, match="aggregate"):
        workspace._files(components)
    assert seen == [components[0]["sha256"]]


def test_workspace_manifest_and_member_budget_checked_before_any_member_read(ready_refresh, tmp_path, monkeypatch):
    from tools import issue160_provider_refresh_directory as workspace

    target = tmp_path / "workspace"
    manifest = workspace.publish(target, *ready_refresh, authorized=True)
    total = sum(row["size_bytes"] for row in manifest["payload"]["members"])
    manifest_bytes = (target / workspace.MANIFEST).stat().st_size
    monkeypatch.setattr(workspace, "MAX_DIRECTORY_BYTES", total + manifest_bytes - 1)
    original = workspace.bundle._read_regular
    reads = []

    def tracked(path, limit):
        reads.append(path.name)
        return original(path, limit)

    monkeypatch.setattr(workspace.bundle, "_read_regular", tracked)
    with pytest.raises(ValueError, match="aggregate"):
        workspace.read(target, manifest["sha256"], authorized=True)
    # The complete observed roster now rejects the over-budget manifest
    # plus members before reading even the manifest.
    assert reads == []
    monkeypatch.setattr(workspace, "MAX_DIRECTORY_BYTES", total + manifest_bytes)
    actual, files = workspace.read(target, manifest["sha256"], authorized=True)
    assert actual == manifest
    assert sum(map(len, files.values())) == total
    assert reads == [workspace.MANIFEST, *sorted(files)]
