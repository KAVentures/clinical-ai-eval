"""Detached supplement metadata is checked against the original native report.

These fixtures derive real native receipts through the existing study
builders. Mutations exercise the disclosed metadata, not invented raw
clinical evidence. Successful checks establish consistency only.
"""
import copy

import pytest

from caeval import citation_retained_detached_supplements as supplement
from caeval import citation_retained_study_export as export
from caeval import citation_retained_group_integrity as integrity
from caeval import citation_retained_source_lineage as lineage
from caeval import citation_applicability as qual
from tests_unit.test_citation_retained_study_export import fixture


@pytest.fixture(scope="module",params=["matched","protected"])
def actual(request):
    _,package=fixture(request.param,selected=["group_integrity","source_lineage"])
    files=package["files"]
    return request.param,files,package["index"]


def views(actual,role):
    scope,files,_=actual
    base=files["original_report"]["payload"]
    locked=files["pre_reference_lock"]["payload"]["cells"]
    payload=files[role]["payload"]
    if scope=="matched":
        return payload,base,locked,None
    part=next(row["partition"] for row in base["by_partition"] if row["children"])
    return (next(row for row in payload["by_partition"] if row["partition"]==part),
            next(row for row in base["by_partition"] if row["partition"]==part),
            [row for row in locked if row["partition"]==part],part)


def check_integrity(actual,mutate=None):
    value,base,locked,_=views(actual,"group_integrity")
    value=copy.deepcopy(value)
    if mutate:
        mutate(value)
    supplement.check_integrity(value,base,locked)


def check_lineage(actual,mutate=None):
    value,base,locked,part=views(actual,"source_lineage")
    value=copy.deepcopy(value)
    if mutate:
        mutate(value)
    supplement.check_lineage(value,base,locked,part)


def known(v):
    return next(row for row in v["cells"] if row["plan_counts"] is not None)


def source(v):
    return next(row for row in v["cells"] if row["catalog_occurrence_count"] is not None)


def test_native_supplements_reconcile(actual):
    check_integrity(actual)
    check_lineage(actual)
    scope,files,index=actual
    supplement.check(scope,files["pre_reference_lock"]["payload"],
                     files["original_report"]["payload"],files)
    inspected=export.inspect(index,index["sha256"],files)
    assert inspected["detached_integrity_verified"]
    assert not inspected["original_bundle_independently_replayed"]


@pytest.mark.parametrize("mutate",[
    lambda v:v["cells"].pop(),
    lambda v:v["cells"].append(copy.deepcopy(v["cells"][0])),
    lambda v:known(v).update(group_id="unrelated"),
    lambda v:known(v).update(plan_sha256="0"*64),
    lambda v:known(v).update(reference_report_sha256="0"*64),
    lambda v:known(v)["plan_counts"].update(mapped_claim_count=True),
    lambda v:known(v)["plan_counts"].update(uncited_mapped_claim_count=1001),
    lambda v:known(v)["plan_counts"].update(segment_count=1001),
    lambda v:known(v)["plan_counts"].update(source_count=-1),
    lambda v:known(v)["plan_counts"].update(citation_pair_count=3001),
    lambda v:known(v)["plan_counts"]["citation_source_state_counts"].update(missing=999),
    lambda v:known(v)["plan_counts"]["semantic_evaluator_task_counts"].update(source=999),
    lambda v:known(v)["plan_counts"].update(citation_pairs_excluded_from_semantic_evaluation=999),
    lambda v:known(v)["reference_counts"]["coverage_status_counts"].update(complete=999),
    lambda v:known(v)["reference_counts"]["current_source_review_status_counts"].update(unresolved=999),
    lambda v:known(v)["reference_counts"]["mapped_claim_status_counts"].update(uncited=999),
    lambda v:known(v)["reference_counts"]["binary_reference_counts"]["source"].update(unknown=999),
    lambda v:known(v)["reference_counts"].update(missing_reviewer_count=5),
    lambda v:known(v)["events"].update(omitted_claim={"lower":2,"upper":2}),
    lambda v:v["by_target_arm"][0].update(planned_declared_group_count=999),
    lambda v:v["by_target_arm"][0]["counts_on_known_response_plans"].update(source_count=999),
    lambda v:v["matched_target_arm_diagnostics"][0].update(planned_matched_group_count=999),
])
def test_integrity_cell_counts_and_rebuilt_group_views_refuse_drift(actual,mutate):
    with pytest.raises(ValueError):
        check_integrity(actual,mutate)


