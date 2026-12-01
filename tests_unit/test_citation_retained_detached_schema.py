"""Native /1 structural profiles must not silently accept new payload fields.

These checks concern declared transport shape. They are not a privacy
scanner, proof of authorship, or a clinical validation gate.
"""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_detached_schema as schema
from caeval import citation_retained_study_export as export
from caeval import citation_retained_study_bundle_cli as cli
from caeval import citation_private_directory as private
from tests_unit.test_citation_retained_study_export import fixture, reseal_file
from tests_unit.test_citation_indexed_member_validation import read_trace


@pytest.fixture(scope="module",params=["matched","protected"])
def actual(request):
    _,package=fixture(request.param)
    return request.param,package


ROLE_NAMES=("pre_reference_lock","handoff_design","original_report",
            "source_lineage","group_routing","group_integrity","handoff")


def check(actual,role,mutate=None):
    scope,package=actual
    value=copy.deepcopy(package["files"][role])
    if mutate:
        mutate(value["payload"])
    schema.check(scope,role,value)


def partition_view(scope,payload):
    if scope=="matched":
        return payload
    return next((row for row in payload["by_partition"] if row.get("children")),
                payload["by_partition"][0])


def test_native_exact_field_profiles_accept_every_real_receipt(actual):
    scope,package=actual
    for role,value in package["files"].items():
        schema.check(scope,role,value)


@pytest.mark.parametrize("role",ROLE_NAMES)
def test_unknown_top_level_receipt_extension_refused(actual,role):
    with pytest.raises(ValueError,match="field roster"):
        check(actual,role,lambda p:p.update(unapproved_extension={"text":"synthetic"}))


@pytest.mark.parametrize("role",ROLE_NAMES)
def test_missing_required_native_field_refused(actual,role):
    with pytest.raises(ValueError,match="field roster"):
        check(actual,role,lambda p:p.pop("cohort_design_sha256"))


@pytest.mark.parametrize("role",["pre_reference_lock","original_report","handoff",
                                 "group_routing","group_integrity","source_lineage"])
def test_missing_authority_flag_cannot_be_interpreted_as_false(actual,role):
    with pytest.raises(ValueError,match="field roster"):
        check(actual,role,lambda p:p.pop("clinical_validation"))


@pytest.mark.parametrize("role",["pre_reference_lock","original_report","handoff",
                                 "group_routing","group_integrity","source_lineage"])
@pytest.mark.parametrize("value",[True,0,1,None,"false"])
def test_authority_flag_requires_exact_native_boolean(actual,role,value):
    with pytest.raises(ValueError):
        check(actual,role,lambda p:p.update(clinical_validation=value))


@pytest.mark.parametrize("role",ROLE_NAMES)
def test_schema_profile_requires_canonical_design_commitment(actual,role):
    with pytest.raises(ValueError):
        check(actual,role,lambda p:p.update(cohort_design_sha256="not a digest"))


@pytest.mark.parametrize("role",["source_lineage","group_routing","group_integrity"])
def test_supplement_boundary_limitations_cannot_be_replaced(actual,role):
    with pytest.raises(ValueError,match="boundary metadata"):
        check(actual,role,lambda p:p.update(limitations=["Synthetic unrelated claim"]))


@pytest.mark.parametrize("role",["group_integrity","source_lineage","handoff"])
def test_restricted_classification_is_not_a_public_export_claim(actual,role):
    with pytest.raises(ValueError):
        check(actual,role,lambda p:p.update(classification="public"))


@pytest.mark.parametrize("mutate",[
    lambda row:row.update(unapproved_extension=True),
    lambda row:row.pop("planned_task_counts"),
    lambda row:row.pop("reference_report_sha256"),
    lambda row:row.pop("group_id"),
])
def test_original_child_row_schema_is_exact(actual,mutate):
    scope,_=actual
    def changed(p):
        view=partition_view(scope,p)
        mutate(view["children"][0])
    with pytest.raises(ValueError,match="field roster"):
        check(actual,"original_report",changed)


@pytest.mark.parametrize("field",schema.SUMMARY_FIELDS)
def test_original_summary_requires_all_native_denominator_fields(actual,field):
    scope,_=actual
    def changed(p):
        partition_view(scope,p)["overall"].pop(field)
    with pytest.raises(ValueError,match="field roster"):
        check(actual,"original_report",changed)


@pytest.mark.parametrize("field",["planned_response_count","known_task_roster_response_count"])
@pytest.mark.parametrize("value",[True,-1,None,"1",1.0,10**9])
def test_original_summary_requires_bounded_exact_integer_denominator(actual,field,value):
    scope,_=actual
    def changed(p):
        partition_view(scope,p)["overall"][field]=value
    with pytest.raises(ValueError):
        check(actual,"original_report",changed)


