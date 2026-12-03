"""Two-stage offline operator workflow for the existing retained citation study.

No additional clinical scoring, persistence or authorization engine is
introduced. The existing cohort, protected lock, diagnostics and handoff
remain the only calculation engines. Independent pins must be retained
outside this workflow. The sealed stage is not proof of actual chronology.
All inputs and outputs remain restricted research material.
"""
from __future__ import annotations

from . import citation_applicability as qual
from . import citation_applicability_cohort as cohort
from . import citation_evaluator_cohort as evaluator
from . import citation_evaluator_cohort_retained as retained
from . import citation_protected_policy_cohort as policy
from . import citation_protected_retained_cohort as protected
from . import citation_research_separation as separation
from . import citation_retained_cohort_handoff as handoff
from . import citation_retained_group_routing as routing
from . import citation_retained_group_integrity as integrity
from . import citation_retained_source_lineage as lineage
from . import citation_retained_reference_revision as revision

MANIFEST = "citation-retained-study-input-manifest/1"
PREPARED = "citation-retained-study-prepared/1"
ATTACHMENT = "citation-retained-study-reference-attachment/1"
RESULT = "citation-retained-study-result/1"
CHANGE = "citation-retained-study-reference-change/1"
INPUT_DIGEST = "citation-retained-study-input/1"
MAX_INPUT_BYTES = 48 * 1024 * 1024
MAX_BUNDLE_BYTES = 24 * 1024 * 1024
MATCHED_SCHEMAS = {
    "cohort_design": cohort.DESIGN, "inventory": cohort.INVENTORY,
    "evaluator_design": evaluator.DESIGN, "design": retained.DESIGN,
}
PROTECTED_SCHEMAS = {
    **MATCHED_SCHEMAS, "design": protected.DESIGN, "split": separation.DESIGN,
    "policy_design": policy.DESIGN, "retained_design": retained.DESIGN,
}
PRE_ARRAYS = ("plans", "attempt_sets")
AUDIT_ARRAYS = ("access", "attestations")
COMPONENTS = handoff.COMPONENTS


def _schemas(scope):
    qual.require(scope in ("matched", "protected"), "unknown study scope")
    return MATCHED_SCHEMAS if scope == "matched" else PROTECTED_SCHEMAS


def _same(actual, expected, message):
    qual.require(qual.canonical(actual) == qual.canonical(expected), message)


def _selection(spec):
    qual.fields(spec, ("handoff_spec", "selected_components", "research_only"))
    qual.require(spec["research_only"] is True, "research-only study required")
    handoff._spec(spec["handoff_spec"])
    selected = qual.array(spec["selected_components"], len(COMPONENTS))
    qual.require(all(isinstance(name, str) and name in COMPONENTS for name in selected)
                 and len(set(selected)) == len(selected), "unknown or duplicate selected component")
    # Explicit selection can omit a required component: the handoff will
    # show that missing requirement. Never silently add it after freezing.
    return spec


def _entry(name, value, schema, pin):
    raw_size = len(qual.canonical(value))
    digest = qual.hash_value(INPUT_DIGEST, [name, value])
    if schema is not None:
        qual.open_envelope(value, schema, pin)
    else:
        qual.require(pin is None, "non-envelope input cannot declare native pin")
    return {"role": name, "native_schema": schema, "native_sha256": pin,
            "canonical_bytes": raw_size, "role_bound_sha256": digest}


def _entries(inputs, schemas, arrays, pins):
    qual.fields(inputs, (*schemas, *arrays))
    qual.fields(pins, tuple(schemas))
    result = []
    total = 0
    for name in sorted(inputs):
        schema = schemas.get(name)
        pin = None if schema is None else qual.digest(pins[name])
        if schema is None:
            qual.require(isinstance(inputs[name], list), "study input roster must be an array")
        row = _entry(name, inputs[name], schema, pin)
        total += row["canonical_bytes"]
        qual.require(total <= MAX_INPUT_BYTES, "aggregate study input budget exceeded")
        result.append(row)
    return result, total