def test_integrity_cell_event_bounds_are_recomputed_not_trusted(actual):
    value,base,locked,_=views(actual,"group_integrity")
    changed=copy.deepcopy(value)
    row=known(changed)
    prior=row["events"]["no_mapped_claims"]
    row["events"]["no_mapped_claims"]={"lower":1-prior["lower"],"upper":1-prior["upper"]}
    with pytest.raises(ValueError,match="cell event projection"):
        supplement.check_integrity(changed,base,locked)


def test_integrity_unknown_roster_cannot_claim_plan_counts(actual):
    value,base,locked,_=views(actual,"group_integrity")
    changed=copy.deepcopy(value)
    unknown=next((row for row in changed["cells"] if row["plan_counts"] is None),None)
    if unknown is None:
        pytest.skip("fixture partition has no missing response")
    unknown["plan_counts"]=copy.deepcopy(known(changed)["plan_counts"])
    with pytest.raises(ValueError,match="unknown detached integrity"):
        supplement.check_integrity(changed,base,locked)


@pytest.mark.parametrize("mutate",[
    lambda v:v["cells"].pop(),
    lambda v:v["cells"].append(copy.deepcopy(v["cells"][0])),
    lambda v:source(v).update(group_id="other"),
    lambda v:source(v).update(plan_sha256="0"*64),
    lambda v:source(v).update(partition="unrelated"),
    lambda v:source(v).update(catalog_occurrence_count=201),
    lambda v:source(v).update(citation_pair_count=3001),
    lambda v:source(v).update(missing_catalog_citation_pair_count=-1),
    lambda v:source(v)["catalog_currency_state_counts"].update(current_declared=999),
    lambda v:source(v)["citation_currency_state_counts"].update(current_declared=999),
    lambda v:v.update(planned_response_count=999),
    lambda v:v.update(response_plans_with_known_catalog=999),
    lambda v:v.update(responses_with_unknown_catalog=999),
    lambda v:v["response_plan_status_counts"].update(response_plan_replayed=999),
    lambda v:v["catalog_and_cited_occurrences"].update(cited_catalog_occurrence_count=999),
    lambda v:v["catalog_and_cited_occurrences"].update(distinct_response_cell_count=999),
    lambda v:v["catalog_and_cited_occurrences"].update(distinct_declared_group_count=999),
    lambda v:v["catalog_and_cited_occurrences"]["catalog_currency_state_counts"].update(current_declared=999),
    lambda v:v["catalog_and_cited_occurrences"]["citation_currency_state_counts"].update(expired=999),
    lambda v:v.update(citation_pairs_on_known_plans=999),
    lambda v:v.update(missing_catalog_citation_pair_count=999),
    lambda v:v.update(distinct_declared_source_identity_count=999),
    lambda v:v.update(distinct_declared_source_version_count=999),
    lambda v:v.update(distinct_exact_source_text_digest_count=999),
    lambda v:v["version_summaries"].pop(),
    lambda v:v["version_summaries"].append(copy.deepcopy(v["version_summaries"][0])),
    lambda v:v["version_summaries"][0].update(distinct_text_digest_count=0),
    lambda v:v["version_summaries"][0].update(source_version_sha256="invalid"),
    lambda v:v["version_summaries"][0].update(catalog_occurrence_count=999),
])
def test_lineage_disclosed_count_and_version_totals_refuse_drift(actual,mutate):
    value,_,_,_=views(actual,"source_lineage")
    if not value["version_summaries"]:
        pytest.skip("fixture has no source versions")
    with pytest.raises(ValueError):
        check_lineage(actual,mutate)