@pytest.mark.parametrize("field",[
    "evaluator_results_on_known_task_rosters","policy_results_on_known_task_rosters",
    "artifact_inventory_by_evaluator",
])
def test_nested_summary_row_cannot_carry_extra_metadata(actual,field):
    scope,_=actual
    def changed(p):
        partition_view(scope,p)["overall"][field][0]["unexpected"]=True
    with pytest.raises(ValueError,match="field roster"):
        check(actual,"original_report",changed)


def test_native_summary_arm_list_cannot_be_empty_or_single(actual):
    scope,_=actual
    def changed(p):
        view=partition_view(scope,p)
        view["by_arm"]=view["by_arm"][:1]
    with pytest.raises(ValueError):
        check(actual,"original_report",changed)


def test_handoff_design_spec_remains_native(actual):
    with pytest.raises(ValueError):
        check(actual,"handoff_design",lambda p:p["spec"].update(unexpected=True))


def test_handoff_component_row_rejects_extension(actual):
    with pytest.raises(ValueError,match="field roster"):
        check(actual,"handoff",lambda p:p["components"][0].update(unexpected=True))


def test_handoff_component_roster_cannot_omit_missing_required_item(actual):
    with pytest.raises(ValueError):
        check(actual,"handoff",lambda p:p["components"].pop())


@pytest.mark.parametrize("role",["pre_reference_lock","original_report","source_lineage",
                                 "group_routing","group_integrity"])
def test_protected_native_partition_view_roster_order_is_exact(actual,role):
    scope,_=actual
    if scope!="protected":
        pytest.skip("protected partition profile")
    with pytest.raises(ValueError,match="partition order"):
        check(actual,role,lambda p:p["by_partition"].reverse())


@pytest.mark.parametrize("role",["pre_reference_lock","original_report","source_lineage",
                                 "group_routing","group_integrity"])
def test_protected_partition_view_cannot_carry_unknown_extension(actual,role):
    scope,_=actual
    if scope!="protected":
        pytest.skip("protected partition profile")
    with pytest.raises(ValueError,match="field roster"):
        check(actual,role,lambda p:p["by_partition"][0].update(unexpected=True))


@pytest.mark.parametrize("role",["original_report","group_integrity","group_routing"])
def test_protected_clear_metadata_must_not_be_truthy_integer(actual,role):
    scope,_=actual
    if scope!="protected":
        pytest.skip("protected diagnostics")
    with pytest.raises(ValueError,match="must be Boolean"):
        check(actual,role,lambda p:p.update(declared_split_metadata_checks_clear=1))


@pytest.mark.parametrize("role",["original_report","group_integrity","group_routing"])
def test_protected_diagnostic_flag_must_be_exact_inverse_of_clear_flag(actual,role):
    scope,_=actual
    if scope!="protected":
        pytest.skip("protected diagnostics")
    with pytest.raises(ValueError,match="separation diagnostic"):
        check(actual,role,lambda p:p.update(
            diagnostic_only_due_to_detected_or_unknown_split_metadata=p["declared_split_metadata_checks_clear"]))


def routing_view(scope,p):
    return p if scope=="matched" else p["by_partition"][0]


@pytest.mark.parametrize("mutate",[
    lambda view:view["by_target_arm"][0].update(unexpected=True),
    lambda view:view["by_target_arm"][0]["domains"].update(other={}),
    lambda view:view["by_target_arm"][0]["domains"]["combined"].update(unexpected=True),
    lambda view:view["by_target_arm"][0]["domains"]["combined"]["policy_results"][0].update(unexpected=True),
    lambda view:view["by_target_arm"][0]["domains"]["combined"]["policy_results"][0]["events"][0].update(unexpected=True),
    lambda view:view["matched_target_arm_diagnostics"][0].update(unexpected=True),
    lambda view:view["matched_target_arm_diagnostics"][0]["domains"]["coverage"][0].update(unexpected=True),
    lambda view:view["matched_target_arm_diagnostics"][0]["domains"]["coverage"][0]["events"][0].update(unexpected=True),
])
def test_routing_nested_projection_has_fixed_native_schema(actual,mutate):
    scope,_=actual
    with pytest.raises(ValueError,match="field roster"):
        check(actual,"group_routing",lambda p:mutate(routing_view(scope,p)))


def test_routing_paired_policy_events_have_fixed_native_schema(actual):
    scope,package=actual
    def changed(p):
        domain=routing_view(scope,p)["by_target_arm"][0]["domains"]["combined"]
        if not domain["paired_policy_results"]:
            pytest.skip("fixture has a single policy")
        domain["paired_policy_results"][0]["events"][0]["unexpected"]=True
    with pytest.raises(ValueError,match="field roster"):
        check(actual,"group_routing",changed)


