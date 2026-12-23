"""Conservative source/scope/response change assessment for citation studies.

This module produces re-review obligations, not automatic evidence transfer.
Even byte-identical inputs cannot establish clinical equivalence or reviewer
qualification. A new plan must be independently assessed and replayed.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual

SCHEMA = "citation-applicability-change-impact/1"
SOURCE_FIELDS = ("version", "status", "text")
META_FIELDS = ("source_version", "text_sha256", "provenance_sha256",
               "effective_on", "expires_on", "retrieved_on")
SCOPE_FIELDS = ("scope_id", "as_of", "protocol_sha256", "response_identity_sha256",
                "target_identity_sha256", "scope_basis_sha256")


def _indexed(rows, key):
    return {r[key]: r for r in rows}


def _status(old, new):
    if old is None:
        return "added"
    if new is None:
        return "removed"
    return "changed" if qual.canonical(old) != qual.canonical(new) else "unchanged"


def _changes(old, new, fields):
    if old is None or new is None:
        return []
    return [k for k in fields if old[k] != new[k]]


def _source_inventory(old, new):
    prior = _indexed(old["pack"]["sources"], "source_id")
    later = _indexed(new["pack"]["sources"], "source_id")
    meta_prior = _indexed(old["source_metadata"], "source_id")
    meta_later = _indexed(new["source_metadata"], "source_id")
    dates = qual._day(old["scope"]["as_of"]), qual._day(new["scope"]["as_of"])
    out = []
    for sid in sorted(set(prior) | set(later)):
        a, b = prior.get(sid), later.get(sid)
        ma, mb = meta_prior.get(sid), meta_later.get(sid)
        old_state = qual._source_state(a, ma, dates[0])
        new_state = qual._source_state(b, mb, dates[1])
        status = _status((a, ma), (b, mb)) if a is not None and b is not None else _status(a,b)
        if status == "unchanged" and old_state != new_state:
            status = "changed"
        out.append({"source_id": sid, "change": status,
                    "source_fields_changed": _changes(a,b,SOURCE_FIELDS),
                    "metadata_fields_changed": _changes(ma,mb,META_FIELDS),
                    "old_declared_state": old_state, "new_declared_state": new_state})
    return out


def _claim_context(p):
    rows = {}
    for seg in p["segments"]:
        text = p["response"][seg["start"]:seg["end"]]
        for c in seg["claims"]:
            rows[c["claim_id"]] = {
                "segment_id": seg["segment_id"],
                "relative_start": c["start"]-seg["start"],
                "relative_end": c["end"]-seg["start"],
                "segment_text_sha256": qual.hash_value("citation-change-segment-text/1",text),
            }
    return rows


def _segment_inventory(old,new,global_reasons):
    prior = _indexed(old["segments"],"segment_id")
    later = _indexed(new["segments"],"segment_id")
    out = []
    for sid in sorted(set(prior)|set(later)):
        a,b = prior.get(sid),later.get(sid)
        old_text = None if a is None else old["response"][a["start"]:a["end"]]
        new_text = None if b is None else new["response"][b["start"]:b["end"]]
        status = _status(a,b)
        if status == "unchanged" and old_text != new_text:
            status = "changed"
        reasons = set(global_reasons)
        if status != "unchanged":
            reasons.add("segment_"+status)
        if old_text != new_text:
            reasons.add("segment_content_changed")
        if old["response"] != new["response"]:
            reasons.add("whole_response_context_changed")
        out.append({"segment_id":sid,"change":status,
                    "old_claim_count":None if a is None else len(a["claims"]),
                    "new_claim_count":None if b is None else len(b["claims"]),
                    "review_reasons":sorted(reasons),
                    "new_coverage_review_required":b is not None,
                    "prior_coverage_review_transferred":False})
    return out


def _claim_inventory(old,new,source_changes,global_reasons):
    prior = _indexed(old["pack"]["claims"],"claim_id")
    later = _indexed(new["pack"]["claims"],"claim_id")
    ca,cb = _claim_context(old),_claim_context(new)
    sources = {x["source_id"]:x for x in source_changes}
    out = []
    for cid in sorted(set(prior)|set(later)):
        a,b = prior.get(cid),later.get(cid)
        status = _status(a,b)
        reasons = set(global_reasons)
        if status != "unchanged":
            reasons.add("claim_"+status)
        if ca.get(cid) != cb.get(cid):
            reasons.add("claim_context_changed")
        if old["response"] != new["response"]:
            reasons.add("whole_response_context_changed")
        refs_a = set() if a is None else set(a["cited_source_ids"])
        refs_b = set() if b is None else set(b["cited_source_ids"])
        changed_sources = []
        for sid in sorted(refs_a|refs_b):
            row = sources.get(sid)
            if row is not None and row["change"] != "unchanged":
                changed_sources.append(sid)
        if changed_sources:
            reasons.add("cited_source_changed")
        if refs_a != refs_b:
            reasons.add("citation_roster_changed")
        out.append({"claim_id":cid,"change":status,
                    "removed_citations":sorted(refs_a-refs_b),
                    "added_citations":sorted(refs_b-refs_a),
                    "changed_cited_sources":changed_sources,
                    "review_reasons":sorted(reasons),
                    "new_claim_review_required":b is not None,
                    "prior_claim_review_transferred":False})
    return out


def _pair_inventory(old,new,claims):
    old_rows = {(c["claim_id"],sid):(state,src,meta)
                for c,sid,src,meta,state in qual._pairs(old)}
    new_rows = {(c["claim_id"],sid):(state,src,meta)
                for c,sid,src,meta,state in qual._pairs(new)}
    claim_reasons = {r["claim_id"]:r["review_reasons"] for r in claims}
    out = []
    for key in sorted(set(old_rows)|set(new_rows)):
        a,b = old_rows.get(key),new_rows.get(key)
        status = _status(a,b)
        reasons = set(claim_reasons[key[0]])
        if status != "unchanged":
            reasons.add("citation_pair_"+status)
        new_state = None if b is None else b[0]
        if new_state is not None and new_state != "current_declared":
            reasons.add("new_source_not_current")
        out.append({"claim_id":key[0],"source_id":key[1],"change":status,
                    "old_state":None if a is None else a[0],"new_state":new_state,
                    "review_reasons":sorted(reasons),
                    "new_source_review_required":new_state=="current_declared",
                    "prior_source_review_transferred":False})
    return out


def compare(previous,previous_pin,candidate,candidate_pin):
    """Produce complete source, coverage, claim and citation-pair retest rosters."""
    old = qual._plan(previous,previous_pin)
    new = qual._plan(candidate,candidate_pin)
    qual.require(qual._day(new["scope"]["as_of"]) >= qual._day(old["scope"]["as_of"]),
                 "candidate cutoff precedes prior assessment")
    scope_fields = _changes(old["scope"],new["scope"],SCOPE_FIELDS)
    axes = _changes(old["scope"]["axes"],new["scope"]["axes"],qual.AXES)
    global_reasons = set()
    for field in scope_fields:
        global_reasons.add("scope_"+field+"_changed")
    for axis in axes:
        global_reasons.add("scope_axis_"+axis+"_changed")
    if old["roles"] != new["roles"]:
        global_reasons.add("declared_reviewer_roster_changed")
    sources = _source_inventory(old,new)
    segments = _segment_inventory(old,new,global_reasons)
    claims = _claim_inventory(old,new,sources,global_reasons)
    pairs = _pair_inventory(old,new,claims)
    counts = {}
    for name,rows in (("sources",sources),("segments",segments),("claims",claims),("pairs",pairs)):
        c = Counter(r["change"] for r in rows)
        counts[name] = {k:c[k] for k in ("added","removed","changed","unchanged")}
    return qual.seal(SCHEMA,{
        "previous_plan_sha256":previous_pin,"candidate_plan_sha256":candidate_pin,
        "scope_fields_changed":scope_fields,"scope_axes_changed":axes,
        "global_review_reasons":sorted(global_reasons),
        "response_text_changed":old["response"]!=new["response"],
        "declared_reviewer_roster_changed":old["roles"]!=new["roles"],
        "change_counts":counts,"sources":sources,"segments":segments,
        "claims":claims,"citation_pairs":pairs,
        "new_coverage_tasks_per_reviewer":sum(r["new_coverage_review_required"] for r in segments),
        "new_source_tasks_per_reviewer":sum(r["new_source_review_required"] for r in pairs),
        "prior_review_transfer_permitted":False,
        "semantic_equivalence_established":False,"clinical_validation":False,
        "decision_grade":False,"deployment_authorized":False,
        "limitations":[
            "Identifiers are caller-declared correspondence, not independently established lineage.",
            "Unchanged bytes do not establish clinical equivalence or continued reviewer qualification.",
            "A new frozen review is required; change reasons prioritize investigation only.",
        ],
    })


def verify(previous,previous_pin,candidate,candidate_pin,receipt,receipt_pin):
    qual.open_envelope(receipt,SCHEMA,receipt_pin)
    rebuilt = compare(previous,previous_pin,candidate,candidate_pin)
    qual.require(qual.canonical(rebuilt)==qual.canonical(receipt),"change impact does not replay")
    return rebuilt
