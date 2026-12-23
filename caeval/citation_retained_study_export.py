"""Detached native receipts from an independently replayed study bundle.

This is a transport projection of existing evidence artifacts, not a
second evidence store, signature scheme or safety-case decision engine.
No raw study inputs are exported. Digest commitments, group identities
and small counts are still sensitive restricted research metadata.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_retained_study_bundle as bundle
from . import citation_retained_detached_aggregates as aggregates
from . import citation_retained_detached_supplements as supplements
from . import citation_retained_detached_lock as lock_metadata
from . import citation_retained_detached_reference_bounds as reference_bounds
from . import citation_retained_detached_schema as schema

INDEX = "citation-retained-study-detached-index/1"
FILE_DIGEST = "citation-retained-study-detached-receipt/1"
MAX_EXPORT_BYTES = 48 * 1024 * 1024
BASE_ROLES = ("input_manifest", "pre_reference_lock", "handoff_design",
              "reference_attachment", "original_report", "handoff")
SUPPLEMENT_ROLES = {
    "group_routing": "group_routing", "group_integrity": "group_integrity",
    "source_lineage": "source_lineage",
}


def _authority_payload(p, message="detached evidence claims clinical authority"):
    """Common negative-authority boundary for native metadata readers."""
    qual.require(isinstance(p, dict), "pinned artifact payload must be an object")
    for field in (
        "clinical_validation", "decision_grade", "deployment_authorized",
        "actual_provider_execution_verified", "output_frozen_before_reference_access_verified",
        "prospective_registration_verified", "author_identity_authenticated",
        "provider_training_contamination_excluded", "reviewer_blinding_verified",
        "group_independence_verified", "independence_verified", "policy_selected",
        "actual_review_effectiveness_measured", "actual_clinician_time_measured",
        "clinical_outcomes_measured", "population_inference", "source_metadata_independently_verified",
        "publisher_authenticity_verified", "actual_source_retrieval_verified", "actual_retrieval_verified",
        "source_identity_authenticated", "contamination_excluded",
    ):
        if field in p:
            qual.require(p[field] is False, message)


def _authority(value):
    _authority_payload(value["payload"])


def _native(role, value):
    qual.fields(value, ("schema", "payload", "sha256"))
    schema = qual.string(value["schema"], 200)
    pin = qual.digest(value["sha256"])
    qual.open_envelope(value, schema, pin)
    _authority(value)
    return {
        "role": role, "schema": schema, "native_sha256": pin,
        "canonical_bytes": len(qual.canonical(value)),
        "role_bound_sha256": qual.hash_value(FILE_DIGEST, [role, value]),
    }


def _project(manifest, prepared, attachment, result):
    stage, final = prepared["payload"], result["payload"]
    files = {
        "input_manifest": manifest,
        "pre_reference_lock": stage["lock_receipt"],
        "handoff_design": stage["handoff_design"],
        "reference_attachment": attachment,
        "original_report": final["original_report"],
        "handoff": final["handoff"],
    }
    for name, row in final["supplements"].items():
        qual.require(name in SUPPLEMENT_ROLES, "unknown detached supplement")
        qual.fields(row, ("receipt", "receipt_sha256"))
        receipt = row["receipt"]
        qual.require(receipt["sha256"] == row["receipt_sha256"], "detached supplement pin differs")
        files[SUPPLEMENT_ROLES[name]] = receipt
    if "source_lineage" in files:
        qual.require(qual.canonical(files["source_lineage"]) ==
                     qual.canonical(stage["source_lineage"]), "detached lineage differs from pre-reference stage")
    else:
        qual.require(stage["source_lineage"] is None, "detached lineage omitted from selected study")
    return files


def _index(manifest, prepared, attachment, result, files):
    entries = []
    total = 0
    for role, value in sorted(files.items()):
        row = _native(role, value)
        total += row["canonical_bytes"]
        qual.require(total <= MAX_EXPORT_BYTES, "aggregate detached evidence budget exceeded")
        entries.append(row)
    return _assemble_index(manifest, prepared, attachment, result, files, entries, total)


def _assemble_index(manifest, prepared, attachment, result, files, entries, total):
    """Canonical assembly from already verified native entry commitments."""
    p = result["payload"]
    summary = files["handoff"]["payload"]
    missing = summary["missing_required_components"]
    qual.require(summary["all_required_components_replayed"] == p["all_required_components_replayed"],
                 "detached handoff component status differs")
    for record in summary["components"]:
        name = record["component"]
        qual.require(name in SUPPLEMENT_ROLES, "unknown detached handoff component")
        role = SUPPLEMENT_ROLES[name]
        if role in files:
            qual.require(record["status"] == "replayed" and
                         record["receipt_sha256"] == files[role]["sha256"], "detached component association differs")
        else:
            qual.require(record["status"] == "not_supplied" and record["receipt_sha256"] is None,
                         "missing detached component has claimed replay")
    return qual.seal(INDEX, {
        "scope": p["scope"], "input_manifest_sha256": manifest["sha256"],
        "prepared_sha256": prepared["sha256"], "reference_attachment_sha256": attachment["sha256"],
        "study_result_sha256": result["sha256"], "handoff_sha256": files["handoff"]["sha256"],
        "entries": entries, "aggregate_canonical_receipt_bytes": total,
        "missing_required_components": missing,
        "all_required_components_replayed": p["all_required_components_replayed"],
        "original_bundle_replayed_at_export": True,
        "raw_inputs_included": False, "anonymization_established": False,
        "author_identity_authenticated": False, "actual_provider_execution_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "classification": "restricted_research_metadata",
        "limitations": [
            "The original bundle and all supplied components were replayed before extraction.",
            "The detached files preserve existing native schemas and pins; no scientific results are recomputed.",
            "Standalone index integrity does not prove independent replay or authorship.",
            "Original input custody and independent retained pins remain necessary for full verification.",
            "Digests and small counts may be sensitive; no anonymization or clinical authorization is established.",
        ],
    })


def export(inputs, manifest, manifest_pin, prepared, prepared_pin, reference_inputs,
           attachment, attachment_pin, result, result_pin):
    """Return exact native artifacts and an index after original bundle replay."""
    verified = bundle.verify(inputs, manifest, manifest_pin, prepared, prepared_pin,
                             reference_inputs, attachment, attachment_pin, result, result_pin)
    files = _project(manifest, prepared, attachment, verified)
    index = _index(manifest, prepared, attachment, verified, files)
    return {"index": index, "files": files}


def _same_pin(left, right, message):
    qual.require(qual.digest(left) == qual.digest(right), message)


def _expected_schemas(scope):
    if scope == "matched":
        return {"pre_reference_lock": bundle.retained.STAGE, "original_report": bundle.retained.REPORT,
                "group_routing": bundle.routing.REPORT, "group_integrity": bundle.integrity.REPORT,
                "source_lineage": bundle.lineage.REPORT}
    return {"pre_reference_lock": bundle.protected.STAGE, "original_report": bundle.protected.REPORT,
            "group_routing": bundle.routing.PROTECTED_REPORT, "group_integrity": bundle.integrity.PROTECTED_REPORT,
            "source_lineage": bundle.lineage.PROTECTED_REPORT}


def _manifest_pins(manifest, scope):
    schemas = bundle._schemas(scope)
    p = manifest["payload"]
    qual.fields(p, ("scope", "spec", "entries", "aggregate_canonical_input_bytes",
                    "reference_labels_consumed", "prospective_registration_verified", "research_only"))
    qual.require(p["scope"] == scope and p["reference_labels_consumed"] is False and
                 p["prospective_registration_verified"] is False and p["research_only"] is True,
                 "detached manifest scope or authority differs")
    bundle._selection(p["spec"])
    roles = set(schemas) | set(bundle.PRE_ARRAYS)
    entries = {}
    total = 0
    for row in qual.array(p["entries"], len(roles), len(roles)):
        qual.fields(row, ("role", "native_schema", "native_sha256", "canonical_bytes", "role_bound_sha256"))
        role = row["role"]
        qual.require(isinstance(role, str) and role in roles and role not in entries,
                     "invalid detached manifest role")
        entries[role] = row
    qual.require(list(entries) == sorted(entries), "detached manifest role order differs")
    # Validate the complete role roster before interpreting any role-specific schema.
    for role, row in entries.items():
        qual.require(row["native_schema"] == schemas.get(role), "detached manifest native schema differs")
        if role in schemas:
            qual.digest(row["native_sha256"])
        else:
            qual.require(row["native_sha256"] is None, "array input has native envelope pin")
        qual.digest(row["role_bound_sha256"])
        qual.integer(row["canonical_bytes"], 1, qual.MAX_JSON)
        total += row["canonical_bytes"]
    qual.require(total == qual.integer(p["aggregate_canonical_input_bytes"], 1, bundle.MAX_INPUT_BYTES),
                 "detached manifest byte count differs")
    return {role: entries[role]["native_sha256"] for role in schemas}


def _attachment_metadata(p, scope):
    """Validate the detached commitment roster without reading its inputs."""
    qual.fields(p, ("scope", "prepared_sha256", "entries", "aggregate_canonical_input_bytes",
                    "separation_receipt_sha256", "previous_reference_superseded", "research_only"))
    qual.require(p["scope"] == scope and p["previous_reference_superseded"] is False
                 and p["research_only"] is True, "detached attachment scope or authority differs")
    native = {"separation_receipt": bundle.separation.REPORT} if scope == "protected" else {}
    roles = {"evidence", *native}
    if scope == "protected":
        roles.update((*bundle.AUDIT_ARRAYS, "as_of"))
        qual.digest(p["separation_receipt_sha256"])
    else:
        qual.require(p["separation_receipt_sha256"] is None, "matched attachment contains separation pin")
    seen = set()
    total = 0
    for row in qual.array(p["entries"], len(roles), len(roles)):
        qual.fields(row, ("role", "native_schema", "native_sha256", "canonical_bytes", "role_bound_sha256"))
        role = row["role"]
        qual.require(isinstance(role, str) and role in roles and role not in seen,
                     "invalid detached reference attachment role")
        seen.add(role)
        qual.require(row["native_schema"] == native.get(role), "detached attachment native schema differs")
        if role in native:
            _same_pin(row["native_sha256"], p["separation_receipt_sha256"],
                      "detached separation report association differs from attachment entry")
        else:
            qual.require(row["native_sha256"] is None, "detached non-envelope reference input has native pin")
        qual.digest(row["role_bound_sha256"])
        total += qual.integer(row["canonical_bytes"], 1, qual.MAX_JSON)
    qual.require([row["role"] for row in p["entries"]] == sorted(roles),
                 "detached attachment role order differs")
    qual.require(total == qual.integer(p["aggregate_canonical_input_bytes"], 1, bundle.MAX_INPUT_BYTES),
                 "detached attachment byte count differs")


def _counts(value, keys, message):
    qual.fields(value, tuple(keys), message)
    return {key: qual.integer(value[key], 0, 100000000) for key in keys}


def _cell_index(rows):
    result = {}
    for row in qual.array(rows, bundle.cohort.MAX_UNITS * bundle.cohort.MAX_ARMS):
        key = qual.token(row["unit_id"]), qual.token(row["arm_id"])
        qual.require(key not in result, "duplicate detached response cell")
        result[key] = row
    return result


def _reference_denominators(cells, summary):
    """Reconcile existing count fields, without reclassifying any reference."""
    domains = bundle.retained.ev.DOMAINS
    states = Counter()
    tasks = Counter()
    known = 0
    for row in cells:
        status = row["reference_status"]
        qual.require(isinstance(status, str) and status in bundle.retained.REFERENCE_STATES,
                     "unknown detached reference state")
        states[status] += 1
        counts = row["planned_task_counts"]
        is_known = row["response_plan_status"] == "response_plan_replayed"
        qual.require((counts is not None) == is_known and (status != "task_roster_unknown") == is_known,
                     "detached known task and reference roster differs")
        if is_known:
            known += 1
            tasks.update(_counts(counts, domains, "detached task counts"))
            for key in ("comparison_report_sha256", "paired_report_sha256", "policy_report_sha256"):
                qual.digest(row[key])
            if status == "reference_not_supplied":
                qual.require(row["reference_report_sha256"] is None, "absent detached reference has report pin")
            else:
                qual.digest(row["reference_report_sha256"])
        else:
            for key in ("reference_report_sha256", "comparison_report_sha256",
                        "paired_report_sha256", "policy_report_sha256"):
                qual.require(row[key] is None, "unknown detached task roster has report pin")
    qual.require(summary["planned_response_count"] == len(cells) and
                 summary["known_task_roster_response_count"] == known,
                 "detached response denominator differs")
    qual.require(_counts(summary["reference_status_counts"], bundle.retained.REFERENCE_STATES,
                         "detached reference counts") ==
                 {state: states[state] for state in bundle.retained.REFERENCE_STATES},
                 "detached reference denominator differs")
    qual.require(_counts(summary["planned_task_counts_on_known_rosters"], domains, "detached task counts") ==
                 {domain: tasks[domain] for domain in domains}, "detached task denominator differs")


def _lock_report_denominators(scope, lock, base):
    """Ensure every reported cell appears in the detached lock exactly once."""
    locked = _cell_index(lock["cells"])
    seen = set()
    if scope == "protected":
        parts = bundle.handoff._partitions(base)
        lock_parts = bundle.handoff._partitions(lock)
        qual.require(lock["protected_planned_cell_count"] == base["protected_planned_cell_count"] == len(locked),
                     "detached protected response denominator differs")
        views = [(part, parts[part], lock_parts[part]) for part in sorted(parts)]
    else:
        qual.require(lock["planned_cell_count"] == len(locked), "detached lock response denominator differs")
        views = [(None, base, lock)]
    for partition, view, lock_view in views:
        cells = _cell_index(view["children"])
        expected = {key for key, row in locked.items() if scope == "matched" or row["partition"] == partition}
        qual.require(set(cells) == expected and not (seen & set(cells)), "detached response cell roster differs")
        seen.update(cells)
        states = Counter()
        for key, row in cells.items():
            prior = locked[key]
            status = prior["status"] if scope == "matched" else prior["response_plan_status"]
            qual.require(isinstance(status, str) and status in bundle.retained.STATES,
                         "invalid detached locked response status")
            states[status] += 1
            qual.require(row["response_plan_status"] == status and
                         qual.canonical(row["planned_task_counts"]) == qual.canonical(prior["planned_task_counts"]),
                         "detached report task roster differs from lock")
            if scope == "matched":
                qual.require(row["group_id"] == prior["group_id"], "detached group association differs")
        qual.require(_counts(lock_view["response_plan_status_counts"], bundle.retained.STATES, "detached lock counts") ==
                     {state: states[state] for state in bundle.retained.STATES}, "detached lock status denominator differs")
        _reference_denominators(list(cells.values()), view["overall"])
        arms = bundle.handoff._named(view["by_arm"], "arm_id")
        qual.require({key[1] for key in cells} <= set(arms), "detached target arm roster differs")
        for arm, summary in arms.items():
            _reference_denominators([row for key, row in cells.items() if key[1] == arm], summary)
        if scope == "matched":
            qual.require(qual.canonical(lock["planned_task_counts_on_retained_plans"]) ==
                         qual.canonical(view["overall"]["planned_task_counts_on_known_rosters"]),
                         "detached lock aggregate task denominator differs")
    qual.require(seen == set(locked), "detached locked cell not represented in report")


def _handoff_projection(files, scope):
    """Reuse the original handoff's metadata reconciliation on detached receipts.

    This does not independently replay the underlying plans, raw attempts,
    reviewer submissions, or scientific metrics. It checks the projection
    of already supplied native counts and receipts only.
    """
    base = files["original_report"]
    design = files["handoff_design"]
    summary = files["handoff"]
    records = summary["payload"]["components"]
    components = {name: files[name]["payload"] if name in files else None for name in bundle.COMPONENTS}
    expected = bundle.handoff._assemble(scope, design["payload"]["spec"], design["sha256"],
                                        base, records, components)
    qual.require(qual.canonical(expected) == qual.canonical(summary),
                 "detached handoff metadata projection differs")


MEMBER_ORDER = ("input_manifest", "pre_reference_lock", "handoff_design", "source_lineage",
                "reference_attachment", "original_report", "group_integrity", "group_routing", "handoff")


def _supplement_links(scope, role, data, pins, lock, base=None):
    """Check all disclosed supplement design and snapshot dependencies."""
    _same_pin(data["cohort_design_sha256"], pins["cohort_design"], "detached component cohort pin differs")
    _same_pin(data["cohort_inventory_sha256"], pins["inventory"], "detached component inventory pin differs")
    _same_pin(data["pre_reference_artifact_lock_sha256"], lock["sha256"],
              "detached component lock pin differs")
    if scope == "matched":
        _same_pin(data["retained_design_sha256"], pins["design"], "detached component retained design pin differs")
    else:
        _same_pin(data["split_design_sha256"], pins["split"], "detached component split design pin differs")
        _same_pin(data["protected_retained_design_sha256"], pins["design"],
                  "detached component protected design pin differs")
        qual.require(qual.canonical(data["nonprotected_cells_excluded"]) ==
                     qual.canonical(lock["payload"]["nonprotected_cells_excluded"]),
                     "detached component excluded roster differs")
    if role == "source_lineage":
        qual.require(data["reference_labels_consumed"] is False, "detached lineage claims reference access")
        if scope == "protected":
            qual.require(qual.integer(data["protected_planned_response_count"], 0, bundle.retained.MAX_CELLS) ==
                         lock["payload"]["protected_planned_cell_count"],
                         "detached lineage protected response denominator differs")
        return
    qual.require(base is not None, "detached reference-dependent component lacks base report")
    field = "retained_report_sha256" if scope == "matched" else "protected_report_sha256"
    _same_pin(data[field], base["sha256"], "detached component base report pin differs")
    if scope == "protected":
        _same_pin(data["separation_report_sha256"], base["payload"]["separation_report_sha256"],
                  "detached component separation report association differs")
        for key in ("declared_split_metadata_checks_clear", "diagnostic_only_due_to_detected_or_unknown_split_metadata"):
            qual.require(data[key] is base["payload"][key], "detached component separation diagnostic differs")
    elif role == "group_routing":
        expected = len({row["group_id"] for row in lock["payload"]["cells"]})
        qual.require(qual.integer(data["declared_group_count"], 0, bundle.cohort.MAX_UNITS) == expected,
                     "detached routing declared group denominator differs")


def _member_associations(index, role, value, seen):
    """Check links whose complete dependencies have already been loaded.

    Called only after checking the member against the authenticated
    index entry. This is an early-rejection path, not a verification
    cache; full transport inspection still checks all native projections.
    """
    header = index["payload"]
    scope = header["scope"]
    p = value["payload"]
    schema.check(scope, role, value)
    if role == "input_manifest":
        _manifest_pins(value, scope)
        selected = set(p["spec"]["selected_components"])
        qual.require({row["role"] for row in header["entries"]} - set(BASE_ROLES) == selected,
                     "detached selected component roster differs")
        return
    manifest = seen["input_manifest"]
    pins = _manifest_pins(manifest, scope)
    if role in ("pre_reference_lock", "original_report"):
        expected = {
            "cohort_design_sha256": pins["cohort_design"],
            "cohort_inventory_sha256": pins["inventory"],
            "evaluator_design_sha256": pins["evaluator_design"],
            "retained_design_sha256": pins["design"] if scope == "matched" else pins["retained_design"],
        }
        if scope == "protected":
            expected.update(split_design_sha256=pins["split"], policy_design_sha256=pins["policy_design"],
                            protected_retained_design_sha256=pins["design"])
        for field, pin in expected.items():
            _same_pin(p[field], pin, "detached native study pin differs")
        if role == "pre_reference_lock":
            lock_metadata.check_lock(scope, p)
            return
        _same_pin(p["pre_reference_artifact_lock_sha256"], seen["pre_reference_lock"]["sha256"],
                  "detached original report lock pin differs")
        if scope == "protected":
            _same_pin(p["separation_report_sha256"],
                      seen["reference_attachment"]["payload"]["separation_receipt_sha256"],
                      "detached separation report association differs")
        return
    if role == "handoff_design":
        qual.require(p["scope"] == scope, "detached handoff design scope differs")
        _same_pin(p["cohort_design_sha256"], pins["cohort_design"], "detached handoff design cohort pin differs")
        _same_pin(p["study_design_sha256"], pins["design"], "detached handoff study design pin differs")
        qual.require(qual.canonical(p["spec"]) == qual.canonical(manifest["payload"]["spec"]["handoff_spec"]),
                     "detached handoff specification differs")
        return
    if role == "reference_attachment":
        _attachment_metadata(p, scope)
        _same_pin(p["prepared_sha256"], header["prepared_sha256"], "detached attachment prepared pin differs")
        prepared = bundle._prepared_receipt(
            scope, manifest["sha256"], seen["pre_reference_lock"],
            seen["handoff_design"], seen.get("source_lineage"))
        _same_pin(prepared["sha256"], header["prepared_sha256"], "detached reconstructed prepared pin differs")
        return
    if role in SUPPLEMENT_ROLES:
        _supplement_links(scope, role, p, pins, seen["pre_reference_lock"], seen.get("original_report"))
        if role == "source_lineage":
            supplements.check_lineage_lock(scope, seen["pre_reference_lock"]["payload"], p)
        return
    qual.require(role == "handoff", "unknown detached member")
    qual.require(p["scope"] == scope, "detached handoff scope differs")
    for field, dependency in (("base_report_sha256", "original_report"),
                              ("handoff_design_sha256", "handoff_design"),
                              ("pre_reference_artifact_lock_sha256", "pre_reference_lock")):
        _same_pin(p[field], seen[dependency]["sha256"], "detached handoff native association differs")


def _associations(index, files):
    return _check_associations(index["payload"], files)


def _check_associations(p, files):
    """Check native cross-receipt links without claiming underlying study replay.

    Every association below is already present in an existing native
    receipt. This verifies consistency of the detached commitments only;
    it is not an alternate evidence graph or a scientific verifier.
    """
    scope = p["scope"]
    expected = {"input_manifest": bundle.MANIFEST, "handoff_design": bundle.handoff.DESIGN,
                "reference_attachment": bundle.ATTACHMENT, "handoff": bundle.handoff.REPORT,
                **_expected_schemas(scope)}
    qual.require(set(BASE_ROLES) <= set(files) <= set(expected), "detached receipt roster differs")
    for role, value in files.items():
        qual.require(value["schema"] == expected[role], "detached native role schema differs")
    manifest = files["input_manifest"]
    pins = _manifest_pins(manifest, scope)
    attachment = files["reference_attachment"]["payload"]
    _attachment_metadata(attachment, scope)
    lock = files["pre_reference_lock"]["payload"]
    design = files["handoff_design"]["payload"]
    base = files["original_report"]["payload"]
    summary = files["handoff"]["payload"]
    qual.require(attachment["scope"] == scope and design["scope"] == scope and summary["scope"] == scope,
                 "detached study scope differs")
    _same_pin(attachment["prepared_sha256"], p["prepared_sha256"], "detached attachment prepared pin differs")
    _same_pin(design["cohort_design_sha256"], pins["cohort_design"], "detached handoff design cohort pin differs")
    _same_pin(design["study_design_sha256"], pins["design"], "detached handoff study design pin differs")
    qual.require(qual.canonical(design["spec"]) == qual.canonical(manifest["payload"]["spec"]["handoff_spec"]),
                 "detached handoff specification differs")
    associations = {
        "cohort_design_sha256": pins["cohort_design"],
        "cohort_inventory_sha256": pins["inventory"],
        "evaluator_design_sha256": pins["evaluator_design"],
        "retained_design_sha256": pins["design"] if scope == "matched" else pins["retained_design"],
    }
    if scope == "protected":
        associations.update(split_design_sha256=pins["split"], policy_design_sha256=pins["policy_design"],
                            protected_retained_design_sha256=pins["design"])
        _same_pin(attachment["separation_receipt_sha256"], base["separation_report_sha256"],
                  "detached separation report association differs")
        _same_pin(summary["separation_report_sha256"], base["separation_report_sha256"],
                  "detached handoff separation report differs")
        qual.require(summary["nonprotected_cells_excluded"] == base["nonprotected_cells_excluded"] ==
                     lock["nonprotected_cells_excluded"], "detached protected excluded roster differs")
        qual.require(summary["declared_split_metadata_checks_clear"] == base["declared_split_metadata_checks_clear"],
                     "detached separation diagnostic differs")
    else:
        qual.require(attachment["separation_receipt_sha256"] is None and summary["separation_report_sha256"] is None,
                     "matched detached study has separation association")
    for field, pin in associations.items():
        _same_pin(lock[field], pin, "detached lock input pin differs")
        _same_pin(base[field], pin, "detached original report input pin differs")
    _same_pin(base["pre_reference_artifact_lock_sha256"], files["pre_reference_lock"]["sha256"],
              "detached original report lock pin differs")
    _same_pin(summary["cohort_design_sha256"], pins["cohort_design"], "detached handoff cohort pin differs")
    _same_pin(summary["cohort_inventory_sha256"], pins["inventory"], "detached handoff inventory pin differs")
    selected = set(manifest["payload"]["spec"]["selected_components"])
    qual.require(set(files) - set(BASE_ROLES) == selected, "detached selected component roster differs")
    required = set(design["spec"]["required_components"])
    seen = set()
    for row in qual.array(summary["components"], len(SUPPLEMENT_ROLES), len(SUPPLEMENT_ROLES)):
        name = row["component"]
        qual.require(isinstance(name, str) and name in SUPPLEMENT_ROLES and name not in seen,
                     "invalid detached handoff component roster")
        seen.add(name)
        qual.require(row["required"] is (name in required), "detached component requirement differs")
        if name in selected:
            qual.require(row["status"] == "replayed", "detached supplied component status differs")
            _same_pin(row["receipt_sha256"], files[name]["sha256"], "detached component pin differs")
            _supplement_links(scope, name, files[name]["payload"], pins,
                              files["pre_reference_lock"], files["original_report"])
        else:
            qual.require(row["status"] == "not_supplied" and row["receipt_sha256"] is None,
                         "detached omitted component status differs")
    missing = sorted(required - selected)
    qual.require(summary["missing_required_components"] == missing and
                 summary["all_required_components_replayed"] is (not missing) and
                 summary["all_supported_components_replayed"] is (selected == set(SUPPLEMENT_ROLES)),
                 "detached handoff completeness differs")
    _lock_report_denominators(scope, lock, base)
    lock_metadata.check_report(scope, lock, base)
    aggregates.check(scope, lock, base)
    reference_bounds.check(scope, lock, base)
    supplements.check(scope, lock, base, files)
    _handoff_projection(files, scope)
    for role, value in files.items():
        schema.check(scope, role, value)
    return True


def _reconstruct_wrappers(index, files):
    return _wrapper_commitments(index["payload"], files)


def _wrapper_commitments(p, files):
    """Reconstruct exactly the deterministic original wrapper commitments.

    These wrappers contain no additional private inputs beyond the
    native receipt projections and fixed research-only flags. Matching
    the wrapper pins proves internal consistency, not independent
    scientific replay or independent retention of an original pin.
    """
    prepared = bundle._prepared_receipt(
        p["scope"], files["input_manifest"]["sha256"], files["pre_reference_lock"],
        files["handoff_design"], files.get("source_lineage"))
    _same_pin(prepared["sha256"], p["prepared_sha256"],
              "detached reconstructed prepared pin differs")
    receipts = {name: {"receipt": files[name], "receipt_sha256": files[name]["sha256"]}
                for name in bundle.COMPONENTS if name in files}
    result = bundle._result_receipt(
        p["scope"], files["input_manifest"]["sha256"], prepared["sha256"],
        files["reference_attachment"]["sha256"], files["original_report"],
        receipts, files["handoff"])
    _same_pin(result["sha256"], p["study_result_sha256"],
              "detached reconstructed study result pin differs")
    return prepared, result


def check_wrapped_projection(manifest, manifest_pin, prepared, prepared_pin,
                             attachment, attachment_pin, result, result_pin):
    """Check existing wrapped metadata without claiming scientific replay.

    Unlike export(), this does not accept or access original study inputs
    and does not create an index claiming that replay occurred. Reuse
    the exact native projection and its detached consistency checks.
    Independently supplied pins are still required for all four wrappers.
    This is suitable as a refusal gate before loading restricted inputs;
    success is not a trusted replay cache, a validation receipt, or an
    authorization to use clinical AI.
    """
    mp = qual.open_envelope(manifest, bundle.MANIFEST, manifest_pin)
    pp = qual.open_envelope(prepared, bundle.PREPARED, prepared_pin)
    ap = qual.open_envelope(attachment, bundle.ATTACHMENT, attachment_pin)
    rp = qual.open_envelope(result, bundle.RESULT, result_pin)
    scope = mp["scope"]
    bundle._schemas(scope)
    for payload in (mp, pp, ap, rp):
        _authority_payload(payload)
        qual.require(payload["scope"] == scope, "wrapped study scope differs")
    for payload, links in (
        (pp, {"input_manifest_sha256": manifest_pin}),
        (ap, {"prepared_sha256": prepared_pin}),
        (rp, {"input_manifest_sha256": manifest_pin, "prepared_sha256": prepared_pin,
              "reference_attachment_sha256": attachment_pin}),
    ):
        for field, pin in links.items():
            _same_pin(payload[field], pin, "wrapped study association differs")
    files = _project(manifest, prepared, attachment, result)
    # Check every native envelope even if its association is not required
    # until later in the projection. No role-bound transport hashes or
    # artificial aggregate receipt are needed for this metadata-only gate.
    expected = {"input_manifest": bundle.MANIFEST, "handoff_design": bundle.handoff.DESIGN,
                "reference_attachment": bundle.ATTACHMENT, "handoff": bundle.handoff.REPORT,
                **_expected_schemas(scope)}
    for role, value in files.items():
        qual.require(role in expected, "unknown wrapped native role")
        qual.open_envelope(value, expected[role], value["sha256"])
        _authority(value)
    header = {"scope": scope, "prepared_sha256": prepared_pin, "study_result_sha256": result_pin}
    # Exact canonical wrappers enforce the fixed flags, role roster and
    # all immutable native receipt links. No invented index is created.
    _wrapper_commitments(header, files)
    _check_associations(header, files)
    return None


def _index_header(index, index_pin):
    """Validate metadata-only index structure before accessing members.

    Role names are a fixed roster, not arbitrary paths. Native schema,
    digest, byte commitments, status and authority are all decidable
    from this independently pinned header. Native receipt content and
    scientific evidence still require their separate checks.
    """
    p = qual.open_envelope(index, INDEX, index_pin)
    qual.fields(p, ("scope", "input_manifest_sha256", "prepared_sha256",
                    "reference_attachment_sha256", "study_result_sha256", "handoff_sha256",
                    "entries", "aggregate_canonical_receipt_bytes", "missing_required_components",
                    "all_required_components_replayed", "original_bundle_replayed_at_export",
                    "raw_inputs_included", "anonymization_established", "author_identity_authenticated",
                    "actual_provider_execution_verified", "clinical_validation", "decision_grade",
                    "deployment_authorized", "classification", "limitations"))
    bundle._schemas(p["scope"])
    _authority(index)
    for field in ("raw_inputs_included", "anonymization_established",
                  "author_identity_authenticated", "actual_provider_execution_verified"):
        qual.require(p[field] is False, "invalid detached evidence authority or classification")
    qual.require(p["classification"] == "restricted_research_metadata", "invalid detached classification")
    qual.require(p["original_bundle_replayed_at_export"] is True,
                 "detached index does not declare original export replay")
    for field in ("input_manifest_sha256", "prepared_sha256", "reference_attachment_sha256",
                  "study_result_sha256", "handoff_sha256"):
        qual.digest(p[field])
    allowed = set(BASE_ROLES) | set(SUPPLEMENT_ROLES.values())
    entries = {}
    total = 0
    rows = qual.array(p["entries"], len(allowed), len(BASE_ROLES))
    # Check the whole role roster before inspecting role-specific schemas.
    for row in rows:
        qual.fields(row, ("role", "schema", "native_sha256", "canonical_bytes", "role_bound_sha256"))
        role = row["role"]
        qual.require(isinstance(role, str) and role in allowed and role not in entries,
                     "unknown or duplicate detached role")
        entries[role] = row
    qual.require(set(BASE_ROLES) <= set(entries), "detached receipt roster incomplete")
    qual.require(list(entries) == sorted(entries), "detached index role order differs")
    expected = {"input_manifest": bundle.MANIFEST, "handoff_design": bundle.handoff.DESIGN,
                "reference_attachment": bundle.ATTACHMENT, "handoff": bundle.handoff.REPORT,
                **_expected_schemas(p["scope"])}
    for role, row in entries.items():
        qual.require(row["schema"] == expected[role], "detached native role schema differs")
        qual.digest(row["native_sha256"])
        qual.digest(row["role_bound_sha256"])
        total += qual.integer(row["canonical_bytes"], 1, qual.MAX_JSON)
        qual.require(total <= MAX_EXPORT_BYTES, "aggregate detached evidence budget exceeded")
    qual.require(qual.integer(p["aggregate_canonical_receipt_bytes"], 1, MAX_EXPORT_BYTES) == total,
                 "detached aggregate byte count differs")
    for field, role in (("input_manifest_sha256", "input_manifest"),
                        ("reference_attachment_sha256", "reference_attachment"),
                        ("handoff_sha256", "handoff")):
        qual.require(p[field] == entries[role]["native_sha256"], "detached index native association differs")
    missing = qual.array(p["missing_required_components"], len(SUPPLEMENT_ROLES))
    qual.require(all(isinstance(name, str) and name in SUPPLEMENT_ROLES for name in missing),
                 "unknown detached required component")
    qual.require(missing == sorted(set(missing)), "detached missing required component roster differs")
    qual.require(not (set(missing) & set(entries)), "detached supplied component declared missing")
    qual.require(p["all_required_components_replayed"] is (not missing),
                 "detached handoff status differs")
    for line in qual.array(p["limitations"], 32, 1):
        qual.string(line, 2000)
    return p, entries


def inspect(index, index_pin, files):
    """Check exact detached file inventory against independently retained index.

    This is transport integrity only. It cannot confirm original study
    semantics without the original locked inputs. It does not trust
    the index's claimed prior replay as a fresh replay result.
    """
    p, entries = _index_header(index, index_pin)
    qual.require(isinstance(files, dict), "detached files must be indexed by role")
    qual.require(set(files) == set(entries), "detached receipt roster differs")
    total = 0
    for role, value in sorted(files.items()):
        actual = _native(role, value)
        qual.require(qual.canonical(actual) == qual.canonical(entries[role]), "detached receipt differs from index")
        total += actual["canonical_bytes"]
        qual.require(total <= MAX_EXPORT_BYTES, "aggregate detached evidence budget exceeded")
    qual.require(total == p["aggregate_canonical_receipt_bytes"], "detached aggregate byte count differs")
    for key, role in (("input_manifest_sha256", "input_manifest"),
                      ("reference_attachment_sha256", "reference_attachment"),
                      ("handoff_sha256", "handoff")):
        qual.require(qual.digest(p[key]) == files[role]["sha256"], "detached index native association differs")
    qual.digest(p["prepared_sha256"])
    qual.digest(p["study_result_sha256"])
    summary = files["handoff"]["payload"]
    qual.require(summary["scope"] == p["scope"] and
                 summary["base_report_sha256"] == files["original_report"]["sha256"] and
                 summary["handoff_design_sha256"] == files["handoff_design"]["sha256"] and
                 summary["pre_reference_artifact_lock_sha256"] == files["pre_reference_lock"]["sha256"],
                 "detached handoff native association differs")
    qual.require(summary["missing_required_components"] == p["missing_required_components"] and
                 summary["all_required_components_replayed"] == p["all_required_components_replayed"],
                 "detached handoff status differs")
    _associations(index, files)
    prepared, result = _reconstruct_wrappers(index, files)
    rebuilt_index = _assemble_index(files["input_manifest"], prepared, files["reference_attachment"],
                                    result, files, list(entries.values()), total)
    qual.require(qual.canonical(rebuilt_index) == qual.canonical(index),
                 "detached index does not match canonical native projection")
    return {
        "index_sha256": index_pin, "exact_detached_receipt_count": len(files),
        "native_cross_receipt_associations_checked": True,
        "aggregate_canonical_receipt_bytes": total,
        "detached_integrity_verified": True,
        "original_bundle_independently_replayed": False,
        "author_identity_authenticated": False, "clinical_validation": False,
        "decision_grade": False, "deployment_authorized": False,
    }


def verify(inputs, manifest, manifest_pin, prepared, prepared_pin, reference_inputs,
           attachment, attachment_pin, result, result_pin, index, index_pin, files):
    """Full detached verification: replay original bundle, then compare files."""
    inspect(index, index_pin, files)
    expected = export(inputs, manifest, manifest_pin, prepared, prepared_pin, reference_inputs,
                      attachment, attachment_pin, result, result_pin)
    qual.require(qual.canonical(expected["index"]) == qual.canonical(index),
                 "detached index does not replay")
    qual.require(set(expected["files"]) == set(files), "detached replay roster differs")
    for role, value in expected["files"].items():
        qual.require(qual.canonical(value) == qual.canonical(files[role]),
                     "detached receipt does not replay")
    return expected["index"]
