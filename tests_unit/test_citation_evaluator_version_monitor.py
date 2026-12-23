"""Version lock monitoring preserves detected changes and observation gaps."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_evaluator_version_monitor as monitor
from tests_unit.test_citation_applicability import d


BASE = "2026-01-01"
CUTOFF = "2026-01-05"


def spec(age=3):
    return {"monitor_id":"synthetic-monitor","protocol_sha256":d("protocol"),
            "qualification_report_sha256":d("qualification"),"baseline_on":BASE,
            "entries":[{"entry_id":name,"commitments":{k:d(name+k) for k in monitor.FIELDS},
                        "basis_sha256":d("basis"+name),"max_observation_age_days":age}
                       for name in ("alpha","beta")],"research_only":True}


def observation(b,entry="alpha",day=CUTOFF,field=None,unavailable=False):
    row=next(r for r in b["payload"]["entries"] if r["entry_id"]==entry)
    commitments=copy.deepcopy(row["commitments"])
    if field:
        commitments[field]=d("changed"+field)
    v={"entry_id":entry,"observed_on":day,
       "state":"unavailable" if unavailable else "available",
       "commitments":None if unavailable else commitments,
       "basis_sha256":d("observation"+day+entry),
       "unavailable_reason":"timeout" if unavailable else None}
    e=monitor.observe(b,b["sha256"],v)
    return {"observation":e,"observation_sha256":e["sha256"]}


def run(b,observations,cutoff=CUTOFF):
    r=monitor.report(b,b["sha256"],observations,cutoff)
    assert monitor.verify(b,b["sha256"],observations,cutoff,r,r["sha256"])==r
    return r["payload"]


def test_clear_metadata_never_extends_qualification():
    b=monitor.freeze(spec())
    p=run(b,[observation(b),observation(b,"beta")])
    assert p["no_detected_declared_change_or_gap"]
    assert p["status_counts"]["unchanged_declared"]==2
    for field in ("actual_provider_identity_verified","actual_execution_verified",
                  "behavioral_drift_excluded","observation_inventory_complete_verified",
                  "qualification_extended","clinical_validation","decision_grade",
                  "deployment_authorized"):
        assert not p[field]


@pytest.mark.parametrize("field",monitor.FIELDS)
def test_each_commitment_change_requires_requalification(field):
    b=monitor.freeze(spec())
    p=run(b,[observation(b,field=field),observation(b,"beta")])
    assert p["entries_with_declared_change"]==1
    assert p["entries"][0]["historical_changed_fields"]==[field]
    assert p["entries"][0]["current_observation_status"]=="changed_declared"
    assert not p["no_detected_declared_change_or_gap"]


def test_restoring_original_commitments_does_not_clear_history():
    b=monitor.freeze(spec())
    p=run(b,[observation(b,day="2026-01-02",field="prompt_sha256"),
             observation(b),observation(b,"beta")])
    row=p["entries"][0]
    assert row["current_observation_status"]=="unchanged_declared"
    assert row["historical_change_count"]==1
    assert row["requalification_required_by_declared_change"]
    assert not p["no_detected_declared_change_or_gap"]


def test_unavailable_then_available_retains_gap():
    b=monitor.freeze(spec())
    p=run(b,[observation(b,day="2026-01-02",unavailable=True),
             observation(b),observation(b,"beta")])
    row=p["entries"][0]
    assert row["historical_unavailable_count"]==1
    assert row["unresolved_observation_gap"]
    assert not row["requalification_required_by_declared_change"]


def test_stale_and_unobserved_are_distinct():
    b=monitor.freeze(spec(age=1))
    p=run(b,[observation(b,day="2026-01-02")])
    assert p["status_counts"]["stale"]==1
    assert p["status_counts"]["not_observed"]==1
    assert p["entries_with_unresolved_observation_gap"]==2


def test_historical_stale_interval_survives_fresh_observation():
    b=monitor.freeze(spec(age=1))
    p=run(b,[observation(b,day="2026-01-02"),observation(b),observation(b,"beta")])
    assert p["entries"][0]["current_observation_status"]=="unchanged_declared"
    assert p["entries"][0]["historical_stale_interval_count"]==1
    assert p["entries"][0]["unresolved_observation_gap"]


def test_exact_age_boundary():
    b=monitor.freeze(spec(age=3))
    p=run(b,[observation(b,day="2026-01-02"),observation(b,"beta")])
    assert p["entries"][0]["latest_observation_age_days"]==3
    assert p["entries"][0]["current_observation_status"]=="unchanged_declared"
    assert not p["entries"][0]["unresolved_observation_gap"]


@pytest.mark.parametrize("mutate",[
    lambda s:s["entries"].clear(),
    lambda s:s["entries"].append(copy.deepcopy(s["entries"][0])),
    lambda s:s["entries"][0]["commitments"].pop("prompt_sha256"),
    lambda s:s["entries"][0]["commitments"].update(prompt_sha256="bad"),
    lambda s:s["entries"][0].update(max_observation_age_days=True),
    lambda s:s["entries"][0].update(max_observation_age_days=366),
    lambda s:s.update(qualification_report_sha256=None),
    lambda s:s.update(research_only=False),
])
def test_bad_baseline(mutate):
    s=spec()
    mutate(s)
    with pytest.raises(ValueError):
        monitor.freeze(s)


@pytest.mark.parametrize("mutate",[
    lambda r:r.update(entry_id="unknown"),
    lambda r:r.update(observed_on="2025-12-31"),
    lambda r:r.update(unavailable_reason="timeout"),
    lambda r:r.update(commitments=None),
    lambda r:r.update(state="unavailable"),
    lambda r:r.update(state="verified"),
    lambda r:r.update(basis_sha256="bad"),
])
def test_bad_observation(mutate):
    b=monitor.freeze(spec())
    v=copy.deepcopy(observation(b)["observation"]["payload"]["observation"])
    mutate(v)
    with pytest.raises(ValueError):
        monitor.observe(b,b["sha256"],v)


def test_duplicate_and_future_observation_rejected():
    b=monitor.freeze(spec())
    row=observation(b)
    with pytest.raises(ValueError):
        run(b,[row,row])
    with pytest.raises(ValueError):
        run(b,[observation(b,day="2026-01-06")])


def test_pin_and_order_replay():
    b=monitor.freeze(spec())
    rows=[observation(b,day="2026-01-02"),observation(b),observation(b,"beta")]
    assert run(b,rows)==run(b,list(reversed(rows)))
    with pytest.raises(ValueError):
        monitor.report(b,d("other baseline"),rows,CUTOFF)


def test_resealed_report_cannot_add_authority():
    b=monitor.freeze(spec())
    rows=[observation(b),observation(b,"beta")]
    r=monitor.report(b,b["sha256"],rows,CUTOFF)
    payload=copy.deepcopy(r["payload"])
    payload["qualification_extended"]=True
    changed=qual.seal(monitor.REPORT,payload)
    with pytest.raises(ValueError):
        monitor.verify(b,b["sha256"],rows,CUTOFF,changed,changed["sha256"])
