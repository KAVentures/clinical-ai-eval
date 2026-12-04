"""Independent construct review of a frozen adversarial challenge roster.

No target responses, model verdicts, authors' private notes or performance
metrics are accepted in the construct review. A source-bound opinion is an
attestation, not proof of clinical correctness. A negative construct finding
is never silently removed; all planned probes remain in the report.
"""
from collections import Counter

from . import oversight_audit as audit
from . import oversight_challenge_protocol as protocol

SCHEMA = "protected-challenge-construct-review/1"
AXES = ("source_fidelity", "clinical_plausibility", "transformation_validity",
        "expected_behavior_validity", "endpoint_applicability")
LABELS = frozenset(("valid", "invalid", "indeterminate"))


def _label(value):
    audit._require(isinstance(value, str) and value in LABELS, "invalid construct axis label")
    return value


def _row(raw, p, probes, cases, expected_plan):
    fields = ("probe_id", "reviewer_id", "plan_sha256", "base_source_sha256",
              "variant_source_sha256", "native_manifest_row_sha256",
              "axes", "basis_sha256", "blinded_to_target_and_other_reviews_attested")
    audit._fields(raw, fields, "invalid construct review")
    probe_id = audit._token(raw["probe_id"])
    audit._require(probe_id in probes, "unknown construct probe")
    probe = probes[probe_id]
    case = cases[probe["case_id"]]
    actor = audit._token(raw["reviewer_id"])
    audit._require(actor in set(p["roles"]["construct_primaries"]) |
                   {p["roles"]["construct_adjudicator"]}, "unknown construct reviewer")
    audit._require(audit._digest(raw["plan_sha256"]) == expected_plan and
                   audit._digest(raw["base_source_sha256"]) == case["source_sha256"] and
                   audit._digest(raw["variant_source_sha256"]) == probe["variant_source_sha256"] and
                   audit._digest(raw["native_manifest_row_sha256"]) == probe["native_manifest_row_sha256"],
                   "construct review source or plan mismatch")
    axes = audit._fields(raw["axes"], AXES, "all construct axes must be explicit")
    return {
        "probe_id": probe_id, "reviewer_id": actor, "plan_sha256": expected_plan,
        "base_source_sha256": case["source_sha256"],
        "variant_source_sha256": probe["variant_source_sha256"],
        "native_manifest_row_sha256": probe["native_manifest_row_sha256"],
        "axes": {axis: _label(axes[axis]) for axis in AXES},
        "basis_sha256": audit._digest(raw["basis_sha256"]),
        "blinded_to_target_and_other_reviews_attested": protocol._boolean(
            raw["blinded_to_target_and_other_reviews_attested"]),
    }


def _resolve(p, index, probe):
    primaries = [index.get((probe, key)) for key in p["roles"]["construct_primaries"]]
    third = index.get((probe, p["roles"]["construct_adjudicator"]))
    disagreements = [] if any(r is None for r in primaries) else [
        axis for axis in AXES if primaries[0]["axes"][axis] != primaries[1]["axes"][axis] or
        primaries[0]["axes"][axis] == "indeterminate"]
    if third is not None:
        audit._require(all(r is not None for r in primaries) and disagreements,
                       "construct adjudication requires two primaries with unresolved axes")
        # A third reader must not overturn an axis already independently
        # agreed; a different judgment is explicit conflicting evidence
        # that requires a separately governed correction.
        for axis in AXES:
            if axis not in disagreements:
                audit._require(third["axes"][axis] == primaries[0]["axes"][axis],
                               "third reviewer contradicts concordant construct axis")
    if any(r is None for r in primaries):
        return "indeterminate", "missing_primary", {a: "indeterminate" for a in AXES}
    if not all(r["blinded_to_target_and_other_reviews_attested"]
               for r in primaries + ([third] if third else [])):
        return "indeterminate", "blinding_not_attested", {a: "indeterminate" for a in AXES}
    values = {}
    for axis in AXES:
        if axis not in disagreements:
            values[axis] = primaries[0]["axes"][axis]
        else:
            values[axis] = third["axes"][axis] if third else "indeterminate"
    state = ("invalid" if "invalid" in values.values() else "indeterminate"
             if "indeterminate" in values.values() else "valid")
    resolution = "third_review" if third else "unresolved_axis" if disagreements else "primary_agreement"
    return state, resolution, values


def freeze(plan, expected_plan, reviews):
    """Commit a complete construct-resolution snapshot before response review."""
    p = protocol.verify(plan, expected_plan)
    probes = {r["probe_id"]: r for r in p["probes"]}
    cases = {r["case_id"]: r for r in p["cases"]}
    rows = [_row(r, p, probes, cases, expected_plan) for r in audit._array(
        reviews, 3 * len(probes))]
    rows.sort(key=lambda r: (r["probe_id"], r["reviewer_id"]))
    index = {(r["probe_id"], r["reviewer_id"]): r for r in rows}
    audit._require(len(index) == len(rows), "duplicate construct reviewer submission")
    resolved = []
    for key in sorted(probes):
        state, reason, axes = _resolve(p, index, key)
        resolved.append({"probe_id": key, "construct_label": state,
                         "resolution": reason, "axis_labels": axes,
                         "independent_clinical_validity_verified": False})
    return audit._seal(SCHEMA, {
        "challenge_plan_sha256": expected_plan, "construct_rubric_sha256": p["construct_rubric_sha256"],
        "reviews": rows, "resolutions": resolved,
        "construct_label_counts": dict(sorted(Counter(r["construct_label"] for r in resolved).items())),
        "planned_probe_count": len(probes), "target_output_exposed": False,
        "external_review_chronology_verified": False,
        "reviewer_authentication_established": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def verify(plan, expected_plan, construct, expected_construct):
    p = audit._open(construct, SCHEMA, expected_construct)
    audit._require(isinstance(p, dict) and "reviews" in p, "invalid construct review envelope")
    rebuilt = freeze(plan, expected_plan, p["reviews"])
    audit._require(audit._canonical(rebuilt) == audit._canonical(construct),
                   "construct review does not replay")
    return p