@pytest.mark.parametrize("role",["pre_reference_lock","handoff_design","source_lineage","original_report"])
def test_resealed_unknown_field_rejected_before_later_receipt_reads(actual,role,tmp_path,monkeypatch):
    _,package=actual
    index,files=reseal_file(package,role,lambda p:p.update(unexpected=True))
    tmp_path.chmod(0o700)
    path=tmp_path/"export"
    private.publish_indexed_directory(path,files,index,cli.MAX_DIRECTORY_BYTES)
    trace=read_trace(monkeypatch)
    with pytest.raises(ValueError,match="field roster"):
        cli._read_export(path,index["sha256"])
    order=[name for name in export.MEMBER_ORDER if name in files]
    assert trace==["index.json",*[name+".json" for name in order[:order.index(role)+1]]]


def test_unrecognized_role_is_not_an_extensible_arbitrary_payload(actual):
    scope,_=actual
    with pytest.raises(ValueError,match="unknown detached native role"):
        schema.check(scope,"unknown",{"payload":{}})


def test_original_report_fixed_limitation_text_is_checked(actual):
    with pytest.raises(ValueError,match="boundary metadata"):
        check(actual,"original_report",lambda p:p["limitations"].append("Additional assertion."))


def test_matched_lock_fixed_limitation_text_is_checked(actual):
    scope,_=actual
    if scope!="matched":
        pytest.skip("protected lock does not carry a limitation list")
    with pytest.raises(ValueError,match="boundary metadata"):
        check(actual,"pre_reference_lock",lambda p:p["limitations"].reverse())


def test_native_limitation_list_is_not_a_mutable_global(actual):
    scope,package=actual
    from caeval import citation_retained_study_bundle as bundle

    producer=bundle.retained if scope=="matched" else bundle.protected
    p=copy.deepcopy(package["files"]["original_report"]["payload"])
    before=producer.REPORT_LIMITATIONS
    assert tuple(p["limitations"])==before
    p["limitations"].append("Mutated copy.")
    assert producer.REPORT_LIMITATIONS==before
    with pytest.raises(ValueError,match="boundary metadata"):
        schema.check(scope,"original_report",{"payload":p})


def test_matched_lock_producer_limitation_constants_match_native_receipt(actual):
    scope,package=actual
    if scope!="matched":
        pytest.skip("matched lock only")
    from caeval import citation_retained_study_bundle as bundle
    assert tuple(package["files"]["pre_reference_lock"]["payload"]["limitations"])==bundle.retained.STAGE_LIMITATIONS


def test_original_child_response_order_is_native(actual):
    scope,_=actual
    def changed(p):
        view=partition_view(scope,p)
        assert len(view["children"])>=2
        view["children"].reverse()
    with pytest.raises(ValueError,match="child response order"):
        check(actual,"original_report",changed)


@pytest.mark.parametrize("field",["comparison_report_sha256","paired_report_sha256","policy_report_sha256"])
def test_distinct_native_child_roles_cannot_share_a_commitment(actual,field):
    scope,_=actual
    def changed(p):
        view=partition_view(scope,p)
        row=next(r for r in view["children"] if r["planned_task_counts"] is not None)
        other=next(k for k in ("comparison_report_sha256","paired_report_sha256","policy_report_sha256") if k!=field)
        row[field]=row[other]
    with pytest.raises(ValueError,match="child receipt pin reused"):
        check(actual,"original_report",changed)


def test_native_child_receipt_pin_cannot_be_reused_in_another_cell(actual):
    scope,_=actual
    def changed(p):
        views=[p] if scope=="matched" else p["by_partition"]
        rows=[r for v in views for r in v["children"] if r["planned_task_counts"] is not None]
        if len(rows)<2:
            pytest.skip("fixture requires two replayed response plans")
        rows[1]["comparison_report_sha256"]=rows[0]["comparison_report_sha256"]
    with pytest.raises(ValueError,match="child receipt pin reused"):
        check(actual,"original_report",changed)


@pytest.mark.parametrize("field",[
    "evaluator_results_on_known_task_rosters","policy_results_on_known_task_rosters",
    "artifact_inventory_by_evaluator",
])
def test_native_summary_identity_order_is_canonical(actual,field):
    scope,_=actual
    def changed(p):
        rows=partition_view(scope,p)["overall"][field]
        if len(rows)<2:
            pytest.skip("fixture has a single identity")
        rows.reverse()
    with pytest.raises(ValueError,match="summary identity order"):
        check(actual,"original_report",changed)


def test_native_summary_identity_cannot_repeat(actual):
    scope,_=actual
    def changed(p):
        rows=partition_view(scope,p)["overall"]["artifact_inventory_by_evaluator"]
        rows.append(copy.deepcopy(rows[0]))
    with pytest.raises(ValueError,match="summary identity order"):
        check(actual,"original_report",changed)
