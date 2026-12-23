"""Retained source lineage: exact declared identities, version conflicts and missing catalogs."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cohort as cohort
from caeval import citation_evaluator_cohort_retained as retained
from caeval import citation_protected_retained_cohort as protected
from caeval import citation_retained_source_lineage as lineage
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_evaluator_cohort_retained import setup
from tests_unit.test_citation_protected_retained_cohort import setup as protected_setup


def fixture(mutate=None, key=("one","a"), drop=None):
    common,plans,evidence=setup()
    if mutate is not None:
        row=next(p for p in plans if cohort._key(p)==key)
        raw=copy.deepcopy(row["plan"]["payload"])
        mutate(raw)
        row["plan"]=qual.freeze(raw)
        cells=copy.deepcopy(common[2]["payload"]["cells"])
        next(c for c in cells if cohort._key(c)==key)["plan_sha256"]=row["plan"]["sha256"]
        inventory=cohort.freeze_inventory(common[0],common[1],cells)
        common=(*common[:2],inventory,inventory["sha256"],*common[4:])
    if drop is not None:
        plans=[p for p in plans if cohort._key(p)!=drop]
    lock=retained.lock(*common,plans,[])
    return (*common,plans,[],lock,lock["sha256"])


def run(args):
    receipt=lineage.report(*args)
    assert lineage.verify(*args,receipt,receipt["sha256"])==receipt
    return receipt["payload"]


def issue(q,index):
    return next(row for row in q["lineage_issues"] if row["issue"]==lineage.ISSUES[index])


def change_text(raw):
    source=raw["pack"]["sources"][0]
    source["text"]+=" Changed declared bytes."
    raw["source_metadata"][0]["text_sha256"]=d(source["text"])


def change_provenance(raw):
    raw["source_metadata"][0]["provenance_sha256"]=d("different provenance")


def change_validity(raw):
    raw["source_metadata"][0]["expires_on"]="2028-01-01"


def change_currency(raw):
    raw["pack"]["sources"][0]["status"]="superseded"


def change_version(raw):
    raw["pack"]["sources"][0]["version"]="new-version"
    raw["source_metadata"][0]["source_version"]="new-version"


def change_identity(raw):
    source=raw["pack"]["sources"][0]
    original=source["source_id"]
    source["source_id"]="alias-a"
    raw["source_metadata"][0]["source_id"]="alias-a"
    for claim in raw["pack"]["claims"]:
        claim["cited_source_ids"]=["alias-a" if sid==original else sid
                                  for sid in claim["cited_source_ids"]]


def remove_source(raw):
    raw["pack"]["sources"].pop(0)
    raw["source_metadata"].pop(0)


def test_reference_free_baseline_keeps_missing_and_unused_catalogs_separate():
    q=run(fixture())
    assert q["planned_response_count"]==6
    assert q["response_plans_with_known_catalog"]==5
    assert q["responses_with_unknown_catalog"]==1
    assert q["distinct_declared_source_identity_count"]==2
    assert q["distinct_declared_source_version_count"]==2
    assert q["distinct_exact_source_text_digest_count"]==2
    assert q["catalog_and_cited_occurrences"]["catalog_occurrence_count"]==10
    assert q["catalog_and_cited_occurrences"]["cited_catalog_occurrence_count"]==10
    assert q["citation_pairs_on_known_plans"]==11
    assert q["missing_catalog_citation_pair_count"]==1
    assert q["missing_pairs_with_identity_absent_from_all_known_catalogs_in_view"]==1
    assert q["missing_pairs_with_identity_present_elsewhere_in_view"]==0
    assert all(row["affected_key_count"]==0 for row in q["lineage_issues"])
    assert all(row["distinct_declared_group_count"]==2 for row in q["version_summaries"])
    assert all(row["distinct_target_arm_count"]==2 for row in q["version_summaries"])
    assert q["target_arm_overlap"][0]["source_version_overlap"]["catalog"]["shared_distinct_key_count"]==2
    for field in ("reference_labels_consumed","actual_retrieval_verified","publisher_authenticity_verified",
                  "source_identity_authenticated","contamination_excluded","clinical_validation","deployment_authorized"):
        assert not q[field]
    encoded=qual.canonical(q)
    for raw in (b"Synthetic action",b"Synthetic evidence",b"ref-a",b"ref-b"):
        assert raw not in encoded


@pytest.mark.parametrize("mutate,index",[
    (change_text,0),(change_provenance,1),(change_validity,2),(change_currency,3),
])
def test_same_version_conflicts_have_exact_roster_and_count(mutate,index):
    q=run(fixture(mutate))
    row=issue(q,index)
    assert row["affected_key_count"]==1
    detail=row["details"][0]
    assert detail["distinct_value_count"]==2
    assert detail["catalog_occurrence_count"]==5
    assert detail["citation_pair_count"]==5
    assert detail["distinct_declared_group_count"]==2
    assert detail["distinct_target_arm_count"]==2
    assert detail["key_sha256"]==lineage._version("ref-a","1")
    assert q["distinct_declared_source_version_count"]==2
    assert not q["source_metadata_independently_verified"]


def test_new_version_is_not_same_version_text_conflict():
    q=run(fixture(change_version))
    assert q["distinct_declared_source_identity_count"]==2
    assert q["distinct_declared_source_version_count"]==3
    assert q["distinct_exact_source_text_digest_count"]==2
    assert issue(q,0)["affected_key_count"]==0
    assert issue(q,4)["affected_key_count"]==1
    assert issue(q,5)["affected_key_count"]==0
    assert issue(q,6)["affected_key_count"]==1


def test_exact_text_reuse_under_different_identity_is_diagnostic_not_contamination():
    q=run(fixture(change_identity))
    assert q["distinct_declared_source_identity_count"]==3
    assert q["distinct_exact_source_text_digest_count"]==2
    assert issue(q,5)["affected_key_count"]==1
    assert issue(q,6)["affected_key_count"]==1
    assert not q["contamination_excluded"]
    assert not q["target_arm_overlap"][0]["overlap_establishes_contamination"]


def test_retrieval_date_difference_alone_does_not_change_validity():
    def mutate(raw):
        raw["source_metadata"][0]["retrieved_on"]="2026-01-02"
    q=run(fixture(mutate))
    assert issue(q,2)["affected_key_count"]==0
    row=next(v for v in q["version_summaries"] if v["source_version_sha256"]==lineage._version("ref-a","1"))
    assert row["distinct_retrieval_date_count"]==2
    assert row["distinct_validity_digest_count"]==1


def test_missing_identity_elsewhere_in_view_does_not_restore_local_source():
    q=run(fixture(remove_source))
    assert q["citation_pairs_on_known_plans"]==11
    assert q["catalog_and_cited_occurrences"]["citation_pair_count"]==9
    assert q["missing_catalog_citation_pair_count"]==2
    assert q["missing_pairs_with_identity_present_elsewhere_in_view"]==1
    assert q["missing_pairs_with_identity_absent_from_all_known_catalogs_in_view"]==1
    by_id={r["source_identity_sha256"]:r for r in q["missing_catalog_cited_identities"]}
    assert by_id[lineage._identity("ref-a")]["present_in_another_retained_catalog_in_this_view"]
    assert not by_id[lineage._identity("missing")]["present_in_another_retained_catalog_in_this_view"]
    assert not q["actual_retrieval_verified"]


def test_catalog_source_not_cited_does_not_create_citation_pair():
    def mutate(raw):
        raw["pack"]["claims"][0]["cited_source_ids"]=[]
    q=run(fixture(mutate))
    roster=q["catalog_and_cited_occurrences"]
    assert roster["catalog_occurrence_count"]==10
    assert roster["uncited_catalog_occurrence_count"]==1
    assert roster["cited_catalog_occurrence_count"]==9
    assert roster["citation_pair_count"]==9
    assert q["citation_pairs_on_known_plans"]==10


def test_missing_plan_is_not_an_empty_catalog():
    q=run(fixture(drop=("one","a")))
    assert q["response_plans_with_known_catalog"]==4
    assert q["responses_with_unknown_catalog"]==2
    assert q["catalog_and_cited_occurrences"]["catalog_occurrence_count"]==8
    for row in q["cells"]:
        if row["response_plan_status"]!="response_plan_replayed":
            assert row["catalog_occurrence_count"] is None
            assert row["citation_pair_count"] is None


def test_length_delimited_version_hashes_do_not_confuse_identity_and_version():
    assert lineage._version("a-b","c")!=lineage._version("a","b-c")
    assert lineage._version("a","1")!=lineage._identity("a")
    assert lineage._version("a","1")==lineage._version("a","1")


def test_budget_refuses_instead_of_truncating(monkeypatch):
    args=fixture()
    monkeypatch.setattr(lineage,"MAX_OCCURRENCES",9)
    with pytest.raises(ValueError,match="occurrence budget"):
        lineage.report(*args)
    monkeypatch.setattr(lineage,"MAX_OCCURRENCES",10)
    assert lineage.report(*args)["payload"]["catalog_and_cited_occurrences"]["catalog_occurrence_count"]==10
    monkeypatch.setattr(lineage,"MAX_DISTINCT_KEYS",1)
    with pytest.raises(ValueError,match="distinct-key budget"):
        lineage.report(*args)


def test_resealed_lineage_conflict_and_wrong_lock_pin_refused():
    args=list(fixture(change_text))
    receipt=lineage.report(*args)
    p=copy.deepcopy(receipt["payload"])
    p["lineage_issues"][0]["affected_key_count"]=0
    changed=qual.seal(lineage.REPORT,p)
    with pytest.raises(ValueError,match="does not replay"):
        lineage.verify(*args,changed,changed["sha256"])
    args[-1]=d("wrong lock")
    with pytest.raises(ValueError):
        lineage.report(*args)


@pytest.mark.parametrize("collision",[False,True])
def test_protected_lineage_never_inspects_development_or_attests_separation(collision):
    common,plans,attempts,evidence,audit=protected_setup(collision=collision)
    lock=protected.lock(*common,plans,attempts)
    args=(*common,plans,attempts,lock,lock["sha256"])
    receipt=lineage.protected_report(*args)
    assert lineage.verify_protected(*args,receipt,receipt["sha256"])==receipt
    q=receipt["payload"]
    assert q["protected_planned_response_count"]==2
    assert q["nonprotected_cells_excluded"]=={"development":4}
    p={row["partition"]:row for row in q["by_partition"]}
    assert p["qualification"]["response_plans_with_known_catalog"]==1
    assert p["external"]["planned_response_count"]==0
    assert p["external"]["catalog_and_cited_occurrences"]["catalog_occurrence_count"]==0
    assert q["cross_protected_partition_overlap"][0]["exact_text_digest_overlap"]["catalog"]["shared_distinct_key_count"]==0
    assert not q["development_catalogs_inspected"]
    assert not q["separation_attestation_audit_replayed"]
    assert not q["contamination_excluded"]
    assert not q["clinical_validation"]


def test_lineage_cli_runs_before_reference_attachment(tmp_path,capsys):
    from caeval import citation_evaluator_cohort_retained_cli as cli
    from tests_unit.test_citation_retained_cohort_cli import PrivateFiles
    fs=PrivateFiles(tmp_path)
    args=fixture(change_text)
    cd,cp,inv,ip,ed,ep,rd,rp,plans,attempts,lock,lp=args
    common=[*fs.pin("cohort-design",cd,"cohort-pin"),*fs.pin("inventory",inv),
            *fs.pin("evaluator-design",ed,"evaluator-pin"),*fs.pin("design",rd),
            "--plans",fs.put("plans",plans),"--attempt-sets",fs.put("attempts",attempts),
            *fs.pin("lock-receipt",lock,"lock-pin")]
    path,receipt=fs.run("lineage-report",common)
    assert receipt==lineage.report(*args)
    _,verified=fs.run("lineage-verify",[*common,"--receipt",path,"--receipt-pin",receipt["sha256"]])
    assert verified==receipt
    assert cli.main(["lineage-report",*common,"--out",path])==2
    captured=capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err


def version_field(pair,name):
    return next(row for row in pair["by_version_field"] if row["field"]==name)


def test_target_arm_conflict_detects_overlapping_unequal_sets():
    q=run(fixture(change_text))
    comparison=q["target_arm_shared_version_differences"][0]
    assert (comparison["first"],comparison["second"])==("a","b")
    view=version_field(comparison,"text_sha256")
    assert view["shared_declared_version_count"]==2
    assert view["relation_counts"]=={
        "identical_value_sets":1,"overlapping_unequal_value_sets":1,"disjoint_value_sets":0}
    row=view["differing_versions"][0]
    assert row["source_version_sha256"]==lineage._version("ref-a","1")
    assert len(row["first_distinct_values"])==2
    assert len(row["second_distinct_values"])==1
    assert row["first_catalog_occurrence_count"]==3
    assert row["second_catalog_occurrence_count"]==2
    assert not comparison["causal_attribution_established"]


def test_cross_scope_identical_inconsistent_sets_do_not_create_cross_scope_difference():
    rows=[]
    for arm in ("a","b"):
        for value in ("one","two"):
            rows.append({"arm_id":arm,"source_version_sha256":d("version"),
                         "text_sha256":d(value),"provenance_sha256":d("prov"),
                         "validity_sha256":d("valid"),"currency_state":"current_declared",
                         "citation_pair_count":1})
    view=version_field(lineage._cross_version_conflicts(rows,["a","b"],"arm_id")[0],"text_sha256")
    assert view["relation_counts"]["identical_value_sets"]==1
    assert view["differing_versions"]==[]


def test_cross_scope_unshared_versions_are_not_conflicts():
    rows=[]
    for arm in ("a","b"):
        rows.append({"arm_id":arm,"source_version_sha256":d("version "+arm),
                     "text_sha256":d("same"),"provenance_sha256":d("prov"),
                     "validity_sha256":d("valid"),"currency_state":"current_declared",
                     "citation_pair_count":1})
    pair=lineage._cross_version_conflicts(rows,["a","b"],"arm_id")[0]
    assert all(row["shared_declared_version_count"]==0 for row in pair["by_version_field"])
    assert all(not row["differing_versions"] for row in pair["by_version_field"])


def test_cross_scope_variant_sets_against_exhaustive_set_oracle():
    from itertools import combinations
    values=[d(str(i)) for i in range(4)]
    subsets=[set(part) for n in range(1,5) for part in combinations(values,n)]
    for a in subsets:
        for b in subsets:
            rows=[]
            for arm,valueset in (("a",a),("b",b)):
                for value in valueset:
                    rows.append({"arm_id":arm,"source_version_sha256":d("version"),
                                 "text_sha256":value,"provenance_sha256":d("prov"),
                                 "validity_sha256":d("valid"),"currency_state":"current_declared",
                                 "citation_pair_count":1})
            view=version_field(lineage._cross_version_conflicts(rows,["a","b"],"arm_id")[0],"text_sha256")
            expected=("identical_value_sets" if a==b else
                      "overlapping_unequal_value_sets" if a.intersection(b) else "disjoint_value_sets")
            assert view["relation_counts"][expected]==1
            assert sum(view["relation_counts"].values())==1
            if a!=b:
                row=view["differing_versions"][0]
                assert set(row["first_distinct_values"])==a
                assert set(row["second_distinct_values"])==b


def protected_two_partitions():
    """Both protected partitions have actual known catalogs, no development inputs."""
    from caeval import citation_research_separation as separation
    from caeval import citation_protected_policy_cohort as original_protected
    from tests_unit.test_citation_research_separation import fixture as split_fixture, attest, CUTOFF
    from tests_unit.test_citation_applicability import all_submissions
    common,plans,evidence=setup()
    cd,cp,inv,ip,ed,ep,rd,rp=common
    split_cohort,split_spec,access=split_fixture()
    assert split_cohort==cd
    # Retain a genuinely distinct nonprotected group in the frozen roster.
    # Both of its responses are unavailable: no development artifacts are read.
    from caeval import citation_evaluator_cohort as evaluator_cohort
    cohort_spec=copy.deepcopy(cd["payload"])
    development=copy.deepcopy(cohort_spec["units"][0])
    development.update(unit_id="four",group_id="development-group",input_sha256=d("input four"))
    cohort_spec["units"].append(development)
    cd=cohort.freeze_design(cohort_spec)
    cp=cd["sha256"]
    ed=evaluator_cohort.freeze(cd,cp,ed["payload"]["evaluator_spec"])
    ep=ed["sha256"]
    rd=retained.freeze(cd,cp,ed,ep,rd["payload"]["spec"])
    rp=rd["sha256"]
    for row in split_spec["units"]:
        if row["unit_id"] in ("one","two"):
            row["partition"]="external"
    split_spec["units"].append({
        "unit_id":"four","partition":"development","partition_basis_sha256":d("partition four"),
        "lineage":{dimension:{"status":"declared_complete","commitments":[d(dimension+"four")],
                              "basis_sha256":d("lineage "+dimension+"four")}
                   for dimension in separation.LINEAGES},
    })
    for row in access:
        if row["purpose"]=="prompt_development":
            row["unit_id"]="four"
    split=separation.freeze(cd,cp,split_spec)
    attestations=attest(split_spec,access)
    audit=separation.report(cd,cp,split,split["sha256"],access,attestations,CUTOFF)
    cells=copy.deepcopy(inv["payload"]["cells"])
    cells.extend({"unit_id":"four","arm_id":a["arm_id"],"status":"unavailable",
                  "reason":"response_not_returned","basis_sha256":d("four "+a["arm_id"]),
                  "plan_sha256":None} for a in cd["payload"]["arms"])
    for row in plans:
        if row["unit_id"] in ("one","two"):
            raw=copy.deepcopy(row["plan"]["payload"])
            change_text(raw)
            row["plan"]=qual.freeze(raw)
            proof=next(r for r in evidence if cohort._key(r)==cohort._key(row))
            refs=all_submissions(row["plan"])
            report=qual.report(row["plan"],row["plan"]["sha256"],refs)
            proof.update(plan=row["plan"],submissions=refs,report=report,report_sha256=report["sha256"])
            next(c for c in cells if cohort._key(c)==cohort._key(row))["plan_sha256"]=row["plan"]["sha256"]
    inv=cohort.freeze_inventory(cd,cp,cells)
    pd=original_protected.freeze(cd,cp,split,split["sha256"],ed,ep,rd["payload"]["spec"]["policy_spec"])
    design=protected.freeze(cd,cp,split,split["sha256"],ed,ep,pd,pd["sha256"],rd,rp)
    scoped=(cd,cp,inv,inv["sha256"],split,split["sha256"],ed,ep,pd,pd["sha256"],rd,rp,
            design,design["sha256"])
    lock=protected.lock(*scoped,plans,[])
    return (*scoped,plans,[],lock,lock["sha256"]),evidence,(access,attestations,CUTOFF,audit,audit["sha256"])


def test_cross_protected_version_conflict_even_when_each_partition_is_consistent():
    args,evidence,audit=protected_two_partitions()
    receipt=lineage.protected_report(*args)
    assert lineage.verify_protected(*args,receipt,receipt["sha256"])==receipt
    q=receipt["payload"]
    partitions={r["partition"]:r for r in q["by_partition"]}
    assert partitions["external"]["planned_response_count"]==4
    assert partitions["qualification"]["planned_response_count"]==2
    assert all(issue(part,0)["affected_key_count"]==0 for part in partitions.values())
    pair=q["cross_protected_partition_shared_version_differences"][0]
    assert (pair["first"],pair["second"])==("external","qualification")
    text=version_field(pair,"text_sha256")
    assert text["relation_counts"]=={
        "identical_value_sets":1,"overlapping_unequal_value_sets":0,"disjoint_value_sets":1}
    row=text["differing_versions"][0]
    assert row["first_catalog_occurrence_count"]==4
    assert row["second_catalog_occurrence_count"]==1
    assert q["cross_protected_partition_overlap"][0]["source_version_overlap"]["catalog"]["shared_distinct_key_count"]==2
    assert q["cross_protected_partition_overlap"][0]["exact_text_digest_overlap"]["catalog"]["shared_distinct_key_count"]==1
    assert not q["qualification_and_external_pooled"]
    assert not q["separation_attestation_audit_replayed"]


def test_protected_integrity_reconciles_source_lineage_per_partition_and_cell():
    from caeval import citation_retained_group_integrity as integrity
    args,evidence,audit=protected_two_partitions()
    source=lineage.protected_report(*args)["payload"]
    base=protected.report(*args,evidence,*audit)
    result=integrity.protected_report(*args,evidence,*audit,base,base["sha256"])["payload"]
    sources={r["partition"]:r for r in source["by_partition"]}
    for part in result["by_partition"]:
        prior=sources[part["partition"]]
        source_cells={cohort._key(r):r for r in prior["cells"]}
        assert len(source_cells)==len(part["cells"])
        for row in part["cells"]:
            prev=source_cells[cohort._key(row)]
            assert row["response_plan_status"]==prev["response_plan_status"]
            if row["plan_counts"] is None:
                assert prev["citation_pair_count"] is None
            else:
                counts=row["plan_counts"]
                assert counts["citation_pair_count"]==prev["citation_pair_count"]
                assert counts["source_count"]==prev["catalog_occurrence_count"]
                assert counts["citation_source_state_counts"]["missing"]==prev["missing_catalog_citation_pair_count"]
                for state in lineage.STATES:
                    assert counts["citation_source_state_counts"][state]==prev["citation_currency_state_counts"][state]
        assert sum(v["counts_on_known_response_plans"]["citation_pair_count"] for v in part["by_target_arm"])==prior["citation_pairs_on_known_plans"]
    assert not result["qualification_and_external_pooled"]


def test_protected_lineage_cli_has_no_reference_or_separation_inputs(tmp_path):
    from caeval import citation_evaluator_cohort_retained_cli as cli
    from tests_unit.test_citation_retained_cohort_cli import PrivateFiles
    fs=PrivateFiles(tmp_path)
    args,evidence,audit=protected_two_partitions()
    cd,cp,inv,ip,split,sp,ed,ep,pd,pp,rd,rp,design,dp,plans,attempts,lock,lp=args
    common=[*fs.pin("cohort-design",cd,"cohort-pin"),*fs.pin("inventory",inv),
            *fs.pin("split",split),*fs.pin("evaluator-design",ed,"evaluator-pin"),
            *fs.pin("policy-design",pd,"policy-pin"),*fs.pin("retained-design",rd,"retained-pin"),
            *fs.pin("design",design),"--plans",fs.put("plans",plans),
            "--attempt-sets",fs.put("attempts",attempts),*fs.pin("lock-receipt",lock,"lock-pin")]
    path,receipt=fs.run("protected-lineage-report",common)
    assert receipt==lineage.protected_report(*args)
    _,verified=fs.run("protected-lineage-verify",[*common,"--receipt",path,"--receipt-pin",receipt["sha256"]])
    assert verified==receipt
    assert cli.main(["protected-lineage-report",*common,"--out",path])==2
