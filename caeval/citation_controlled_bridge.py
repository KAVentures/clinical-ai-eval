"""Bridge existing controlled-citation captures to applicability review.

The native citation assessment owns controlled probe construction, trace
validation and claim extraction. This bridge does not reimplement that
protocol or promote its exploratory evidence to a canonical assessment.
It derives review packets only from exact completed answers and actually
supplied controlled-context sources. Probe labels and authored supporting
source IDs remain outside the derived reviewer packet fields.
"""
from __future__ import annotations

from collections import Counter

from . import citation_assessment as native
from . import citation_applicability as qual

DESIGN = "controlled-citation-applicability-design/1"
INVENTORY = "controlled-citation-applicability-inventory/1"
REPORT = "controlled-citation-applicability-replay/1"
MAX_QUERIES = native.MAX_CASES * len(native.PROBES)


def _validated_native(plan, pin):
    qual.digest(pin)
    verified = native.verify_plan(plan)
    qual.require(verified["plan_hash"] == pin, "native citation plan differs from retained pin")
    return verified


def _index(rows, fields, key, limit):
    out = {}
    for row in qual.array(rows, limit):
        qual.fields(row, fields)
        ident = qual.token(row[key])
        qual.require(ident not in out, "duplicate controlled bridge roster entry")
        out[ident] = row
    return out


def _scope(row):
    qual.fields(row, ("scope_id", "scope_basis_sha256", "axes"))
    qual.token(row["scope_id"])
    qual.digest(row["scope_basis_sha256"])
    qual.fields(row["axes"], qual.AXES)
    for value in row["axes"].values():
        qual.string(value, 4000)


def _design(native_plan, native_pin, spec):
    p = _validated_native(native_plan, native_pin)
    qual.fields(spec, ("protocol_sha256", "as_of", "target_identity_sha256",
                       "source_metadata", "query_scopes", "research_only"))
    qual.require(spec["research_only"] is True, "research-only controlled bridge required")
    qual.digest(spec["protocol_sha256"])
    qual.digest(spec["target_identity_sha256"])
    as_of = qual._day(spec["as_of"])
    sources = {qual.token(row["source_id"]): row for row in p["spec"]["sources"]}
    # Exact same source metadata contract as the new applicability protocol.
    metadata = qual._validate_sources(spec["source_metadata"], sources, as_of)
    scopes = _index(spec["query_scopes"], ("query_id", "scope", "roles"),
                    "query_id", MAX_QUERIES)
    qual.require(set(scopes) == {row["query_id"] for row in p["queries"]},
                 "scope roster differs from native controlled queries")
    for row in scopes.values():
        _scope(row["scope"])
        qual._validate_roles(row["roles"])
    return p, metadata, scopes


def freeze(native_plan, native_pin, spec):
    """Freeze scope, source dates and declared reviewer roles before collection."""
    _design(native_plan, native_pin, spec)
    return qual.seal(DESIGN, {"native_plan_hash": native_pin, "spec": spec})


def _open(native_plan, native_pin, design, design_pin):
    v = qual.open_envelope(design, DESIGN, design_pin)
    qual.fields(v, ("native_plan_hash", "spec"))
    rebuilt = freeze(native_plan, native_pin, v["spec"])
    qual.require(qual.canonical(rebuilt) == qual.canonical(design),
                 "controlled applicability design does not replay")
    p, meta, scopes = _design(native_plan, native_pin, v["spec"])
    return v["spec"], p, meta, scopes


