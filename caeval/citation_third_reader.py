"""Independent third-reader replication of citation reference judgments.

Third readers receive the full original task roster, not just disputed tasks;
their packets contain no primary decisions or selection-by-disagreement signal.
Three-reader agreement remains descriptive. A 2-of-3 vote cannot overturn or
promote the original canonical report. Disagreement remains visible.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual

DESIGN = "citation-third-reader-design/1"
PACKET = "citation-third-reader-packet/1"
SUBMISSION = "citation-third-reader-submission/1"
REPORT = "citation-third-reader-replication/1"
PATTERNS = ("missing_primary", "missing_third", "unanimous",
            "primary_agreement_challenged", "primary_disagreement_third_matches_one",
            "three_distinct_labels")


def _spec(p, spec):
    qual.fields(spec, ("protocol_sha256", "reference_basis_sha256",
                       "coverage_reviewer", "source_reviewer", "research_only"))
    qual.require(spec["research_only"] is True, "research-only replication required")
    qual.digest(spec["protocol_sha256"])
    qual.digest(spec["reference_basis_sha256"])
    identities = [p["roles"]["coordinator"], *p["roles"]["coverage"], *p["roles"]["source"],
                  qual.token(spec["coverage_reviewer"]), qual.token(spec["source_reviewer"])]
    qual.require(len(set(identities)) == len(identities), "third-reader roles must be distinct")


def freeze(plan, plan_pin, spec):
    p = qual._plan(plan, plan_pin)
    _spec(p, spec)
    return qual.seal(DESIGN, {"plan_sha256": plan_pin, "spec": spec})


def _design(plan, plan_pin, design, design_pin):
    p = qual.open_envelope(design, DESIGN, design_pin)
    qual.fields(p, ("plan_sha256", "spec"))
    rebuilt = freeze(plan, plan_pin, p["spec"])
    qual.require(qual.canonical(rebuilt) == qual.canonical(design),
                 "replication design does not replay")
    return p["spec"]


def _packet_payload(plan, plan_pin, design, design_pin, role):
    spec = _design(plan, plan_pin, design, design_pin)
    qual.require(role in ("coverage", "source"), "unknown third-reader role")
    p = qual._plan(plan, plan_pin)
    canonical = qual._packet_payload(plan, plan_pin, p["roles"][role][0])
    return {
        "plan_sha256": plan_pin, "design_sha256": design_pin,
        "reviewer": spec[role+"_reviewer"], "role": role,
        "scope": canonical["scope"], "tasks": canonical["tasks"],
        "response_context": canonical["response_context"], "research_only": True,
    }


def packet(plan, plan_pin, design, design_pin, role):
    """Publish a bounded full packet; use third-reader batches for large rosters."""
    return qual.seal(PACKET, _packet_payload(plan, plan_pin, design, design_pin, role))


def _key(role, row):
    return ((qual.token(row["segment_id"]),) if role == "coverage" else
            (qual.token(row["claim_id"]), qual.token(row["source_id"])))


def submit(plan, plan_pin, design, design_pin, role, reviewer, packet_pin, rows):
    p = _packet_payload(plan, plan_pin, design, design_pin, role)
    qual.require(qual.token(reviewer) == p["reviewer"], "third reviewer differs from roster")
    qual.require(qual.digest(packet_pin) == qual._packet_pin(p, PACKET), "third packet differs")
    tasks = {_key(role, row): row for row in p["tasks"]}
    indexed = {}
    limit = qual.MAX_SEGMENTS if role == "coverage" else qual.MAX_PAIRS
    validator = qual._coverage_row if role == "coverage" else qual._source_row
    for row in qual.array(rows, limit):
        try:
            key = _key(role, row)
            qual.require(key in tasks and key not in indexed, "unknown or duplicate third review task")
            validator(row, tasks[key])
        except (TypeError, KeyError) as exc:
            raise qual.QualificationError("invalid third review row") from exc
        indexed[key] = row
    qual.require(set(indexed) == set(tasks), "third submission must cover full planned roster")
    return qual.seal(SUBMISSION, {
        "plan_sha256": plan_pin, "design_sha256": design_pin,
        "role": role, "reviewer": reviewer, "packet_sha256": packet_pin,
        "rows": [indexed[key] for key in sorted(indexed)],
    })


def _third_submissions(plan, plan_pin, design, design_pin, submissions):
    out = {}
    for item in qual.array(submissions, 2):
        qual.fields(item, ("submission", "submission_sha256"))
        receipt = item["submission"]
        p = qual.open_envelope(receipt, SUBMISSION, item["submission_sha256"])
        qual.fields(p, ("plan_sha256", "design_sha256", "role", "reviewer",
                        "packet_sha256", "rows"))
        role = p["role"]
        qual.require(role in ("coverage", "source"), "unknown third-reader role")
        qual.require(role not in out, "duplicate third-reader role")
        rebuilt = submit(plan, plan_pin, design, design_pin, role, p["reviewer"],
                         p["packet_sha256"], p["rows"])
        qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                     "third-reader submission does not replay")
        out[role] = p
    return out


def _pattern(a, b, c):
    if a is None or b is None:
        return "missing_primary"
    if c is None:
        return "missing_third"
    if a == b == c:
        return "unanimous"
    if a == b:
        return "primary_agreement_challenged"
    if c in (a, b):
        return "primary_disagreement_third_matches_one"
    return "three_distinct_labels"


def _dimension(a,b,c):
    pattern = _pattern(a,b,c)
    return {"first_primary": a, "second_primary": b, "third_reader": c,
            "pattern": pattern, "three_reader_agreement": a if pattern == "unanimous" else None}


def _summarize(rows):
    counts = Counter(row["pattern"] for row in rows)
    return {"planned_task_count": len(rows),
            "pattern_counts": {k: counts[k] for k in PATTERNS},
            "third_reader_review_count": sum(row["third_reader"] is not None for row in rows),
            "primary_pair_review_count": sum(row["first_primary"] is not None and
                                             row["second_primary"] is not None for row in rows)}


def _map(role, submission):
    return {} if submission is None else {_key(role,row):row for row in submission["rows"]}


def _labels(maps,key,axis=None):
    rows = [m.get(key) for m in maps]
    if axis is None:
        return [None if row is None else row["verdict"] for row in rows]
    if axis == "semantic":
        return [None if row is None else row["semantic"] for row in rows]
    return [None if row is None else row["axes"][axis]["verdict"] for row in rows]


def report(plan, plan_pin, design, design_pin, primary_submissions,
           reference_report, reference_pin, third_submissions):
    """Replay the original report unchanged and add third-reader diagnostics.

    No majority vote alters the reference, no selective third-reader queue
    is generated, and no disagreement is converted into clinical truth.
    """
    _design(plan, plan_pin, design, design_pin)
    p = qual._plan(plan, plan_pin)
    qual.verify(plan, plan_pin, primary_submissions, reference_report, reference_pin)
    primary = qual._submissions(plan, plan_pin, primary_submissions)
    third = _third_submissions(plan, plan_pin, design, design_pin, third_submissions)
    maps = {}
    for role in ("coverage","source"):
        maps[role] = [_map(role, primary.get(r)) for r in p["roles"][role]]
        maps[role].append(_map(role, third.get(role)))

    coverage = []
    for seg in p["segments"]:
        key = (seg["segment_id"],)
        row = _dimension(*_labels(maps["coverage"],key))
        coverage.append(dict(row, segment_id=key[0]))

    source = []
    for claim,sid,_,_,state in qual._pairs(p):
        if state != "current_declared":
            continue
        key = (claim["claim_id"],sid)
        dimensions = {axis:_dimension(*_labels(maps["source"],key,axis))
                      for axis in ("semantic",*qual.AXES)}
        source.append({
            "claim_id":key[0],"source_id":key[1],
            "dimensions":dimensions,
            "all_dimensions_unanimous":all(r["pattern"]=="unanimous" for r in dimensions.values()),
            "any_primary_agreement_challenged":any(
                r["pattern"]=="primary_agreement_challenged" for r in dimensions.values()),
            "any_missing_reader":any(None in (r["first_primary"],r["second_primary"],r["third_reader"])
                                     for r in dimensions.values()),
        })
    source_summary = {axis:_summarize([row["dimensions"][axis] for row in source])
                      for axis in ("semantic",*qual.AXES)}
    return qual.seal(REPORT,{
        "plan_sha256":plan_pin,"design_sha256":design_pin,
        "unchanged_primary_report_sha256":reference_pin,
        "primary_submission_sha256s":sorted(r["sha256"] for r in primary_submissions),
        "third_submission_sha256s":sorted(r["submission_sha256"] for r in third_submissions),
        "third_roles_supplied":sorted(third),
        "coverage":coverage,"source":source,
        "coverage_summary":_summarize(coverage),"source_dimension_summaries":source_summary,
        "source_pair_count":len(source),
        "source_pairs_unanimous_on_all_dimensions":sum(r["all_dimensions_unanimous"] for r in source),
        "source_pairs_with_challenged_primary_agreement":sum(
            r["any_primary_agreement_challenged"] for r in source),
        "source_pairs_with_missing_reader":sum(r["any_missing_reader"] for r in source),
        "deterministically_noncurrent_or_missing_pair_count":sum(
            state!="current_declared" for _,_,_,_,state in qual._pairs(p)),
        "original_reference_changed":False,"majority_vote_promotes_reference":False,
        "reader_independence_verified":False,"reader_identity_authenticated":False,
        "clinical_reference_qualified":False,"clinical_validation":False,
        "decision_grade":False,"deployment_authorized":False,
        "limitations":[
            "All third readers are assigned the full original eligible task roster.",
            "A declared independent reviewer is not authenticated by this module.",
            "Three-reader agreement can reflect shared clinical errors.",
            "Majority votes are diagnostic only and never replace the original reference.",
        ],
    })


def verify(plan,plan_pin,design,design_pin,primary_submissions,
           reference_report,reference_pin,third_submissions,receipt,receipt_pin):
    qual.open_envelope(receipt,REPORT,receipt_pin)
    rebuilt=report(plan,plan_pin,design,design_pin,primary_submissions,
                   reference_report,reference_pin,third_submissions)
    qual.require(qual.canonical(rebuilt)==qual.canonical(receipt),
                 "third-reader report does not replay")
    return rebuilt
