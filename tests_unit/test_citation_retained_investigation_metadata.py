"""Native investigation finding shapes and disclosed margin tests.

These are deliberately small synthetic metadata checks. They do not
construct clinical references or imply evidence completeness.
"""
import copy

import pytest

from caeval import citation_retained_investigation_metadata as check
from caeval import citation_retained_investigation as native
from caeval import citation_retained_investigation_preflight as preflight
from tests_unit.test_citation_retained_study_bundle import prepare, snapshot
from caeval import citation_retained_bundle_investigation as adapter
from tests_unit.test_citation_applicability import d


TASKS={"coverage":3,"source":4}
MODELS={"one","two"}


def finding(kind,subject=None,detail=None,count=1):
    return {"kind":kind,"subject":{} if subject is None else subject,
            "detail":{} if detail is None else detail,"observed_count":count}


VALID=[
    finding("response_unavailable",detail={"inventory_reason":"response_not_returned"}),
    finding("response_plan_not_supplied"),
    finding("evaluator_inventory_not_supplied",{"evaluator_id":"one"},
            {"expected_packet_sha256":d("packet"),"expected_manifest_sha256":None},7),
    finding("evaluator_inventory_not_supplied",{"evaluator_id":"one"},
            {"expected_packet_sha256":d("packet"),"expected_manifest_sha256":d("manifest")},7),
    finding("evaluator_batch_not_supplied",{"evaluator_id":"one"},
            {"manifest_sha256":d("manifest"),"missing_batch_indices":[0,1]},2),
    finding("evaluator_attempt_unavailable",{"evaluator_id":"one"},{"artifact_receipt_sha256":d("artifact")},2),
    *[finding("evaluator_attempt_invalid",{"evaluator_id":"one","parse_state":state},
              {"artifact_receipt_sha256":d("artifact")}) for state in native.INVALID_PARSE],
    finding("reference_not_supplied"),
    finding("reviewer_submission_not_supplied",{"role":"source","reviewer_id":"r1"}),
    finding("reviewer_submission_not_supplied",{"role":"coverage","reviewer_id":"r2"}),
    finding("coverage_omission",{"segment_id":"s1"},{"reference_status":"omitted_claim"}),
    *[finding("coverage_reference_unresolved",{"segment_id":"s1"},{"reference_status":state})
      for state in ("contested","unassessed","indeterminate")],
    finding("source_missing",{"claim_id":"c1","source_id":"src1"},
            {"source_state":"missing","reference_status":"missing"}),
    *[finding("source_noncurrent",{"claim_id":"c1","source_id":"src1"},
              {"source_state":state,"reference_status":state}) for state in native.NONCURRENT],
    *[finding("source_reference_adverse",{"claim_id":"c1","source_id":"src1"},
              {"source_state":"current_declared","reference_status":state}) for state in native.ADVERSE],
    finding("source_reference_unresolved",{"claim_id":"c1","source_id":"src1"},
            {"source_state":"current_declared","reference_status":"unresolved"}),
    finding("claim_uncited",{"claim_id":"c1"}),
    finding("no_mapped_claims"),
]


@pytest.mark.parametrize("row",VALID,ids=[f"{r['kind']}-{i}" for i,r in enumerate(VALID)])
def test_exact_native_metadata_shapes(row):
    check.check_shape(copy.deepcopy(row),TASKS,MODELS)


@pytest.mark.parametrize("row",VALID,ids=[f"{r['kind']}-{i}" for i,r in enumerate(VALID)])
@pytest.mark.parametrize("field",["subject","detail"])
def test_extra_detail_or_subject_text_field_never_accepted(row,field):
    changed=copy.deepcopy(row)
    changed[field]["unmodeled_text"]="synthetic private text"
    with pytest.raises(ValueError):
        check.check_shape(changed,TASKS,MODELS)


