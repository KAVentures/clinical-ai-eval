"""Canonical citation integrity and deterministic source exclusion regressions."""
import copy
from itertools import product

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cohort as cohort
from caeval import citation_evaluator_cohort_retained as retained
from caeval import citation_protected_retained_cohort as protected
from caeval import citation_retained_group_integrity as integrity
from tests_unit.test_citation_applicability import spec, all_submissions, submit, d
from tests_unit.test_citation_evaluator_cohort_retained import setup, attempt_set, run_lock
from tests_unit.test_citation_protected_retained_cohort import setup as protected_setup


def local(raw=None, submissions=None):
    p=qual.freeze(spec() if raw is None else raw)
    if submissions is None:
        submissions=all_submissions(p)
    ref=qual.report(p,p["sha256"],submissions)
    counts=integrity._plan_counts(p,p["sha256"])
    reviews=integrity._review_counts(ref,counts)
    return counts,reviews,integrity._cell_events(counts,reviews)


@pytest.mark.parametrize("kind",integrity.DETERMINISTIC_DEFECTS)
def test_noncurrent_sources_remain_in_declared_pairs_but_not_semantic_tasks(kind):
    raw=spec()
    if kind=="missing":
        raw["pack"]["sources"].pop(0)
        raw["source_metadata"].pop(0)
    elif kind=="superseded":
        raw["pack"]["sources"][0]["status"]="superseded"
    elif kind=="not_yet_effective":
        raw["source_metadata"][0]["effective_on"]="2026-03-01"
    else:
        raw["source_metadata"][0]["expires_on"]="2026-01-02"
    counts,reviews,events=local(raw)
    assert counts["citation_pair_count"]==2
    assert counts["citation_source_state_counts"][kind]==1
    assert counts["citation_source_state_counts"]["current_declared"]==1
    assert counts["citation_pairs_excluded_from_semantic_evaluation"]==1
    assert counts["semantic_evaluator_task_counts"]=={"coverage":3,"source":1}
    assert reviews["mapped_claim_status_counts"]["adverse_source_evidence"]==1
    assert events[kind]==integrity.PRESENT
    assert events["any_deterministic_source_defect"]==integrity.PRESENT
    assert events["adverse_current_source_reference"]==integrity.ABSENT
    assert events["any_adverse_current_source_or_coverage_reference"]==integrity.ABSENT


def test_structurally_uncited_claim_is_not_semantic_adverse_label():
    raw=spec()
    raw["pack"]["claims"][0]["cited_source_ids"]=[]
    counts,reviews,events=local(raw)
    assert counts["mapped_claim_count"]==2
    assert counts["uncited_mapped_claim_count"]==1
    assert counts["citation_pair_count"]==1
    assert reviews["mapped_claim_status_counts"]["uncited"]==1
    assert events["uncited_mapped_claim"]==integrity.PRESENT
    assert events["adverse_current_source_reference"]==integrity.ABSENT
    assert events["any_deterministic_source_defect"]==integrity.ABSENT


def test_empty_mapped_claim_roster_not_a_positive_safety_finding():
    raw=spec()
    raw["pack"]["claims"]=[]
    for segment in raw["segments"]:
        segment["claims"]=[]
    counts,reviews,events=local(raw)
    assert counts["mapped_claim_count"]==0
    assert counts["citation_pair_count"]==0
    assert counts["semantic_evaluator_task_counts"]=={"coverage":3,"source":0}
    assert events["no_mapped_claims"]==integrity.PRESENT
    assert events["uncited_mapped_claim"]==integrity.ABSENT


def test_empty_reference_still_identifies_deterministic_defect():
    raw=spec()
    raw["pack"]["claims"][0]["cited_source_ids"].append("missing")
    counts,reviews,events=local(raw,[])
    assert counts["citation_pairs_excluded_from_semantic_evaluation"]==1
    assert reviews["missing_reviewer_count"]==4
    assert reviews["binary_reference_counts"]=={
        "coverage":{"adverse":0,"nonadverse":0,"unknown":3},
        "source":{"adverse":0,"nonadverse":0,"unknown":2}}
    assert events["missing"]==integrity.PRESENT
    assert events["omitted_claim"]==integrity.UNKNOWN
    assert events["adverse_current_source_reference"]==integrity.UNKNOWN
    assert events["any_adverse_current_source_or_coverage_reference"]==integrity.UNKNOWN