def test_missing_source_identity_presence_uses_disclosed_catalog_identity(actual):
    value,_,_,_=views(actual,"source_lineage")
    if not value["missing_catalog_cited_identities"]:
        pytest.skip("fixture contains no missing catalog references in this partition")
    def mutate(v):
        row=v["missing_catalog_cited_identities"][0]
        row["present_in_another_retained_catalog_in_this_view"]=not row["present_in_another_retained_catalog_in_this_view"]
    with pytest.raises(ValueError,match="identity presence"):
        check_lineage(actual,mutate)


def test_missing_source_identity_total_must_equal_disclosed_missing_pairs(actual):
    value,_,_,_=views(actual,"source_lineage")
    if not value["missing_catalog_cited_identities"]:
        pytest.skip("fixture contains no missing catalog references in this partition")
    with pytest.raises(ValueError):
        check_lineage(actual,lambda v:v["missing_catalog_cited_identities"].clear())


def test_supplements_agree_on_exact_cell_source_and_citation_counts(actual):
    i,_,_,_=views(actual,"group_integrity")
    l,_,_,_=views(actual,"source_lineage")
    supplement._cross_check(i,l)
    changed=copy.deepcopy(l)
    source(changed)["catalog_occurrence_count"]+=1
    with pytest.raises(ValueError,match="count denominator"):
        supplement._cross_check(i,changed)


def test_supplements_agree_on_current_and_noncurrent_currency_counts(actual):
    i,_,_,_=views(actual,"group_integrity")
    l,_,_,_=views(actual,"source_lineage")
    changed=copy.deepcopy(l)
    source(changed)["citation_currency_state_counts"]["expired"]+=1
    with pytest.raises(ValueError,match="citation currency"):
        supplement._cross_check(i,changed)


def test_omitted_supplements_do_not_create_empty_favorable_diagnostics(actual):
    scope,files,_=actual
    original=files["original_report"]["payload"]
    locked=files["pre_reference_lock"]["payload"]
    supplement.check(scope,locked,original,{})
    supplement.check(scope,locked,original,{"group_integrity":files["group_integrity"]})
    supplement.check(scope,locked,original,{"source_lineage":files["source_lineage"]})


def test_native_export_reaches_lineage_details_for_every_view(actual, monkeypatch):
    scope, files, index = actual
    visited = []
    protected = []
    original = supplement.lineage_details.check_view
    cross = supplement.lineage_details.check_protected

    def track(view, arms):
        visited.append(view.get("partition"))
        return original(view, arms)

    def track_cross(payload):
        protected.append(1)
        return cross(payload)

    monkeypatch.setattr(supplement.lineage_details, "check_view", track)
    monkeypatch.setattr(supplement.lineage_details, "check_protected", track_cross)
    result = export.inspect(index, index["sha256"], files)
    assert result["detached_integrity_verified"]
    if scope == "matched":
        assert visited == [None]
        assert not protected
    else:
        assert set(visited) == {row["partition"] for row in files["source_lineage"]["payload"]["by_partition"]}
        assert protected == [1]


def test_lineage_issue_count_drift_reaches_supplement_dispatch(actual):
    scope, files, _ = actual
    changed = copy.deepcopy(files["source_lineage"])
    payload = changed["payload"]
    view = payload if scope == "matched" else payload["by_partition"][0]
    view["lineage_issues"][0]["affected_key_count"] += 1
    with pytest.raises(ValueError, match="issue count differs"):
        supplement.check(scope, files["pre_reference_lock"]["payload"],
                         files["original_report"]["payload"], {"source_lineage": changed})


def test_lineage_omission_never_triggers_detail_checks(actual, monkeypatch):
    scope, files, _ = actual
    monkeypatch.setattr(supplement.lineage_details, "check_view",
                        lambda *a: pytest.fail("omitted lineage component inspected"))
    monkeypatch.setattr(supplement.lineage_details, "check_protected",
                        lambda *a: pytest.fail("omitted lineage component inspected"))
    supplement.check(scope, files["pre_reference_lock"]["payload"],
                     files["original_report"]["payload"], {"group_integrity": files["group_integrity"]})