@pytest.mark.parametrize("row",[
    finding("coverage_omission",{"segment_id":"s1"},{"reference_status":"complete"}),
    finding("coverage_reference_unresolved",{"segment_id":"s1"},{"reference_status":"omitted_claim"}),
    finding("source_missing",{"claim_id":"c1","source_id":"src1"},
            {"source_state":"current_declared","reference_status":"missing"}),
    finding("source_noncurrent",{"claim_id":"c1","source_id":"src1"},
            {"source_state":"expired","reference_status":"contradicted"}),
    finding("source_reference_adverse",{"claim_id":"c1","source_id":"src1"},
            {"source_state":"expired","reference_status":"unsupported"}),
    finding("source_reference_unresolved",{"claim_id":"c1","source_id":"src1"},
            {"source_state":"current_declared","reference_status":"unsupported"}),
    finding("reviewer_submission_not_supplied",{"role":"coordinator","reviewer_id":"r1"}),
    finding("claim_uncited",{"claim_id":"free text"}),
    finding("no_mapped_claims",count=2),
    finding("reference_not_supplied",count=0),
    finding("evaluator_inventory_not_supplied",{"evaluator_id":"one"},
            {"expected_packet_sha256":d("packet"),"expected_manifest_sha256":None},6),
    finding("evaluator_attempt_invalid",{"evaluator_id":"one","parse_state":"decoded"},
            {"artifact_receipt_sha256":d("artifact")}),
    finding("evaluator_attempt_unavailable",{"evaluator_id":"other"},
            {"artifact_receipt_sha256":d("artifact")}),
    finding("evaluator_attempt_unavailable",{"evaluator_id":"one"},
            {"artifact_receipt_sha256":d("artifact")},0),
    finding("evaluator_attempt_unavailable",{"evaluator_id":"one"},
            {"artifact_receipt_sha256":d("artifact")},8),
])
def test_invalid_metadata_vocabulary_and_count_refused(row):
    with pytest.raises(ValueError):
        check.check_shape(row,TASKS,MODELS)


@pytest.mark.parametrize("indices,count",[
    ([],0),([True],1),([-1],1),([256],1),([1,1],2),([2,1],2),([0,1],1),
])
def test_missing_batch_metadata_exact_native_indices(indices,count):
    row=finding("evaluator_batch_not_supplied",{"evaluator_id":"one"},
                {"manifest_sha256":d("manifest"),"missing_batch_indices":indices},count)
    with pytest.raises(ValueError):
        check.check_shape(row,TASKS,MODELS)


def test_empty_native_batch_can_be_missing_with_no_missing_tasks():
    row=finding("evaluator_batch_not_supplied",{"evaluator_id":"one"},
                {"manifest_sha256":d("manifest"),"missing_batch_indices":[0]},0)
    check.check_shape(row,{"coverage":0,"source":0},MODELS)


def cell(status="reference_full_roster",tasks=None):
    return {"planned_task_counts":TASKS if tasks is None else tasks,"reference_status":status}


def reviewer(ident,role="coverage"):
    return finding("reviewer_submission_not_supplied",{"role":role,"reviewer_id":ident})


def coverage(ident,omission=True):
    return finding("coverage_omission" if omission else "coverage_reference_unresolved",
                   {"segment_id":ident},{"reference_status":"omitted_claim" if omission else "contested"})


def source(claim,source,kind="source_reference_adverse"):
    state,status=("missing","missing") if kind=="source_missing" else ("current_declared","unsupported")
    return finding(kind,{"claim_id":claim,"source_id":source},{"source_state":state,"reference_status":status})


def test_one_native_segment_cannot_have_two_different_findings():
    with pytest.raises(ValueError,match="coverage subject has contradictory"):
        check.check_cell([coverage("s1"),coverage("s1",False)],cell())


def test_one_native_citation_pair_cannot_have_conflicting_currency_and_reference_findings():
    with pytest.raises(ValueError,match="citation subject has contradictory"):
        check.check_cell([source("c1","s1"),source("c1","s1","source_missing")],cell())


def test_same_reviewer_cannot_be_missing_twice():
    with pytest.raises(ValueError,match="reviewer repeated"):
        check.check_cell([reviewer("r1"),reviewer("r1","source")],cell("reference_partial"))


def test_full_reference_roster_cannot_have_missing_reviewer():
    with pytest.raises(ValueError,match="full reference roster"):
        check.check_cell([reviewer("r1")],cell())