def _bundle(schema, payload):
    result = qual.seal(schema, payload)
    qual.require(len(qual.canonical(result)) <= MAX_BUNDLE_BYTES, "study bundle exceeds publication budget")
    return result


def freeze(scope, spec, inputs, pins):
    """Commit exact role-bound inputs and original independent native pins.

    This is a collection manifest, not proof the protocol was registered
    before collection. No physician reference or audit is accepted here.
    """
    schemas = _schemas(scope)
    spec = _selection(spec)
    entries, total = _entries(inputs, schemas, PRE_ARRAYS, pins)
    return _bundle(MANIFEST, {
        "scope": scope, "spec": spec, "entries": entries,
        "aggregate_canonical_input_bytes": total,
        "reference_labels_consumed": False, "prospective_registration_verified": False,
        "research_only": True,
    })


def _open_manifest(inputs, manifest, manifest_pin):
    p = qual.open_envelope(manifest, MANIFEST, manifest_pin)
    qual.fields(p, ("scope", "spec", "entries", "aggregate_canonical_input_bytes",
                    "reference_labels_consumed", "prospective_registration_verified", "research_only"))
    schemas = _schemas(p["scope"])
    pins = {}
    seen = set()
    for row in qual.array(p["entries"], len(schemas) + len(PRE_ARRAYS)):
        qual.fields(row, ("role", "native_schema", "native_sha256", "canonical_bytes", "role_bound_sha256"))
        name = row["role"]
        qual.require(isinstance(name, str) and name in inputs and name not in seen,
                     "unknown or duplicate manifest role")
        seen.add(name)
        if name in schemas:
            pins[name] = qual.digest(row["native_sha256"])
    rebuilt = freeze(p["scope"], p["spec"], inputs, pins)
    _same(rebuilt, manifest, "study input manifest does not replay")
    return p, pins


def _pairs(inputs, pins, names):
    return tuple(value for name in names for value in (inputs[name], pins[name]))


def _arguments(scope, inputs, pins):
    prefix = ("cohort_design", "inventory")
    if scope == "matched":
        names = (*prefix, "evaluator_design", "design")
    else:
        names = (*prefix, "split", "evaluator_design", "policy_design", "retained_design", "design")
    return (*_pairs(inputs, pins, names), inputs["plans"], inputs["attempt_sets"])


def _design_arguments(scope, inputs, pins):
    names = ("cohort_design", "evaluator_design", "design")
    if scope == "protected":
        names = ("cohort_design", "split", "evaluator_design", "policy_design",
                 "retained_design", "design")
    return _pairs(inputs, pins, names)


def _modules(scope):
    if scope == "matched":
        return retained, lineage.report, lineage.verify, handoff.freeze, handoff.report
    return protected, lineage.protected_report, lineage.verify_protected, handoff.freeze_protected, handoff.protected_report


def prepare(inputs, manifest, manifest_pin):
    """Produce the existing reference-free lock and selected lineage receipt."""
    p, pins = _open_manifest(inputs, manifest, manifest_pin)
    scope, spec = p["scope"], p["spec"]
    base, source_report, _, freeze_handoff, _ = _modules(scope)
    args = _arguments(scope, inputs, pins)
    lock = base.lock(*args)
    locked = (*args, lock, lock["sha256"])
    hd = freeze_handoff(*_design_arguments(scope, inputs, pins), spec["handoff_spec"])
    source = source_report(*locked) if "source_lineage" in spec["selected_components"] else None
    return _prepared_receipt(scope, manifest_pin, lock, hd, source)


def _prepared_receipt(scope, manifest_pin, lock, hd, source):
    """Canonical assembly only; callers establish their own replay boundary."""
    return _bundle(PREPARED, {
        "scope": scope, "input_manifest_sha256": manifest_pin,
        "lock_receipt": lock, "handoff_design": hd, "source_lineage": source,
        "reference_labels_consumed": False, "actual_provider_execution_verified": False,
        "prospective_registration_verified": False, "clinical_validation": False,
        "decision_grade": False, "deployment_authorized": False,
    })