@pytest.mark.parametrize("verdict,status",[
    ("contradicts","contradicted"),
    ("does_not_support","unsupported"),
])
def test_known_adverse_source_reference_does_not_change_source_currency(verdict,status):
    p=qual.freeze(spec())
    def mutate(rows):
        rows[0].update(semantic=verdict)
        if verdict=="does_not_support":
            rows[0].update(quote_start=None,quote_end=None)
    reviews=[submit(p,r,mutate if r.startswith("s") else None)
             for r in ("c-one","c-two","s-one","s-two")]
    counts,reference,events=local(spec(),reviews)
    assert counts["citation_source_state_counts"]["current_declared"]==2
    assert reference["current_source_review_status_counts"][status]==1
    assert events["adverse_current_source_reference"]==integrity.PRESENT
    assert events["any_deterministic_source_defect"]==integrity.ABSENT


def test_inapplicability_and_coverage_omission_are_distinct():
    p=qual.freeze(spec())
    def axis(rows):
        rows[0]["axes"]["timing"]["verdict"]="inapplicable"
    def coverage(rows):
        rows[0]["verdict"]="omitted_claim"
    reviews=[submit(p,r,axis if r.startswith("s") else coverage)
             for r in ("c-one","c-two","s-one","s-two")]
    counts,reference,events=local(spec(),reviews)
    assert reference["current_source_review_status_counts"]["inapplicable"]==1
    assert reference["coverage_status_counts"]["omitted_claim"]==1
    assert events["omitted_claim"]==events["adverse_current_source_reference"]==integrity.PRESENT
    assert events["any_adverse_current_source_or_coverage_reference"]==integrity.PRESENT
    assert events["any_deterministic_source_defect"]==integrity.ABSENT


@pytest.mark.parametrize("n",range(7))
def test_exact_or_bounds_against_independent_completion(n):
    states=(integrity.ABSENT,integrity.UNKNOWN,integrity.PRESENT)
    for roster in product(states,repeat=n):
        completions=product(*(range(a,b+1) for a,b in roster))
        outcomes=[int(any(values)) for values in completions]
        assert integrity._or(*roster)==(min(outcomes),max(outcomes))


def test_group_or_keeps_confirmed_positive_under_missing_plan():
    events={e:{"lower":0,"upper":0} for e in integrity.ENDPOINTS}
    events["missing"]={"lower":1,"upper":1}
    group=integrity._group_events([{"events":events},{"events":None}])
    assert group["planned_cells"]==2
    assert group["known_cells"]==1
    assert group["events"]["missing"]=={"known":integrity.PRESENT,"outer":integrity.PRESENT}
    assert group["events"]["expired"]=={"known":integrity.ABSENT,"outer":integrity.UNKNOWN}


def setup_report(*,references=True,drop_plan=False):
    common,plans,evidence=setup()
    if drop_plan:
        removed=plans.pop(0)
        evidence=[r for r in evidence if cohort._key(r)!=cohort._key(removed)]
    attempts=[attempt_set(common,plans[0])]
    lock=run_lock(common,plans,attempts)
    args=(*common,plans,attempts,lock,lock["sha256"],evidence if references else [])
    ref=retained.report(*args)
    return (*args,ref,ref["sha256"])


def run(args):
    receipt=integrity.report(*args)
    assert integrity.verify(*args,receipt,receipt["sha256"])==receipt
    return receipt["payload"]


def arm(q,name):
    return next(row for row in q["by_target_arm"] if row["arm_id"]==name)


def event(view,name):
    return next(row for row in view["events"] if row["event"]==name)


def test_cohort_integrity_reconciles_all_pairs_and_excluded_source_defects():
    args=setup_report()
    q=run(args)
    a,b=arm(q,"a"),arm(q,"b")
    assert a["planned_response_count"]==b["planned_response_count"]==3
    assert a["planned_declared_group_count"]==b["planned_declared_group_count"]==2
    assert a["counts_on_known_response_plans"]["citation_pair_count"]==6
    counts=b["counts_on_known_response_plans"]
    assert counts["citation_pair_count"]==5
    assert counts["citation_source_state_counts"]["missing"]==1
    assert counts["citation_pairs_excluded_from_semantic_evaluation"]==1
    assert counts["semantic_evaluator_task_counts"]=={"coverage":6,"source":4}
    assert event(b,"missing")["known_roster_logical_range"]["lower_count"]==1
    assert event(b,"missing")["all_planned_groups_conservative_outer_range"]["upper_count"]==2
    assert event(a,"missing")["known_roster_logical_range"]["upper_count"]==0
    assert event(a,"missing")["all_planned_groups_conservative_outer_range"]["upper_count"]==0
    assert not q["target_arms_pooled"]
    assert not q["source_metadata_independently_verified"]
    assert not q["actual_source_retrieval_verified"]
    assert not q["clinical_validation"]
    assert not q["deployment_authorized"]
    assert b"Synthetic action" not in qual.canonical(q)
    assert b"Synthetic evidence" not in qual.canonical(q)