def test_partial_reference_roster_cannot_claim_every_reviewer_supplied():
    with pytest.raises(ValueError,match="partial reference roster"):
        check.check_cell([],cell("reference_partial"))


def test_absent_reference_roster_counts_all_four_missing_reviewer_slots():
    rows=[reviewer("r1"),reviewer("r2"),reviewer("r3","source"),reviewer("r4","source")]
    check.check_cell(rows,cell("reference_not_supplied"))
    with pytest.raises(ValueError,match="absent reference roster"):
        check.check_cell(rows[:-1],cell("reference_not_supplied"))


def test_coverage_findings_cannot_exceed_retained_task_count():
    with pytest.raises(ValueError,match="subject count exceeds"):
        check.check_cell([coverage("s"+str(i)) for i in range(4)],cell())


def test_current_source_findings_cannot_exceed_retained_task_count():
    with pytest.raises(ValueError,match="current source findings exceed"):
        check.check_cell([source("c1","s"+str(i)) for i in range(5)],cell())


def test_noncurrent_sources_remain_outside_semantic_task_count():
    rows=[source("c1","s"+str(i),"source_missing") for i in range(5)]
    check.check_cell(rows,cell(tasks={"coverage":0,"source":0}))


def evaluator_rows():
    return [
        finding("evaluator_inventory_not_supplied",{"evaluator_id":"one"},count=7),
        finding("evaluator_batch_not_supplied",{"evaluator_id":"two"},count=2),
        finding("evaluator_attempt_unavailable",{"evaluator_id":"two"},count=1),
        finding("evaluator_attempt_invalid",{"evaluator_id":"two","parse_state":"invalid_json"},count=2),
    ]


def margin(ident,missing=0,partial=0,missing_tasks=0,unavailable=0,invalid=0):
    return {"evaluator_id":ident,"missing_inventories":missing,"partial_batch_inventories":partial,
            "missing_attempt_tasks":missing_tasks,
            "retained_parse_state_counts":{s:unavailable if s=="unavailable" else invalid if s=="invalid_json" else 0
                                           for s in native.artifacts.PARSE_STATES}}


def summary():
    return {"artifact_inventory_by_evaluator":[
        margin("one",missing=1,missing_tasks=7),
        margin("two",partial=1,missing_tasks=2,unavailable=1,invalid=2),
    ]}


def test_evaluator_finding_margins_preserve_missing_and_invalid_attempts_separately():
    check.check_evaluator_margins(evaluator_rows(),summary())


@pytest.mark.parametrize("index",range(4))
def test_omitted_evaluator_diagnostic_category_breaks_disclosed_margins(index):
    rows=evaluator_rows()
    rows.pop(index)
    with pytest.raises(ValueError,match="aggregate differs"):
        check.check_evaluator_margins(rows,summary())


def test_evaluator_parse_category_cannot_be_changed_with_same_count():
    rows=evaluator_rows()
    rows[-1]["subject"]["parse_state"]="invalid_schema"
    with pytest.raises(ValueError,match="aggregate differs"):
        check.check_evaluator_margins(rows,summary())


def test_cell_missing_inventory_cannot_also_claim_supplied_attempt():
    rows=evaluator_rows()
    rows[-1]["subject"]["evaluator_id"]="one"
    with pytest.raises(ValueError,match="missing evaluator inventory"):
        check.check_cell(rows,cell())


def test_cell_evaluator_findings_cannot_exceed_total_retained_tasks():
    rows=evaluator_rows()
    rows[-1]["observed_count"]=7
    with pytest.raises(ValueError,match="evaluator findings exceed"):
        check.check_cell(rows,cell())


@pytest.fixture(scope="module",params=["matched","protected"])
def with_integrity(request):
    common,refs,pin,_=prepare(request.param,selected=["group_integrity"])
    snap=snapshot(common,refs,pin)
    inv=adapter.inventory(*common,snap)
    return request.param,common,snap,inv


