"""Replay retained source and execution evidence for native controlled citation studies.

Reuses the original native capture, existing source catalog, and retained
execution binding contracts. No additional clinical scorer or risk ledger.
All inputs are restricted evidence; no network or provider call is made.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_controlled_bridge as bridge
from . import citation_source_catalog as source_catalog
from . import citation_retained_execution as retained

SCHEMA = "controlled-citation-retained-provenance/1"
SOURCE_MATCH = "controlled-citation-source-catalog-replay/1"
MAX_RETAINED_TOTAL = retained.MAX_TOTAL_RETAINED_BYTES
STATES = ("response_unavailable", "retained_execution_not_supplied", "replayed")


def verify_source_catalog(native_plan, native_pin, design, design_pin,
                          catalog, catalog_pin, documents, policy_pin):
    """Match every controlled source to the exact retained source extraction.

    The native source catalog can be a subset of a larger retained catalog.
    Extra retained sources never enter the original controlled response
    roster. The source metadata was pinned by the bridge design; it cannot
    be silently replaced to match a different source snapshot.
    """
    spec, p, metadata, _ = bridge._open(native_plan, native_pin, design, design_pin)
    c, _, entries = source_catalog._open(catalog, catalog_pin)
    qual.require(c["source_policy_sha256"] == qual.digest(policy_pin),
                 "source catalog policy differs from expected retained policy")
    qual.require(c["as_of"] == spec["as_of"], "source catalog cutoff differs from bridge design")
    expected = {row["source_id"]: row for row in p["spec"]["sources"]}
    qual.require(set(expected) <= set(entries), "controlled source not in retained catalog")
    extracted = source_catalog.extract(catalog, catalog_pin, documents, sorted(expected))
    actual = {row["source_id"]: row for row in extracted["sources"]}
    actual_meta = {row["source_id"]: row for row in extracted["source_metadata"]}
    for sid, source in expected.items():
        qual.require(qual.canonical(source) == qual.canonical(actual[sid]) and
                     qual.canonical(metadata[sid]) == qual.canonical(actual_meta[sid]),
                     "controlled source or provenance differs from retained extraction")
    return qual.seal(SOURCE_MATCH, {
        "native_plan_hash": native_pin, "design_sha256": design_pin,
        "catalog_sha256": catalog_pin, "source_policy_sha256": policy_pin,
        "controlled_source_count": len(expected), "retained_catalog_source_count": len(entries),
        "retained_catalog_document_count": len(c["documents"]),
        "controlled_source_binding_sha256s": sorted(row["sha256"] for row in extracted["bindings"]),
        "all_controlled_sources_replayed": True,
        "publisher_authenticity_verified": False, "actual_retrieval_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def _proofs(rows):
    return bridge._index(rows, ("query_id", "input", "input_sha256", "execution",
                                "execution_sha256", "binding", "binding_sha256"),
                         "query_id", bridge.MAX_QUERIES)


def report(native_plan, native_pin, design, design_pin, tracepack, trace_pin,
           inventory, inventory_pin, policy, policy_pin, source_proof, execution_proofs):
    """Replay available retained provenance without fabricating missing execution evidence.

    Each supplied input must contain the exact original native controlled
    prompt and the scope basis frozen in the bridge design. Each supplied
    returned response must match the original child and returned source
    roster. The original source catalog is verified independently of the
    per-query subset exposed to reviewers.
    """
    p, capture, plans, roster = bridge._replay(native_plan, native_pin, design, design_pin,
                                               tracepack, trace_pin, inventory, inventory_pin)
    retained._policy(policy, policy_pin)
    match = None
    if source_proof is not None:
        qual.fields(source_proof, ("catalog", "catalog_sha256", "documents"))
        match = verify_source_catalog(native_plan, native_pin, design, design_pin,
                                      source_proof["catalog"], source_proof["catalog_sha256"],
                                      source_proof["documents"], policy_pin)
    proofs = _proofs(execution_proofs)
    qual.require(set(proofs) <= set(plans), "retained execution proof has no completed native response")
    queries = {row["query_id"]: row for row in p["queries"]}
    items = {row["query_id"]: row for row in capture["items"]}
    used_execution_pins = set()
    used_execution_ids = set()
    total_bytes = 0
    rows = []
    for cell in roster:
        qid = cell["query_id"]
        child = plans.get(qid)
        proof = proofs.get(qid)
        row = {
            "query_id": qid, "native_status": cell["native_status"],
            "child_plan_sha256": cell["plan_sha256"],
            "proof_status": "response_unavailable" if child is None else "retained_execution_not_supplied",
            "retained_binding_sha256": None, "input_artifact_sha256": None,
            "execution_sha256": None, "cited_sources_not_returned_count": None,
        }
        if proof is not None:
            inp = retained._input(proof["input"], proof["input_sha256"])
            run = retained._execution(proof["execution"], proof["execution_sha256"])
            qual.require(inp["input_text"] == queries[qid]["query"],
                         "retained input text differs from exact native controlled prompt")
            qual.require(proof["execution_sha256"] not in used_execution_pins and
                         run["execution_id"] not in used_execution_ids,
                         "retained execution reused across controlled queries")
            used_execution_pins.add(proof["execution_sha256"])
            used_execution_ids.add(run["execution_id"])
            total_bytes += len(inp["input_text"].encode("utf-8")) + len(run["response_text"].encode("utf-8"))
            qual.require(total_bytes <= MAX_RETAINED_TOTAL, "retained controlled execution byte budget exceeded")
            result = retained.verify_binding(child, child["sha256"], proof["input"], proof["input_sha256"],
                                             policy, policy_pin, proof["execution"], proof["execution_sha256"],
                                             proof["binding"], proof["binding_sha256"])
            diag = bridge._diagnostics(items[qid], {s["source_id"] for s in p["spec"]["sources"]})
            qual.require(result["payload"]["cited_sources_not_returned_count"] ==
                         diag["cited_sources_absent_from_native_catalog_count"] +
                         diag["cited_catalog_sources_not_returned_count"],
                         "retained citation inventory differs from native controlled response")
            row.update(proof_status="replayed", retained_binding_sha256=result["sha256"],
                       input_artifact_sha256=proof["input_sha256"],
                       execution_sha256=proof["execution_sha256"],
                       cited_sources_not_returned_count=result["payload"]["cited_sources_not_returned_count"])
        rows.append(row)
    counts = Counter(row["proof_status"] for row in rows)
    by_probe = []
    for probe in bridge.native.PROBES:
        subset = [row for row in rows if queries[row["query_id"]]["probe"] == probe]
        tally = Counter(row["proof_status"] for row in subset)
        by_probe.append({"probe": probe, "planned_query_count": len(subset),
                         "proof_status_counts": {state: tally[state] for state in STATES}})
    return qual.seal(SCHEMA, {
        "native_plan_hash": native_pin, "native_tracepack_hash": trace_pin,
        "design_sha256": design_pin, "inventory_sha256": inventory_pin,
        "source_policy_sha256": policy_pin,
        "controlled_source_catalog_receipt": match,
        "source_catalog_replayed": match is not None,
        "planned_query_count": len(rows),
        "proof_status_counts": {state: counts[state] for state in STATES},
        "all_completed_response_artifacts_replayed": counts["retained_execution_not_supplied"] == 0,
        "all_planned_response_artifacts_replayed": counts["replayed"] == len(rows),
        "retained_execution_text_bytes_replayed": total_bytes,
        "queries": rows, "by_probe": by_probe,
        "publisher_authenticity_verified": False, "actual_provider_execution_verified": False,
        "actual_input_delivery_verified": False, "actual_retrieval_execution_verified": False,
        "actual_source_policy_execution_verified": False, "clinical_validation": False,
        "canonical_requirements_satisfied": False, "decision_grade": False, "deployment_authorized": False,
        "limitations": [
            "The original native capture and separately retained text artifacts are replayed, not runtime instrumentation.",
            "Controlled source catalog metadata is not proof of publisher authenticity or medical truth.",
            "A missing proof or failed response remains in the native planned denominator.",
            "Replay completeness does not establish favorable results, clinical safety or deployment authority.",
        ],
    })


def verify(native_plan, native_pin, design, design_pin, tracepack, trace_pin,
           inventory, inventory_pin, policy, policy_pin, source_proof, execution_proofs,
           receipt, receipt_pin):
    qual.open_envelope(receipt, SCHEMA, receipt_pin)
    rebuilt = report(native_plan, native_pin, design, design_pin, tracepack, trace_pin,
                     inventory, inventory_pin, policy, policy_pin, source_proof, execution_proofs)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "controlled retained provenance does not replay")
    return rebuilt
