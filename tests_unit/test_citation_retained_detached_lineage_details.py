"""Exercise detached lineage details against native synthetic projections.

These tests use the original occurrence-to-summary implementation as the
oracle. They deliberately distinguish checks possible from disclosed
metadata from checks that would require the original occurrence records.
"""
from collections import Counter
import copy
from itertools import combinations
import random

import pytest

from caeval import citation_retained_detached_lineage_details as check
from caeval import citation_retained_source_lineage as native
from tests_unit.test_citation_applicability import d


ARMS = ("arm-a", "arm-b", "arm-c")
PARTS = ("external", "qualification")


def occurrence(arm, unit, identity, version, text, provenance="p", validity="v",
               currency="current_declared", pairs=1, partition=None):
    return {
        "arm_id": arm, "unit_id": unit, "group_id": unit, "partition": partition,
        "source_identity_sha256": d(identity),
        "source_version_sha256": d(identity + "/" + version),
        "text_sha256": d(text), "provenance_sha256": d(provenance),
        "validity_sha256": d(validity), "retrieved_on": "2026-01-01",
        "currency_state": currency, "citation_pair_count": pairs,
    }


def cells(rows, arms, *, partition=None):
    """Build the disclosed cell totals, without exposing the occurrence rows."""
    out = []
    units = sorted({row["unit_id"] for row in rows} | {"empty"})
    for unit in units:
        for arm in arms:
            items = [row for row in rows if row["unit_id"] == unit and row["arm_id"] == arm]
            roster = native._roster(items)
            out.append({
                "unit_id": unit, "arm_id": arm, "group_id": unit, "partition": partition,
                "response_plan_status": "response_plan_replayed",
                "plan_sha256": d(unit + arm), "catalog_occurrence_count": len(items),
                "citation_pair_count": roster["citation_pair_count"],
                "missing_catalog_citation_pair_count": 0,
                "catalog_currency_state_counts": roster["catalog_currency_state_counts"],
                "citation_currency_state_counts": roster["citation_currency_state_counts"],
            })
    return out


def view(rows, arms=ARMS, partition=None):
    return native._summary(rows, cells(rows, arms, partition=partition), Counter(), arms)


def example():
    return [
        occurrence("arm-a", "u1", "i1", "v1", "text-one", pairs=2),
        occurrence("arm-b", "u1", "i1", "v1", "text-two", provenance="other", currency="expired"),
        occurrence("arm-c", "u2", "i1", "v1", "text-one", validity="other", pairs=0),
        occurrence("arm-a", "u2", "i1", "v2", "text-two", pairs=0),
        occurrence("arm-b", "u2", "i2", "v1", "text-two"),
        occurrence("arm-c", "u1", "i2", "v1", "text-three", pairs=3),
        occurrence("arm-a", "u3", "i3", "v1", "text-three"),
        occurrence("arm-b", "u3", "i3", "v2", "text-four", pairs=0),
    ]


def issue(value, number):
    return value["lineage_issues"][number]


def details(value, number):
    return issue(value, number)["details"]


def overlap(value, name="source_version_overlap", kind="catalog"):
    return value["target_arm_overlap"][0][name][kind]


def diffs(value, field="text_sha256"):
    return next(row for row in value["target_arm_shared_version_differences"][0]["by_version_field"]
                if row["field"] == field)


def check_changed(mutation, rows=None, arms=ARMS):
    value = view(example() if rows is None else rows, arms)
    mutation(value)
    check.check_view(value, arms)


def test_native_issue_and_overlap_projection_is_accepted():
    value = view(example())
    check.check_view(value, ARMS)
    assert all(issue(value, i)["affected_key_count"] for i in range(len(native.ISSUES)))


def test_empty_catalog_and_empty_arm_are_distinct():
    check.check_view(view([]), ARMS)
    rows = [occurrence("arm-a", "u1", "i1", "v1", "text")]
    value = view(rows)
    check.check_view(value, ARMS)
    assert value["catalog_and_cited_occurrences"]["catalog_occurrence_count"] == 1
    assert value["target_arm_overlap"][-1]["source_version_overlap"]["catalog"]["shared_distinct_key_count"] == 0