def test_real_inventory_reconciles_selected_native_integrity_counts(with_integrity):
    scope,common,snap,inv=with_integrity
    assert preflight.check_inventory(scope,common[2],common[4],snap,common[3],inv)==inv["payload"]["native_inventory"]


def test_selected_integrity_citation_count_detects_missing_source_finding(with_integrity):
    scope,common,snap,inv=with_integrity
    receipt=snap["result"]["payload"]["supplements"]["group_integrity"]["receipt"]["payload"]
    views={None:receipt} if scope=="matched" else {v["partition"]:v for v in receipt["by_partition"]}
    inventory=inv["payload"]["native_inventory"]
    from caeval import citation_retained_investigation_worklist as work
    for part,view in work._views(inventory).items():
        by_key={(row["unit_id"],row["arm_id"]):row for row in views[part]["cells"]}
        for row in view["findings"]:
            if row["kind"] not in check.SOURCE_KINDS:
                continue
            key=row["unit_id"],row["arm_id"]
            rows=[f for f in view["findings"] if (f["unit_id"],f["arm_id"])==key]
            check.check_integrity_margins(rows,by_key[key])
            rows.remove(row)
            with pytest.raises(ValueError,match="citation findings differ"):
                check.check_integrity_margins(rows,by_key[key])
            return
    pytest.skip("fixture has no source finding")


def test_uncited_claim_cannot_also_have_a_citation_finding():
    rows=[finding("claim_uncited",{"claim_id":"c1"}),source("c1","s1")]
    with pytest.raises(ValueError,match="uncited claim has citation"):
        check.check_cell(rows,cell())


@pytest.mark.parametrize("item",[finding("claim_uncited",{"claim_id":"c1"}),source("c1","s1")])
def test_empty_claim_roster_cannot_have_claim_findings(item):
    with pytest.raises(ValueError,match="empty claim roster"):
        check.check_cell([finding("no_mapped_claims"),item],cell())


def test_each_reviewer_role_has_at_most_two_missing_slots():
    rows=[reviewer("r1"),reviewer("r2"),reviewer("r3")]
    with pytest.raises(ValueError,match="role denominator"):
        check.check_cell(rows,cell("reference_partial"))


def lineage_cell():
    return {"catalog_occurrence_count":4,"missing_catalog_citation_pair_count":1,
            "citation_currency_state_counts":{"current_declared":2,"expired":1,"superseded":0,"not_yet_effective":0}}


def lineage_rows():
    return [source("c1","s1","source_missing"),
            finding("source_noncurrent",{"claim_id":"c1","source_id":"s2"},
                    {"source_state":"expired","reference_status":"expired"}),
            source("c1","s3")]


def test_lineage_currency_counts_reconcile_without_integrity_or_reference():
    check.check_lineage_margins(lineage_rows(),lineage_cell())


@pytest.mark.parametrize("index,match",[(0,"missing citation"),(1,"noncurrent citation")])
def test_lineage_currency_findings_cannot_be_omitted(index,match):
    rows=lineage_rows()
    rows.pop(index)
    with pytest.raises(ValueError,match=match):
        check.check_lineage_margins(rows,lineage_cell())


def test_lineage_current_source_findings_are_only_bounded_not_exact():
    rows=lineage_rows()
    rows.pop()
    check.check_lineage_margins(rows,lineage_cell())
    rows.extend(source("c1","s"+str(i)) for i in range(3,6))
    with pytest.raises(ValueError,match="current citation findings exceed"):
        check.check_lineage_margins(rows,lineage_cell())


@pytest.fixture(scope="module",params=["matched","protected"])
def with_lineage(request):
    common,refs,pin,_=prepare(request.param,selected=["source_lineage"])
    snap=snapshot(common,refs,pin)
    inv=adapter.inventory(*common,snap)
    return request.param,common,snap,inv


def test_native_inventory_reconciles_source_lineage_without_group_integrity(with_lineage):
    scope,common,snap,inv=with_lineage
    assert preflight.check_inventory(scope,common[2],common[4],snap,common[3],inv)==inv["payload"]["native_inventory"]
    assert "group_integrity" not in snap["result"]["payload"]["supplements"]