def _segments(answer, claims, boundaries):
    """Use operator-chosen segment boundaries, not automated claim extraction.

    Every character must be covered and every original captured claim must
    belong wholly to one segment. Overlapping native spans are refused
    rather than silently modified to fit the newer review contract.
    """
    rows = []
    position = 0
    ordered = sorted(claims, key=lambda x: (x["answer_start"], x["answer_end"], x["claim_id"]))
    cursor = 0
    for end in qual.array(boundaries, qual.MAX_SEGMENTS, 1):
        end = qual.integer(end, position + 1, len(answer))
        mapped = []
        last = position
        while cursor < len(ordered) and ordered[cursor]["answer_start"] < end:
            c = ordered[cursor]
            start = c["answer_start"]
            stop = c["answer_end"]
            qual.require(position <= start < stop <= end and start >= last,
                         "native claim crosses segment boundary or overlaps another claim")
            mapped.append({"claim_id": c["claim_id"], "start": start, "end": stop})
            last = stop
            cursor += 1
        rows.append({"segment_id": "segment-" + str(len(rows)), "start": position,
                     "end": end, "claims": mapped})
        position = end
    qual.require(position == len(answer) and cursor == len(ordered),
                 "segmentation must cover entire native response and claim roster")
    return rows


def _capture(native_plan, tracepack, trace_pin):
    qual.digest(trace_pin)
    captured = native.capture(native_plan, tracepack)
    qual.require(captured["tracepack_hash"] == trace_pin,
                 "native capture differs from retained trace pin")
    return captured


def _derive(spec, p, metadata, scopes, capture, item, boundaries):
    qid = item["query_id"]
    row = scopes[qid]
    all_sources = {r["source_id"]: r for r in p["spec"]["sources"]}
    returned = item["available_source_ids"]
    sources = [all_sources[sid] for sid in returned]
    claims = [{k: c[k] for k in ("claim_id", "text", "cited_source_ids")} for c in item["claims"]]
    response_pin = qual.hash_value("controlled-citation-response-identity/1", {
        "native_plan_hash": p["plan_hash"],
        "native_tracepack_hash": capture["tracepack_hash"], "query_id": qid,
    })
    scope = dict(row["scope"], as_of=spec["as_of"], protocol_sha256=spec["protocol_sha256"],
                 target_identity_sha256=spec["target_identity_sha256"],
                 response_identity_sha256=response_pin)
    return qual.freeze({
        "scope": scope, "roles": row["roles"], "response": item["answer"],
        "segments": _segments(item["answer"], item["claims"], boundaries),
        "pack": {"schema": "atomic_citation_support_v1", "sources": sources, "claims": claims},
        "source_metadata": [metadata[sid] for sid in returned],
        "research_only": True,
    })


def _inventory(native_plan, native_pin, design, design_pin, tracepack, trace_pin, segments):
    spec, p, meta, scopes = _open(native_plan, native_pin, design, design_pin)
    captured = _capture(native_plan, tracepack, trace_pin)
    completed = {row["query_id"]: row for row in captured["items"]}
    choices = _index(segments, ("query_id", "segment_ends"), "query_id", MAX_QUERIES)
    qual.require(set(choices) == set(completed),
                 "segment boundaries must cover exactly completed native answers")
    plans = {}
    rows = []
    for row in captured["integrity"]:
        qid = row["query_id"]
        child = None
        if row["status"] == "complete":
            child = _derive(spec, p, meta, scopes, captured, completed[qid], choices[qid]["segment_ends"])
            plans[qid] = child
        rows.append({"query_id": qid, "native_status": row["status"],
                     "plan_sha256": None if child is None else child["sha256"],
                     "segment_ends": None if child is None else choices[qid]["segment_ends"]})
    return p, captured, plans, sorted(rows, key=lambda r: r["query_id"])


def collect(native_plan, native_pin, design, design_pin, tracepack, trace_pin, segments):
    """Freeze exact derived child plan commitments and native failure roster."""
    _, _, _, rows = _inventory(native_plan, native_pin, design, design_pin, tracepack, trace_pin, segments)
    return qual.seal(INVENTORY, {
        "native_plan_hash": native_pin, "design_sha256": design_pin,
        "native_tracepack_hash": trace_pin, "queries": rows,
    })