def test_single_arm_has_no_cross_arm_rows():
    rows = [occurrence("arm-a", "u1", "i1", "v1", "text")]
    value = view(rows, ("arm-a",))
    check.check_view(value, ("arm-a",))
    assert value["target_arm_overlap"] == []
    assert value["target_arm_shared_version_differences"] == []


def test_shared_identity_does_not_imply_shared_version():
    rows = [
        occurrence("arm-a", "u1", "i1", "v1", "text"),
        occurrence("arm-b", "u1", "i1", "v2", "text"),
    ]
    value = view(rows, ARMS[:2])
    check.check_view(value, ARMS[:2])
    assert overlap(value, "source_identity_overlap")["shared_distinct_key_count"] == 1
    assert overlap(value)["shared_distinct_key_count"] == 0


def test_shared_text_does_not_imply_shared_identity_or_version():
    rows = [
        occurrence("arm-a", "u1", "i1", "v1", "same"),
        occurrence("arm-b", "u1", "i2", "v1", "same"),
    ]
    value = view(rows, ARMS[:2])
    check.check_view(value, ARMS[:2])
    assert overlap(value, "exact_text_digest_overlap")["shared_distinct_key_count"] == 1
    assert overlap(value, "source_identity_overlap")["shared_distinct_key_count"] == 0


def test_cited_subset_is_not_the_entire_catalog():
    rows = [
        occurrence("arm-a", "u1", "i1", "v1", "same", pairs=1),
        occurrence("arm-b", "u1", "i1", "v1", "same", pairs=0),
    ]
    value = view(rows, ARMS[:2])
    check.check_view(value, ARMS[:2])
    assert overlap(value)["shared_distinct_key_count"] == 1
    assert overlap(value, kind="cited_catalog")["shared_distinct_key_count"] == 0


@pytest.mark.parametrize("seed", range(20))
def test_native_randomized_occurrence_projections_preserve_legitimate_set_relations(seed):
    rng = random.Random(seed)
    rows = []
    for i in range(rng.randrange(1, 25)):
        arm = rng.choice(ARMS)
        ident = "i" + str(rng.randrange(4))
        version = "v" + str(rng.randrange(3))
        rows.append(occurrence(
            arm, "u" + str(i), ident, version, "text" + str(rng.randrange(4)),
            provenance="p" + str(rng.randrange(3)), validity="v" + str(rng.randrange(2)),
            currency=rng.choice(native.STATES), pairs=rng.randrange(4)))
    check.check_view(view(rows), ARMS)


@pytest.mark.parametrize("mutation", [
    lambda v: v["lineage_issues"].pop(),
    lambda v: v["lineage_issues"].append(copy.deepcopy(issue(v, 0))),
    lambda v: v["lineage_issues"].reverse(),
    lambda v: issue(v, 0).update(affected_key_count=True),
    lambda v: issue(v, 0).update(affected_key_count=100),
    lambda v: issue(v, 0).update(unexpected=True),
    lambda v: details(v, 0).clear(),
    lambda v: details(v, 0).append(copy.deepcopy(details(v, 0)[0])),
    lambda v: details(v, 0)[0].update(key_sha256=d("unrelated")),
    lambda v: details(v, 0)[0].update(issue=native.ISSUES[1]),
    lambda v: details(v, 0)[0].update(distinct_value_count=1),
    lambda v: details(v, 0)[0]["distinct_values"].reverse(),
    lambda v: details(v, 0)[0]["distinct_values"].append(details(v, 0)[0]["distinct_values"][0]),
    lambda v: details(v, 0)[0]["distinct_values"].__setitem__(0, "not a digest"),
    lambda v: details(v, 0)[0].update(catalog_occurrence_count=999),
    lambda v: details(v, 0)[0].update(cited_catalog_occurrence_count=999),
    lambda v: details(v, 0)[0].update(uncited_catalog_occurrence_count=999),
    lambda v: details(v, 0)[0].update(citation_pair_count=999),
    lambda v: details(v, 0)[0].update(distinct_response_cell_count=999),
    lambda v: details(v, 0)[0].update(distinct_declared_group_count=999),
    lambda v: details(v, 0)[0].update(distinct_target_arm_count=999),
    lambda v: details(v, 0)[0].update(distinct_partition_count=1),
    lambda v: details(v, 0)[0]["catalog_currency_state_counts"].update(expired=True),
    lambda v: details(v, 0)[0]["citation_currency_state_counts"].update(current_declared=999),
])
def test_malformed_issue_roster_refused(mutation):
    with pytest.raises(ValueError):
        check_changed(mutation)


