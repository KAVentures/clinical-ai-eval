"""Declared evaluator release and configuration monitoring.

A frozen qualification applies only to its declared evaluator, target, source
policy, clinical scope and execution configuration. A monitor receipt detects
exact changes in supplied commitments and missing observations; it cannot
authenticate provider aliases, model weights, provider behavior or source
retrieval. A detected change creates requalification obligations, not an
automatic clinical decision. A clear metadata check does not extend validity.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual

BASELINE = "citation-evaluator-monitor-baseline/1"
OBSERVATION = "citation-evaluator-monitor-observation/1"
REPORT = "citation-evaluator-monitor-report/1"
MAX_ENTRIES = 128
MAX_OBSERVATIONS = 512
FIELDS = ("evaluator_identity_sha256", "target_identity_sha256", "prompt_sha256",
          "policy_sha256", "configuration_sha256", "source_policy_sha256",
          "source_snapshot_sha256", "scope_sha256", "decoder_sha256",
          "tool_contract_sha256", "reference_protocol_sha256")
STATES = ("unchanged_declared", "changed_declared", "unavailable", "stale", "not_observed")


def _commitments(row):
    qual.fields(row,FIELDS)
    for value in row.values():
        qual.digest(value)


def _baseline(spec):
    qual.fields(spec,("monitor_id","protocol_sha256","qualification_report_sha256",
                      "baseline_on","entries","research_only"))
    qual.require(spec["research_only"] is True,"research-only monitor required")
    qual.token(spec["monitor_id"])
    qual.digest(spec["protocol_sha256"])
    qual.digest(spec["qualification_report_sha256"])
    qual._day(spec["baseline_on"])
    out={}
    for row in qual.array(spec["entries"],MAX_ENTRIES,1):
        qual.fields(row,("entry_id","commitments","basis_sha256","max_observation_age_days"))
        ident=qual.token(row["entry_id"])
        qual.require(ident not in out,"duplicate monitoring entry")
        _commitments(row["commitments"])
        qual.digest(row["basis_sha256"])
        qual.integer(row["max_observation_age_days"],0,365)
        out[ident]=row
    return out


def freeze(spec):
    _baseline(spec)
    return qual.seal(BASELINE,spec)


def _open(baseline,pin):
    p=qual.open_envelope(baseline,BASELINE,pin)
    rows=_baseline(p)
    return p,rows


def _observation(spec,entries,row):
    qual.fields(row,("entry_id","observed_on","state","commitments","basis_sha256",
                     "unavailable_reason"))
    ident=qual.token(row["entry_id"])
    qual.require(ident in entries,"observation entry not in baseline")
    observed=qual._day(row["observed_on"])
    qual.require(observed>=qual._day(spec["baseline_on"]),"observation precedes baseline")
    qual.digest(row["basis_sha256"])
    if row["state"]=="available":
        _commitments(row["commitments"])
        qual.require(row["unavailable_reason"] is None,"available observation has failure reason")
    else:
        qual.require(row["state"]=="unavailable" and row["commitments"] is None,
                     "unavailable observation has commitments")
        qual.require(row["unavailable_reason"] in ("timeout","not_observed","identity_unverified",
                                                  "access_unavailable","other_documented"),
                     "invalid unavailable observation reason")


def observe(baseline,pin,row):
    spec,entries=_open(baseline,pin)
    _observation(spec,entries,row)
    return qual.seal(OBSERVATION,{"baseline_sha256":pin,"observation":row})


def _observations(baseline,pin,observations,cutoff):
    spec,entries=_open(baseline,pin)
    out={}
    for item in qual.array(observations,MAX_OBSERVATIONS):
        qual.fields(item,("observation","observation_sha256"))
        receipt=item["observation"]
        value=qual.open_envelope(receipt,OBSERVATION,item["observation_sha256"])
        qual.fields(value,("baseline_sha256","observation"))
        row=value["observation"]
        rebuilt=observe(baseline,pin,row)
        qual.require(qual.canonical(rebuilt)==qual.canonical(receipt),"observation does not replay")
        day=qual._day(row["observed_on"])
        qual.require(day<=cutoff,"observation after assessment cutoff")
        key=(row["entry_id"],row["observed_on"])
        qual.require(key not in out,"ambiguous duplicate observation for entry/date")
        out[key]=(receipt["sha256"],row)
    return spec,entries,out


def report(baseline,pin,observations,as_of):
    """Retain historical changes even when the most recent metadata matches.

    A change after qualification is sticky for this baseline. Restoration
    of the original declared hash does not erase the intervening event.
    Requalification needs a separately governed new baseline.
    """
    cutoff=qual._day(as_of)
    spec,entries,inventory=_observations(baseline,pin,observations,cutoff)
    qual.require(cutoff>=qual._day(spec["baseline_on"]),"cutoff precedes baseline")
    rows=[]
    for ident,entry in sorted(entries.items()):
        history=[(key[1],receipt,row) for key,(receipt,row) in sorted(inventory.items())
                 if key[0]==ident]
        changed_fields=set()
        changed_events=0
        unavailable_events=0
        timeline=[]
        prior_day=qual._day(spec["baseline_on"])
        historical_stale_intervals=0
        for day,receipt,row in history:
            observed_day=qual._day(day)
            if (observed_day-prior_day).days>entry["max_observation_age_days"]+1:
                historical_stale_intervals+=1
            prior_day=observed_day
            changed=[]
            if row["state"]=="available":
                changed=[field for field in FIELDS
                         if row["commitments"][field]!=entry["commitments"][field]]
                changed_fields.update(changed)
                changed_events+=bool(changed)
                status="changed_declared" if changed else "unchanged_declared"
            else:
                unavailable_events+=1
                status="unavailable"
            timeline.append({"observed_on":day,"observation_sha256":receipt,
                             "status":status,"changed_fields":changed})
        if not timeline:
            state="not_observed"
            latest=None
            age=None
        else:
            latest=timeline[-1]
            age=(cutoff-qual._day(latest["observed_on"])).days
            state=latest["status"]
            if age>entry["max_observation_age_days"]:
                state="stale"
        # Unavailable history does not prove a change, but a later clear
        # observation cannot establish what occurred during an unobserved gap.
        rows.append({
            "entry_id":ident,"current_observation_status":state,
            "latest_observation_sha256":None if latest is None else latest["observation_sha256"],
            "latest_observation_age_days":age,"observation_count":len(timeline),
            "historical_change_count":changed_events,"historical_unavailable_count":unavailable_events,
            "historical_stale_interval_count":historical_stale_intervals,
            "historical_changed_fields":sorted(changed_fields),"timeline":timeline,
            "requalification_required_by_declared_change":bool(changed_events),
            "unresolved_observation_gap":bool(unavailable_events or historical_stale_intervals) or state in
                ("not_observed","stale","unavailable"),
            "qualification_extended":False,
        })
    counts=Counter(r["current_observation_status"] for r in rows)
    return qual.seal(REPORT,{
        "baseline_sha256":pin,"qualification_report_sha256":spec["qualification_report_sha256"],
        "as_of":as_of,"entry_count":len(rows),"observation_count":len(inventory),
        "status_counts":{state:counts[state] for state in STATES},
        "entries_with_declared_change":sum(r["requalification_required_by_declared_change"] for r in rows),
        "entries_with_unresolved_observation_gap":sum(r["unresolved_observation_gap"] for r in rows),
        "entries":rows,
        "no_detected_declared_change_or_gap":all(
            not r["requalification_required_by_declared_change"] and
            not r["unresolved_observation_gap"] for r in rows),
        "actual_provider_identity_verified":False,"actual_execution_verified":False,
        "behavioral_drift_excluded":False,"observation_inventory_complete_verified":False,
        "qualification_extended":False,"clinical_validation":False,
        "decision_grade":False,"deployment_authorized":False,
        "limitations":[
            "Exact commitment comparison does not establish actual model identity or behavior.",
            "Historical detected change persists until independent requalification.",
            "An absent observation does not establish continuity.",
            "Monitoring metadata cannot authorize clinical use.",
        ],
    })


def verify(baseline,pin,observations,as_of,receipt,receipt_pin):
    qual.open_envelope(receipt,REPORT,receipt_pin)
    rebuilt=report(baseline,pin,observations,as_of)
    qual.require(qual.canonical(rebuilt)==qual.canonical(receipt),"monitor report does not replay")
    return rebuilt