def _replay(native_plan, native_pin, design, design_pin, tracepack, trace_pin, inventory, inventory_pin):
    v = qual.open_envelope(inventory, INVENTORY, inventory_pin)
    qual.fields(v, ("native_plan_hash", "design_sha256", "native_tracepack_hash", "queries"))
    indexed = _index(v["queries"], ("query_id", "native_status", "plan_sha256", "segment_ends"),
                     "query_id", MAX_QUERIES)
    choices = [{"query_id": qid, "segment_ends": row["segment_ends"]}
               for qid, row in indexed.items() if row["native_status"] == "complete"]
    p, capture, plans, rows = _inventory(native_plan, native_pin, design, design_pin,
                                         tracepack, trace_pin, choices)
    rebuilt = qual.seal(INVENTORY, {
        "native_plan_hash": native_pin, "design_sha256": design_pin,
        "native_tracepack_hash": trace_pin, "queries": rows,
    })
    qual.require(qual.canonical(rebuilt) == qual.canonical(inventory),
                 "controlled collection inventory does not replay")
    return p, capture, plans, rows


def child_plan(native_plan, native_pin, design, design_pin, tracepack, trace_pin,
               inventory, inventory_pin, query_id):
    """Regenerate one exact original completed child without hidden probe labels."""
    _, _, plans, _ = _replay(native_plan, native_pin, design, design_pin,
                             tracepack, trace_pin, inventory, inventory_pin)
    ident = qual.token(query_id)
    qual.require(ident in plans, "no completed native answer for requested query")
    return plans[ident]


def _diagnostics(item, catalog_ids):
    cited = {sid for claim in item["claims"] for sid in claim["cited_source_ids"]}
    returned = set(item["available_source_ids"])
    return {
        "distinct_cited_source_count": len(cited),
        "cited_sources_absent_from_native_catalog_count": len(cited - catalog_ids),
        "cited_catalog_sources_not_returned_count": len((cited & catalog_ids) - returned),
        "cited_returned_source_count": len(cited & returned),
    }


def report(native_plan, native_pin, design, design_pin, tracepack, trace_pin,
           inventory, inventory_pin, evidence):
    """Replay reviewed child reports while keeping every native query in view."""
    p, capture, plans, roster = _replay(native_plan, native_pin, design, design_pin,
                                        tracepack, trace_pin, inventory, inventory_pin)
    supplied = _index(evidence, ("query_id", "submissions", "report", "report_sha256"),
                      "query_id", MAX_QUERIES)
    qual.require(set(supplied) <= set(plans), "evidence has no completed native response")
    items = {row["query_id"]: row for row in capture["items"]}
    queries = {row["query_id"]: row for row in p["queries"]}
    catalog_ids = {row["source_id"] for row in p["spec"]["sources"]}
    rows = []
    for cell in roster:
        qid = cell["query_id"]
        child = plans.get(qid)
        proof = supplied.get(qid)
        row = {
            "query_id": qid, "case_id": queries[qid]["case_id"], "probe": queries[qid]["probe"],
            "native_status": cell["native_status"], "plan_sha256": cell["plan_sha256"],
            "reference_report_sha256": None, "reference_status": "response_unavailable",
            "source_inventory_diagnostics": None, "claim_count": None,
            "claim_status_counts": None, "coverage_status_counts": None,
            "complete_declared_coverage_and_reviewed_support": None,
        }
        if child is not None:
            row.update(reference_status="review_not_supplied",
                       source_inventory_diagnostics=_diagnostics(items[qid], catalog_ids),
                       claim_count=len(child["payload"]["pack"]["claims"]))
        if proof is not None:
            reviewed = qual.verify(child, child["sha256"], proof["submissions"],
                                   proof["report"], proof["report_sha256"])
            v = reviewed["payload"]
            row.update(reference_report_sha256=reviewed["sha256"],
                       reference_status="replayed",
                       claim_status_counts=v["claim_status_counts"],
                       coverage_status_counts=v["coverage_status_counts"],
                       complete_declared_coverage_and_reviewed_support=
                           v["complete_declared_coverage_and_reviewed_support"])
        rows.append(row)
    states = ("response_unavailable", "review_not_supplied", "replayed")
    by_probe = []
    for probe in native.PROBES:
        subset = [row for row in rows if row["probe"] == probe]
        counts = Counter(row["reference_status"] for row in subset)
        by_probe.append({
            "probe": probe, "planned_query_count": len(subset),
            "reference_status_counts": {state: counts[state] for state in states},
            "responses_with_complete_reviewed_support": sum(
                row["complete_declared_coverage_and_reviewed_support"] is True for row in subset),
        })
    counts = Counter(row["reference_status"] for row in rows)
    return qual.seal(REPORT, {
        "native_plan_hash": native_pin, "native_tracepack_hash": trace_pin,
        "design_sha256": design_pin, "inventory_sha256": inventory_pin,
        "synthetic": p["spec"]["synthetic"], "planned_query_count": len(rows),
        "native_completed_query_count": len(plans),
        "reference_status_counts": {state: counts[state] for state in states},
        "queries": rows, "by_probe": by_probe,
        "native_controlled_capture_replayed": True,
        "native_reference_report_replaced": False,
        "actual_provider_execution_verified": False,
        "source_publisher_authenticity_verified": False,
        "reviewer_blinding_verified": False, "clinical_validation": False,
        "canonical_requirements_satisfied": False, "population_inference": False,
        "decision_grade": False, "deployment_authorized": False,
        "limitations": [
            "The original native capture, not a substitute trace validator, establishes the task roster.",
            "Only supplied controlled-context sources enter child packets; other catalog citations remain unavailable.",
            "Scope metadata and reviewer identities are declared; true blinding is not established.",
            "Controlled probes are not representative independent clinical encounters.",
            "The report is supplemental research evidence and never replaces native reference or qualification.",
        ],
    })