@pytest.mark.parametrize("number", range(5))
def test_disclosed_version_or_identity_conflict_cannot_be_omitted(number):
    def mutate(value):
        item = issue(value, number)
        assert item["details"]
        item["details"].pop()
        item["affected_key_count"] -= 1
    with pytest.raises(ValueError, match="conflict roster"):
        check_changed(mutate)


def test_version_currency_values_are_exactly_disclosed_by_occurrence_counts():
    def mutate(value):
        row = details(value, 3)[0]
        row["distinct_values"] = sorted(["current_declared", "superseded"])
    with pytest.raises(ValueError, match="currency conflict values"):
        check_changed(mutate)


def test_identity_conflict_cannot_substitute_an_unrelated_version():
    def mutate(value):
        row = details(value, 4)[0]
        ident = row["key_sha256"]
        replacement = next(r["source_version_sha256"] for r in value["version_summaries"]
                           if r["source_identity_sha256"] != ident)
        row["distinct_values"] = sorted([row["distinct_values"][0], replacement])
    with pytest.raises(ValueError, match="version keys"):
        check_changed(mutate)


def test_identity_occurrence_union_is_not_sum_of_distinct_cells():
    rows = [
        occurrence("arm-a", "u1", "i1", "v1", "text"),
        occurrence("arm-a", "u1", "i1", "v2", "text"),
    ]
    value = view(rows)
    check.check_view(value, ARMS)
    assert details(value, 4)[0]["distinct_response_cell_count"] == 1
    assert details(value, 4)[0]["catalog_occurrence_count"] == 2


def test_multi_identity_text_conflict_needs_corresponding_version_conflict():
    def mutate(value):
        issue(value, 6)["details"].clear()
        issue(value, 6)["affected_key_count"] = 0
    with pytest.raises(ValueError, match="lacks version conflict"):
        check_changed(mutate)


def test_multi_version_text_conflict_needs_multi_identity_row_when_appropriate():
    def mutate(value):
        issue(value, 5)["details"].clear()
        issue(value, 5)["affected_key_count"] = 0
    with pytest.raises(ValueError, match="multi-identity text conflict missing"):
        check_changed(mutate)


def test_text_conflict_cannot_invent_identity():
    def mutate(value):
        row = details(value, 5)[0]
        row["distinct_values"] = sorted([row["distinct_values"][0], d("invented")])
    with pytest.raises(ValueError, match="unknown identity"):
        check_changed(mutate)


def test_text_conflict_cannot_invent_version():
    def mutate(value):
        row = details(value, 6)[0]
        row["distinct_values"] = sorted([*row["distinct_values"][:-1], d("invented")])
    with pytest.raises(ValueError, match="unknown version"):
        check_changed(mutate)


@pytest.mark.parametrize("mutation", [
    lambda v: v["target_arm_overlap"].pop(),
    lambda v: v["target_arm_overlap"].reverse(),
    lambda v: v["target_arm_overlap"][0].update(first="other"),
    lambda v: v["target_arm_overlap"][0].update(overlap_establishes_contamination=True),
    lambda v: overlap(v).update(first_distinct_key_count=True),
    lambda v: overlap(v).update(first_distinct_key_count=999),
    lambda v: overlap(v).update(shared_distinct_key_count=999),
    lambda v: overlap(v).update(first_only_key_count=999),
    lambda v: overlap(v).update(second_only_key_count=999),
    lambda v: overlap(v).update(extra=True),
    lambda v: overlap(v, kind="cited_catalog").update(shared_distinct_key_count=999),
    lambda v: v["target_arm_overlap"][0].pop("exact_text_digest_overlap"),
])
def test_malformed_overlap_scope_or_cardinality_refused(mutation):
    with pytest.raises((ValueError, KeyError)):
        check_changed(mutation)