def verify_prepared(inputs, manifest, manifest_pin, prepared, prepared_pin):
    qual.open_envelope(prepared, PREPARED, prepared_pin)
    rebuilt = prepare(inputs, manifest, manifest_pin)
    _same(rebuilt, prepared, "prepared study does not replay")
    return rebuilt


def _attachment_entries(scope, inputs, separation_pin):
    if scope == "matched":
        qual.require(separation_pin is None, "matched study cannot contain separation pin")
        return _entries(inputs, {}, ("evidence",), {})
    qual.fields(inputs, ("evidence", *AUDIT_ARRAYS, "as_of", "separation_receipt"))
    qual._day(inputs["as_of"])
    schemas = {"separation_receipt": separation.REPORT}
    subset = {k: v for k, v in inputs.items() if k != "as_of"}
    entries, total = _entries(subset, schemas, ("evidence", *AUDIT_ARRAYS),
                              {"separation_receipt": separation_pin})
    row = _entry("as_of", inputs["as_of"], None, None)
    total += row["canonical_bytes"]
    qual.require(total <= MAX_INPUT_BYTES, "aggregate reference input budget exceeded")
    entries.append(row)
    return sorted(entries, key=lambda x: x["role"]), total


def freeze_attachment(prepared, prepared_pin, reference_inputs, separation_pin=None):
    """Commit an exact reference snapshot without replacing the prior stage.

    This validates the prepared envelope's independent pin, not the
    underlying original inputs. Full prepare replay is mandatory at
    analysis and verification.
    """
    p = qual.open_envelope(prepared, PREPARED, prepared_pin)
    scope = p["scope"]
    _schemas(scope)
    entries, total = _attachment_entries(scope, reference_inputs, separation_pin)
    return _bundle(ATTACHMENT, {
        "scope": scope, "prepared_sha256": prepared_pin,
        "entries": entries, "aggregate_canonical_input_bytes": total,
        "separation_receipt_sha256": separation_pin,
        "previous_reference_superseded": False, "research_only": True,
    })


def _open_attachment(prepared, prepared_pin, reference_inputs, attachment, attachment_pin):
    p = qual.open_envelope(attachment, ATTACHMENT, attachment_pin)
    qual.fields(p, ("scope", "prepared_sha256", "entries", "aggregate_canonical_input_bytes",
                    "separation_receipt_sha256", "previous_reference_superseded", "research_only"))
    rebuilt = freeze_attachment(prepared, prepared_pin, reference_inputs, p["separation_receipt_sha256"])
    _same(rebuilt, attachment, "reference attachment does not replay")
    return p


def _reference_args(scope, locked, reference_inputs, attachment_payload):
    evidence = reference_inputs["evidence"]
    if scope == "matched":
        return (*locked, evidence)
    return (*locked, evidence, reference_inputs["access"], reference_inputs["attestations"],
            reference_inputs["as_of"], reference_inputs["separation_receipt"],
            attachment_payload["separation_receipt_sha256"])


def _component_reports(scope, selected, refs, base, prepared_payload):
    args = (*refs, base, base["sha256"])
    results = {}
    for name in COMPONENTS:
        if name not in selected:
            continue
        if name == "source_lineage":
            receipt = prepared_payload["source_lineage"]
            qual.require(receipt is not None, "selected pre-reference lineage absent")
        else:
            module = routing if name == "group_routing" else integrity
            fn = module.report if scope == "matched" else module.protected_report
            receipt = fn(*args)
        results[name] = {"receipt": receipt, "receipt_sha256": receipt["sha256"]}
    return results


def report(inputs, manifest, manifest_pin, prepared, prepared_pin,
           reference_inputs, attachment, attachment_pin):
    """Independently replay both stages and delegate all report calculations."""
    p, pins = _open_manifest(inputs, manifest, manifest_pin)
    verified = verify_prepared(inputs, manifest, manifest_pin, prepared, prepared_pin)
    stage = verified["payload"]
    ap = _open_attachment(verified, prepared_pin, reference_inputs, attachment, attachment_pin)
    scope = p["scope"]
    base, _, _, _, make_handoff = _modules(scope)
    lock = stage["lock_receipt"]
    locked = (*_arguments(scope, inputs, pins), lock, lock["sha256"])
    refs = _reference_args(scope, locked, reference_inputs, ap)
    original = base.report(*refs)
    selected = p["spec"]["selected_components"]
    supplements = _component_reports(scope, selected, refs, original, stage)
    hd = stage["handoff_design"]
    result = make_handoff(*refs, original, original["sha256"], hd, hd["sha256"], supplements)
    return _result_receipt(scope, manifest_pin, prepared_pin, attachment_pin, original, supplements, result)