def test_missing_references_do_not_hide_deterministic_defects():
    q=run(setup_report(references=False))
    a,b=arm(q,"a"),arm(q,"b")
    assert a["response_reference_status_counts"]["reference_not_supplied"]==3
    assert b["response_reference_status_counts"]["reference_not_supplied"]==2
    assert event(b,"missing")["known_roster_logical_range"]["lower_count"]==1
    assert event(a,"adverse_current_source_reference")["known_roster_logical_range"]["lower_count"]==0
    assert event(a,"adverse_current_source_reference")["known_roster_logical_range"]["upper_count"]==2
    assert b["counts_on_known_response_plans"]["binary_reference_counts"]["source"]["unknown"]==4


def test_unknown_plan_is_not_zero_source_defect_count():
    q=run(setup_report(drop_plan=True))
    a=arm(q,"a")
    assert a["response_reference_status_counts"]["task_roster_unknown"]==1
    assert a["groups_with_complete_response_plan_rosters"]==1
    assert event(a,"expired")["known_roster_logical_range"]["upper_count"]==0
    assert event(a,"expired")["all_planned_groups_conservative_outer_range"]["upper_count"]==1
    omitted=next(row for row in q["cells"] if row["response_plan_status"]=="response_plan_not_supplied")
    assert omitted["plan_counts"] is None
    assert omitted["reference_counts"] is None
    assert omitted["events"] is None


def test_matched_group_integrity_keeps_missing_response_in_outer_bound():
    q=run(setup_report())
    view=q["matched_target_arm_diagnostics"][0]
    assert (view["first_arm"],view["second_arm"])==("a","b")
    assert view["planned_matched_group_count"]==2
    missing=event(view,"missing")
    assert missing["known_roster_second_minus_first"]["lower_count"]==1
    assert missing["known_roster_second_minus_first"]["upper_count"]==1
    assert missing["all_planned_group_second_minus_first_outer_range"]["upper_count"]==2
    assert not view["causal_comparison_established"]


def test_tampered_reference_projection_and_report_rejected():
    args=list(setup_report())
    receipt=integrity.report(*args)
    payload=copy.deepcopy(receipt["payload"])
    payload["clinical_validation"]=True
    changed=qual.seal(integrity.REPORT,payload)
    with pytest.raises(ValueError,match="does not replay"):
        integrity.verify(*args,changed,changed["sha256"])
    args[-1]=d("wrong base report")
    with pytest.raises(ValueError):
        integrity.report(*args)


@pytest.mark.parametrize("collision",[False,True])
def test_protected_integrity_preserves_audit_and_empty_external_partition(collision):
    common,plans,attempts,evidence,audit=protected_setup(collision=collision)
    lock=protected.lock(*common,plans,attempts)
    args=(*common,plans,attempts,lock,lock["sha256"],evidence,*audit)
    base=protected.report(*args)
    full=(*args,base,base["sha256"])
    receipt=integrity.protected_report(*full)
    assert integrity.verify_protected(*full,receipt,receipt["sha256"])==receipt
    q=receipt["payload"]
    assert q["declared_split_metadata_checks_clear"]==(not collision)
    assert q["diagnostic_only_due_to_detected_or_unknown_split_metadata"]==collision
    assert q["nonprotected_cells_excluded"]=={"development":4}
    by_partition={r["partition"]:r for r in q["by_partition"]}
    assert len(by_partition["qualification"]["cells"])==2
    assert not by_partition["external"]["cells"]
    for row in by_partition["external"]["by_target_arm"]:
        assert row["planned_declared_group_count"]==0
        assert all(e["known_roster_logical_range"]["lower_fraction_of_planned_groups"] is None
                   for e in row["events"])
    assert not q["qualification_and_external_pooled"]
    assert not q["clinical_validation"]


def test_integrity_cli_roundtrip(tmp_path):
    from caeval import citation_evaluator_cohort_retained_cli as cli
    from tests_unit.test_citation_retained_cohort_cli import PrivateFiles
    fs=PrivateFiles(tmp_path)
    args=setup_report()
    cd,cp,inv,ip,ed,ep,rd,rp,plans,attempts,lock,lp,evidence,base,bp=args
    common=[*fs.pin("cohort-design",cd,"cohort-pin"),*fs.pin("inventory",inv),
            *fs.pin("evaluator-design",ed,"evaluator-pin"),*fs.pin("design",rd),
            "--plans",fs.put("plans",plans),"--attempt-sets",fs.put("attempts",attempts),
            *fs.pin("lock-receipt",lock,"lock-pin"),"--evidence",fs.put("evidence",evidence),
            *fs.pin("base-report",base)]
    path,receipt=fs.run("integrity-report",common)
    assert receipt==integrity.report(*args)
    _,verified=fs.run("integrity-verify",[*common,"--receipt",path,"--receipt-pin",receipt["sha256"]])
    assert receipt==verified
    assert cli.main(["integrity-report",*common,"--out",path])==2