def test_pairwise_union_constraint_is_exact_for_two_scopes():
    for a in range(5):
        for b in range(5):
            for shared in range(min(a, b)+1):
                margins = {("a", "b"): (a, b, shared)}
                union = a+b-shared
                assert check._bound_union(margins, union) == {"a": a, "b": b}
                for invalid in {max(0, union-1), union+1} - {union}:
                    with pytest.raises(ValueError):
                        check._bound_union(margins, invalid)


@pytest.mark.parametrize("seed", range(20))
def test_union_bounds_accept_actual_sets_for_multiple_scopes(seed):
    rng = random.Random(seed)
    labels = ["a", "b", "c", "d", "e"]
    sets = {label: {i for i in range(15) if rng.random() < 0.4} for label in labels}
    margins = {(a, b): (len(sets[a]), len(sets[b]), len(sets[a] & sets[b]))
               for a,b in combinations(labels,2)}
    union = len(set().union(*sets.values()))
    assert check._bound_union(margins, union) == {label:len(items) for label,items in sets.items()}


def test_inconsistent_scope_margins_refused_even_when_pairs_are_individually_feasible():
    with pytest.raises(ValueError, match="scope margin"):
        check._bound_union({("a","b"):(2,1,1), ("a","c"):(3,1,1)}, 4)


@pytest.mark.parametrize("mutation", [
    lambda v: v["target_arm_shared_version_differences"].pop(),
    lambda v: v["target_arm_shared_version_differences"][0].update(source_identity_authenticated=True),
    lambda v: v["target_arm_shared_version_differences"][0].update(causal_attribution_established=True),
    lambda v: v["target_arm_shared_version_differences"][0]["by_version_field"].pop(),
    lambda v: diffs(v).update(shared_declared_version_count=999),
    lambda v: diffs(v)["relation_counts"].update(disjoint_value_sets=999),
    lambda v: diffs(v)["differing_versions"].clear(),
    lambda v: diffs(v)["differing_versions"][0].update(source_version_sha256=d("unknown")),
    lambda v: diffs(v)["differing_versions"][0].update(first_catalog_occurrence_count=0),
    lambda v: diffs(v)["differing_versions"][0].update(second_catalog_occurrence_count=999),
    lambda v: diffs(v)["differing_versions"][0].update(first_citation_pair_count=999),
    lambda v: diffs(v)["differing_versions"][0].update(second_citation_pair_count=True),
    lambda v: diffs(v)["differing_versions"][0].update(first_distinct_values=[]),
    lambda v: diffs(v)["differing_versions"][0].update(relation="identical_value_sets"),
])
def test_shared_version_difference_projection_refuses_drift(mutation):
    with pytest.raises(ValueError):
        check_changed(mutation)


def test_distinct_value_sets_can_overlap_without_being_identical():
    rows = [
        occurrence("arm-a","u1","i1","v1","one"),
        occurrence("arm-a","u2","i1","v1","two"),
        occurrence("arm-b","u1","i1","v1","two"),
        occurrence("arm-b","u2","i1","v1","three"),
    ]
    value = view(rows, ARMS[:2])
    check.check_view(value, ARMS[:2])
    assert diffs(value)["relation_counts"]["overlapping_unequal_value_sets"] == 1


def test_shared_version_with_equal_variant_sets_is_not_a_difference():
    rows = [
        occurrence(arm, unit, "i1", "v1", text)
        for arm in ARMS[:2] for unit, text in (("u1","one"),("u2","two"))
    ]
    value = view(rows, ARMS[:2])
    check.check_view(value, ARMS[:2])
    assert issue(value, 0)["affected_key_count"] == 1
    assert diffs(value)["relation_counts"]["identical_value_sets"] == 1
    assert not diffs(value)["differing_versions"]


def test_unrecognized_variant_value_refused_when_full_conflict_set_is_disclosed():
    def mutate(value):
        row = diffs(value)["differing_versions"][0]
        row["first_distinct_values"] = [d("invented text")]
    with pytest.raises(ValueError, match="invents disclosed conflict value"):
        check_changed(mutate)


def protected(rows):
    by_part = []
    for part in PARTS:
        subset = [row for row in rows if row["partition"] == part]
        by_part.append({"partition": part, **view(subset, ARMS, partition=part)})
    return {
        "by_partition": by_part,
        "cross_protected_partition_overlap": native._cross_views(rows, PARTS, "partition"),
        "cross_protected_partition_shared_version_differences": native._cross_version_conflicts(
            rows, PARTS, "partition"),
    }