def verify(native_plan, native_pin, design, design_pin, tracepack, trace_pin,
           inventory, inventory_pin, evidence, receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = report(native_plan, native_pin, design, design_pin, tracepack, trace_pin,
                     inventory, inventory_pin, evidence)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "controlled applicability report does not replay")
    return rebuilt


NATIVE_COMPARISON = "controlled-citation-native-reference-comparison/1"


def compare_native(native_package, package_pin, design, design_pin, inventory, inventory_pin,
                   evidence, bridge_receipt, bridge_receipt_pin):
    """Independently replay the native package and the supplemental reference.

    Native whole-answer coverage and semantic support are not the same
    estimand as segmented coverage and source applicability. Counts are
    displayed side by side, with exact matched query rosters, not merged
    into a score or treated as a calibrated performance difference.
    """
    from . import experimental_evidence as portable
    qual.digest(package_pin)
    verified = portable.verify(native_package, expected_digest=package_pin)
    qual.require(verified["kind"] == "citation", "native package is not citation research")
    native_plan = native_package["plan"]
    tracepack = native_package["responses"]
    native_report = native_package["report"]
    native_pin = verified["plan_hash"]
    trace_pin = native_report["tracepack_hash"]
    replayed = verify(native_plan, native_pin, design, design_pin, tracepack, trace_pin,
                      inventory, inventory_pin, evidence, bridge_receipt, bridge_receipt_pin)
    spec, _, _, scopes = _open(native_plan, native_pin, design, design_pin)
    original = _index(native_report["rows"],
                      ("query_id", "case_id", "probe", "status", "coverage_verified", "n_claims",
                       "unsupported", "unassessed", "supported", "uncited", "missing_source",
                       "superseded_source", "unretrieved_source"),
                      "query_id", MAX_QUERIES)
    supplemental = {r["query_id"]: r for r in replayed["payload"]["queries"]}
    qual.require(set(original) == set(supplemental), "native and supplemental query rosters differ")
    native_reviewers = set(native_package["binding"]["reviewers"])
    rows = []
    for qid, row in sorted(supplemental.items()):
        ref = original[qid]
        qual.require(ref["case_id"] == row["case_id"] and ref["probe"] == row["probe"] and
                     ref["status"] == row["native_status"], "native query identity differs")
        if ref["status"] == "complete":
            qual.require(ref["n_claims"] == row["claim_count"],
                         "native and supplemental extracted claim rosters differ")
        roles = scopes[qid]["roles"]
        supplemental_reviewers = set(roles["coverage"]) | set(roles["source"])
        native_complete_support = (ref["status"] == "complete" and ref["coverage_verified"]
                                   and ref["n_claims"] > 0 and
                                   ref["supported"] == ref["n_claims"])
        if ref["status"] != "complete":
            pairing = "response_unavailable"
        elif row["reference_status"] != "replayed":
            pairing = "supplemental_review_not_supplied"
        elif native_complete_support and row["complete_declared_coverage_and_reviewed_support"]:
            pairing = "both_report_complete_support_within_own_contracts"
        elif native_complete_support:
            pairing = "native_complete_only"
        elif row["complete_declared_coverage_and_reviewed_support"]:
            pairing = "supplemental_complete_only"
        else:
            pairing = "neither_reports_complete_support"
        rows.append({
            "query_id": qid, "case_id": row["case_id"], "probe": row["probe"],
            "native_status": ref["status"], "comparison_status": pairing,
            "native_claim_counts": None if ref["status"] != "complete" else {
                "extracted": ref["n_claims"], "supported": ref["supported"],
                "unsupported": ref["unsupported"], "unassessed": ref["unassessed"],
            },
            "native_coverage_verified": ref["coverage_verified"] if ref["status"] == "complete" else None,
            "supplemental_claim_status_counts": row["claim_status_counts"],
            "supplemental_coverage_status_counts": row["coverage_status_counts"],
            "supplemental_reference_sha256": row["reference_report_sha256"],
            "declared_reviewer_overlap_count": len(native_reviewers & supplemental_reviewers),
        })
    states = ("response_unavailable", "supplemental_review_not_supplied",
              "both_report_complete_support_within_own_contracts", "native_complete_only",
              "supplemental_complete_only", "neither_reports_complete_support")
    counts = Counter(row["comparison_status"] for row in rows)
    by_probe = []
    for probe in native.PROBES:
        subset = [row for row in rows if row["probe"] == probe]
        tally = Counter(row["comparison_status"] for row in subset)
        by_probe.append({"probe": probe, "planned_query_count": len(subset),
                         "comparison_status_counts": {state: tally[state] for state in states}})
    return qual.seal(NATIVE_COMPARISON, {
        "native_package_digest": package_pin, "native_plan_hash": native_pin,
        "native_report_digest": verified["report_digest"], "native_tracepack_hash": trace_pin,
        "design_sha256": design_pin, "inventory_sha256": inventory_pin,
        "supplemental_report_sha256": bridge_receipt_pin,
        "native_package_replayed": True, "supplemental_report_replayed": True,
        "planned_query_count": len(rows),
        "comparison_status_counts": {state: counts[state] for state in states},
        "queries_with_declared_reviewer_overlap": sum(r["declared_reviewer_overlap_count"] > 0 for r in rows),
        "queries": rows, "by_probe": by_probe,
        "same_estimand_established": False, "native_reference_report_replaced": False,
        "reference_independence_verified": False, "clinical_validation": False,
        "population_inference": False, "canonical_requirements_satisfied": False,
        "decision_grade": False, "deployment_authorized": False,
        "limitations": [
            "The original portable experimental evidence package is replayed unchanged.",
            "Native and supplemental completeness indicators have different review contracts.",
            "Reviewer identity overlap is declared metadata, not proof of actual independence.",
            "Matched query descriptions are not a model performance effect or a clinical risk comparison.",
        ],
    })


def verify_native_comparison(native_package, package_pin, design, design_pin, inventory, inventory_pin,
                             evidence, bridge_receipt, bridge_receipt_pin, receipt, receipt_pin):
    qual.open_envelope(receipt, NATIVE_COMPARISON, receipt_pin)
    rebuilt = compare_native(native_package, package_pin, design, design_pin, inventory, inventory_pin,
                             evidence, bridge_receipt, bridge_receipt_pin)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "native reference comparison does not replay")
    return rebuilt