def _result_receipt(scope, manifest_pin, prepared_pin, attachment_pin, original, supplements, result):
    """Assemble native receipts without implying that their inputs were replayed."""
    return _bundle(RESULT, {
        "scope": scope, "input_manifest_sha256": manifest_pin,
        "prepared_sha256": prepared_pin, "reference_attachment_sha256": attachment_pin,
        "original_report": original, "supplements": supplements, "handoff": result,
        "all_required_components_replayed": result["payload"]["all_required_components_replayed"],
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "prospective_registration_verified": False, "actual_provider_execution_verified": False,
        "previous_reference_superseded": False,
    })


def verify(inputs, manifest, manifest_pin, prepared, prepared_pin, reference_inputs,
           attachment, attachment_pin, receipt, receipt_pin):
    qual.open_envelope(receipt, RESULT, receipt_pin)
    rebuilt = report(inputs, manifest, manifest_pin, prepared, prepared_pin,
                     reference_inputs, attachment, attachment_pin)
    _same(rebuilt, receipt, "study result does not replay")
    return rebuilt


def _snapshot(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot):
    qual.fields(snapshot, ("reference_inputs", "attachment", "attachment_sha256", "result", "result_sha256"))
    verified = verify(inputs, manifest, manifest_pin, prepared, prepared_pin,
                      snapshot["reference_inputs"], snapshot["attachment"], snapshot["attachment_sha256"],
                      snapshot["result"], snapshot["result_sha256"])
    original = verified["payload"]["original_report"]
    return {"evidence": snapshot["reference_inputs"]["evidence"],
            "receipt": original, "receipt_sha256": original["sha256"]}


def compare_references(inputs, manifest, manifest_pin, prepared, prepared_pin, previous, current):
    """Compare two complete independently replayed snapshots on one lock."""
    p, pins = _open_manifest(inputs, manifest, manifest_pin)
    a, b = [_snapshot(inputs, manifest, manifest_pin, prepared, prepared_pin, item)
            for item in (previous, current)]
    stage = prepared["payload"]
    lock = stage["lock_receipt"]
    locked = (*_arguments(p["scope"], inputs, pins), lock, lock["sha256"])
    if p["scope"] == "protected":
        x, y = previous["reference_inputs"], current["reference_inputs"]
        # The existing revision engine intentionally holds separation
        # evidence fixed. Changing it needs its own independent review.
        for name in (*AUDIT_ARRAYS, "as_of", "separation_receipt"):
            _same(x[name], y[name], "protected separation evidence changed between snapshots")
        pin = previous["attachment"]["payload"]["separation_receipt_sha256"]
        audit = (x["access"], x["attestations"], x["as_of"], x["separation_receipt"], pin)
        change = revision.protected_report(*locked, *audit, a, b)
    else:
        change = revision.report(*locked, a, b)
    return _bundle(CHANGE, {
        "scope": p["scope"], "input_manifest_sha256": manifest_pin, "prepared_sha256": prepared_pin,
        "previous_result_sha256": previous["result_sha256"], "current_result_sha256": current["result_sha256"],
        "revision_report": change, "previous_reference_superseded": False,
        "current_reference_selected_as_truth": False, "clinical_validation": False,
        "decision_grade": False, "deployment_authorized": False,
    })


def verify_change(inputs, manifest, manifest_pin, prepared, prepared_pin, previous, current,
                  receipt, receipt_pin):
    qual.open_envelope(receipt, CHANGE, receipt_pin)
    rebuilt = compare_references(inputs, manifest, manifest_pin, prepared, prepared_pin, previous, current)
    _same(rebuilt, receipt, "study reference change does not replay")
    return rebuilt