def protected_example():
    return [
        occurrence("arm-a","u1","i1","v1","one",partition="qualification"),
        occurrence("arm-b","u2","i1","v1","two",partition="external",currency="expired"),
        occurrence("arm-a","u3","i1","v2","one",partition="external",pairs=0),
        occurrence("arm-c","u4","i2","v1","other",partition="qualification",pairs=0),
        occurrence("arm-a","u5","i2","v1","other",partition="external"),
    ]


def cross_overlap(payload, name, kind="catalog"):
    return payload["cross_protected_partition_overlap"][0][name][kind]


def cross_diffs(payload, field):
    return next(row for row in payload["cross_protected_partition_shared_version_differences"][0]["by_version_field"]
                if row["field"] == field)


def test_protected_native_overlap_uses_exact_disclosed_version_keys():
    value = protected(protected_example())
    for part in value["by_partition"]:
        check.check_view(part, ARMS)
    check.check_protected(value)
    assert cross_overlap(value,"source_version_overlap")["shared_distinct_key_count"] == 2
    assert cross_overlap(value,"source_version_overlap","cited_catalog")["shared_distinct_key_count"] == 1


def test_protected_empty_partition_does_not_create_overlap():
    rows = [occurrence("arm-a","u1","i1","v1","one",partition="external")]
    check.check_protected(protected(rows))
    check.check_protected(protected([]))


def test_protected_rehashed_overlap_cannot_invent_different_shared_key_count():
    value = protected(protected_example())
    row = cross_overlap(value,"source_version_overlap")
    row["shared_distinct_key_count"] -= 1
    row["first_only_key_count"] += 1
    row["second_only_key_count"] += 1
    with pytest.raises(ValueError, match="disclosed version keys"):
        check.check_protected(value)


def test_protected_cited_overlap_checked_separately_from_catalog():
    value = protected(protected_example())
    row = cross_overlap(value,"source_identity_overlap","cited_catalog")
    row["shared_distinct_key_count"] = 0
    row["first_only_key_count"] = row["first_distinct_key_count"]
    row["second_only_key_count"] = row["second_distinct_key_count"]
    with pytest.raises(ValueError, match="disclosed version keys"):
        check.check_protected(value)


def test_protected_currency_difference_cannot_be_declared_identical():
    value = protected(protected_example())
    row = cross_diffs(value,"currency_state")
    row["differing_versions"].clear()
    row["relation_counts"] = {
        "identical_value_sets": row["shared_declared_version_count"],
        "overlapping_unequal_value_sets": 0,
        "disjoint_value_sets": 0,
    }
    with pytest.raises(ValueError, match="currency difference roster"):
        check.check_protected(value)


def test_protected_exact_currency_set_cannot_be_substituted():
    value = protected(protected_example())
    row = cross_diffs(value,"currency_state")["differing_versions"][0]
    row["first_distinct_values"] = ["superseded"]
    with pytest.raises(ValueError, match="protected currency sets"):
        check.check_protected(value)


def test_protected_scope_occurrence_counts_are_not_pooled():
    value = protected(protected_example())
    row = cross_diffs(value,"text_sha256")["differing_versions"][0]
    row["first_catalog_occurrence_count"] += 1
    with pytest.raises(ValueError, match="scoped counts"):
        check.check_protected(value)


def test_protected_distinct_count_difference_cannot_be_hidden_by_equal_cardinality_claim():
    rows = [
        occurrence("arm-a","u1","i1","v1","one",partition="qualification"),
        occurrence("arm-b","u2","i1","v1","two",partition="external"),
        occurrence("arm-c","u3","i1","v1","one",partition="external"),
    ]
    value = protected(rows)
    row = cross_diffs(value,"text_sha256")
    row["differing_versions"].clear()
    row["relation_counts"] = {
        "identical_value_sets": 1, "overlapping_unequal_value_sets": 0, "disjoint_value_sets": 0,
    }
    with pytest.raises(ValueError, match="distinct-count difference missing"):
        check.check_protected(value)
