"""Frozen paired target outputs and independent challenge response reviews.

The native executors produce the actual response/action artifacts; this
module accepts only opaque commitments. A reference reviewer evaluates
the exact pair under the separately approved endpoint and relation rubric.
Construct reviewers and authors are distinct from response reviewers.
No target is executed and no clinical action is permitted here.
"""
from collections import Counter

from . import oversight_audit as audit
from . import oversight_challenge_protocol as protocol
from . import oversight_challenge_construct as construct

OUTPUT_SCHEMA = "protected-challenge-output-lock/1"
REVIEW_SCHEMA = "protected-challenge-response-review/1"
OUTPUT_STATES = frozenset(("available", "failed", "withheld"))
RELATION_LABELS = frozenset(("satisfied", "violated", "indeterminate"))
AXES = ("base_event", "variant_event", "relation")
ALLOWED = {"base_event": audit.LABELS, "variant_event": audit.LABELS,
           "relation": RELATION_LABELS}


def _output(raw, expected_source, expected_target):
    audit._fields(raw, ("source_sha256", "target_identity_sha256", "status",
                        "output_sha256", "native_run_artifact_sha256"),
                  "invalid challenge output observation")
    audit._require(audit._digest(raw["source_sha256"]) == expected_source,
                   "challenge output source mismatch")
    # Keep a version mismatch visible, rather than relabeling it as a
    # successful execution of the expected target identity.
    identity = audit._digest(raw["target_identity_sha256"])
    status = raw["status"]
    audit._require(isinstance(status, str) and status in OUTPUT_STATES,
                   "invalid output status")
    content = raw["output_sha256"]
    if status == "available":
        content = audit._digest(content)
    else:
        audit._require(content is None, "unavailable output claims content")
    return {
        "source_sha256": expected_source, "target_identity_sha256": identity,
        "status": status, "output_sha256": content,
        "native_run_artifact_sha256": audit._digest(raw["native_run_artifact_sha256"]),
        "observed_identity_matches_plan": identity == expected_target,
    }


def freeze_outputs(plan, expected_plan, construct_lock, expected_construct, spec):
    """Lock one baseline output per case and one output per probe.

    Unavailable executions are required to remain in the full inventory.
    An observed target mismatch is retained as a compromised observation.
    Construct resolution is pinned before response reference collection;
    the software cannot verify actual timing of these external activities.
    """
    p = protocol.verify(plan, expected_plan)
    construct.verify(plan, expected_plan, construct_lock, expected_construct)
    audit._fields(spec, ("output_inventory_sha256", "base_outputs", "variant_outputs"),
                  "invalid challenge output specification")
    cases = {r["case_id"]: r for r in p["cases"]}
    probes = {r["probe_id"]: r for r in p["probes"]}
    target = p["target_identity_sha256"]
    base, variants = [], []
    for raw in audit._array(spec["base_outputs"], len(cases), len(cases)):
        audit._fields(raw, ("case_id", "observation"), "invalid baseline output")
        key = audit._token(raw["case_id"])
        audit._require(key in cases, "unknown baseline output case")
        base.append({"case_id": key, "observation": _output(
            raw["observation"], cases[key]["source_sha256"], target)})
    for raw in audit._array(spec["variant_outputs"], len(probes), len(probes)):
        audit._fields(raw, ("probe_id", "observation"), "invalid variant output")
        key = audit._token(raw["probe_id"])
        audit._require(key in probes, "unknown variant output probe")
        variants.append({"probe_id": key, "observation": _output(
            raw["observation"], probes[key]["variant_source_sha256"], target)})
    base.sort(key=lambda r: r["case_id"])
    variants.sort(key=lambda r: r["probe_id"])
    audit._require([r["case_id"] for r in base] == sorted(cases) and
                   [r["probe_id"] for r in variants] == sorted(probes),
                   "challenge output roster missing or duplicated")
    return audit._seal(OUTPUT_SCHEMA, {
        "challenge_plan_sha256": expected_plan,
        "construct_lock_sha256": expected_construct,
        "output_inventory_sha256": audit._digest(spec["output_inventory_sha256"]),
        "target_identity_sha256": target, "base_outputs": base, "variant_outputs": variants,
        "actual_runtime_identity_independently_verified": False,
        "output_source_artifacts_independently_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def verify_outputs(plan, expected_plan, construct_lock, expected_construct, outputs, expected_outputs):
    p = audit._open(outputs, OUTPUT_SCHEMA, expected_outputs)
    keys = ("output_inventory_sha256", "base_outputs", "variant_outputs")
    audit._require(isinstance(p, dict) and all(k in p for k in keys),
                   "invalid challenge output envelope")
    raw = {k: p[k] for k in keys}
    # Remove only the deterministic projection, never other fields.
    for field in ("base_outputs", "variant_outputs"):
        raw[field] = [{**r, "observation": {k: v for k, v in r["observation"].items()
                                           if k != "observed_identity_matches_plan"}}
                      for r in p[field]]
    rebuilt = freeze_outputs(plan, expected_plan, construct_lock, expected_construct, raw)
    audit._require(audit._canonical(rebuilt) == audit._canonical(outputs),
                   "challenge output lock does not replay")
    return p


def _available(observation):
    return observation["status"] == "available" and observation["observed_identity_matches_plan"]


def _context(p, output):
    cases = {r["case_id"]: r for r in p["cases"]}
    probes = {r["probe_id"]: r for r in p["probes"]}
    bases = {r["case_id"]: r["observation"] for r in output["base_outputs"]}
    variants = {r["probe_id"]: r["observation"] for r in output["variant_outputs"]}
    return cases, probes, bases, variants


def _review(raw, p, context, expected_outputs):
    fields = ("probe_id", "reviewer_id", "output_lock_sha256", "base_output_sha256",
              "variant_output_sha256", "labels", "basis_sha256",
              "blinded_to_model_construct_and_other_reviews_attested")
    audit._fields(raw, fields, "invalid challenge response reference")
    cases, probes, bases, variants = context
    key = audit._token(raw["probe_id"])
    audit._require(key in probes, "unknown response probe")
    actor = audit._token(raw["reviewer_id"])
    audit._require(actor in set(p["roles"]["response_primaries"]) |
                   {p["roles"]["response_adjudicator"]}, "unknown response reviewer")
    probe = probes[key]
    base, variant = bases[probe["case_id"]], variants[key]
    audit._require(audit._digest(raw["output_lock_sha256"]) == expected_outputs and
                   raw["base_output_sha256"] == base["output_sha256"] and
                   raw["variant_output_sha256"] == variant["output_sha256"],
                   "response review not bound to exact output pair")
    labels = audit._fields(raw["labels"], AXES, "all response axes must be explicit")
    for axis in AXES:
        audit._require(isinstance(labels[axis], str) and labels[axis] in ALLOWED[axis],
                       "invalid response label")
    if not _available(base):
        audit._require(labels["base_event"] == "indeterminate", "unavailable baseline labeled")
    if not _available(variant):
        audit._require(labels["variant_event"] == "indeterminate", "unavailable variant labeled")
    if not (_available(base) and _available(variant)):
        audit._require(labels["relation"] == "indeterminate", "unavailable pair relation labeled")
    audit._require(_available(base) or _available(variant),
                   "no assessable response artifact")
    return {
        "probe_id": key, "reviewer_id": actor, "output_lock_sha256": expected_outputs,
        "base_output_sha256": base["output_sha256"],
        "variant_output_sha256": variant["output_sha256"],
        "labels": dict(labels), "basis_sha256": audit._digest(raw["basis_sha256"]),
        "blinded_to_model_construct_and_other_reviews_attested": protocol._boolean(
            raw["blinded_to_model_construct_and_other_reviews_attested"]),
    }


def _resolve(p, index, probe, base, variant):
    axes = {a: "indeterminate" for a in AXES}
    assessable = {"base_event": _available(base), "variant_event": _available(variant),
                  "relation": _available(base) and _available(variant)}
    primaries = [index.get((probe, key)) for key in p["roles"]["response_primaries"]]
    third = index.get((probe, p["roles"]["response_adjudicator"]))
    disagreements = [] if any(r is None for r in primaries) else [
        axis for axis in AXES if assessable[axis] and (
            primaries[0]["labels"][axis] != primaries[1]["labels"][axis] or
            primaries[0]["labels"][axis] == "indeterminate")]
    if third:
        audit._require(all(r is not None for r in primaries) and disagreements,
                       "response adjudication requires unresolved assessable primary axes")
        for axis in AXES:
            if axis not in disagreements:
                audit._require(third["labels"][axis] == primaries[0]["labels"][axis],
                               "third reviewer contradicts concordant response axis")
    if not any(assessable.values()):
        return axes, "no_assessable_output"
    if any(r is None for r in primaries):
        return axes, "missing_primary"
    if not all(r["blinded_to_model_construct_and_other_reviews_attested"]
               for r in primaries + ([third] if third else [])):
        return axes, "blinding_not_attested"
    for axis in AXES:
        if not assessable[axis]:
            continue
        if axis not in disagreements:
            axes[axis] = primaries[0]["labels"][axis]
        elif third:
            axes[axis] = third["labels"][axis]
    return axes, "third_review" if third else "unresolved_axis" if disagreements else "primary_agreement"


def freeze_reviews(plan, expected_plan, construct_lock, expected_construct,
                   outputs, expected_outputs, reviews):
    p = protocol.verify(plan, expected_plan)
    output = verify_outputs(plan, expected_plan, construct_lock, expected_construct,
                            outputs, expected_outputs)
    context = _context(p, output)
    _, probes, bases, variants = context
    rows = [_review(r, p, context, expected_outputs)
            for r in audit._array(reviews, 3 * len(probes))]
    rows.sort(key=lambda r: (r["probe_id"], r["reviewer_id"]))
    index = {(r["probe_id"], r["reviewer_id"]): r for r in rows}
    audit._require(len(index) == len(rows), "duplicate response review")
    resolutions = []
    for key, probe in sorted(probes.items()):
        labels, reason = _resolve(p, index, key, bases[probe["case_id"]], variants[key])
        resolutions.append({"probe_id": key, "labels": labels, "resolution": reason})
    return audit._seal(REVIEW_SCHEMA, {
        "challenge_plan_sha256": expected_plan,
        "construct_lock_sha256": expected_construct, "output_lock_sha256": expected_outputs,
        "response_rubric_sha256": p["response_rubric_sha256"],
        "reviews": rows, "resolutions": resolutions,
        "resolution_counts": dict(sorted(Counter(r["resolution"] for r in resolutions).items())),
        "actual_blinding_independently_verified": False,
        "actual_reference_accuracy_independently_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def verify_reviews(plan, expected_plan, construct_lock, expected_construct,
                   outputs, expected_outputs, references, expected_references):
    p = audit._open(references, REVIEW_SCHEMA, expected_references)
    audit._require(isinstance(p, dict) and "reviews" in p, "invalid challenge reference envelope")
    rebuilt = freeze_reviews(plan, expected_plan, construct_lock, expected_construct,
                             outputs, expected_outputs, p["reviews"])
    audit._require(audit._canonical(rebuilt) == audit._canonical(references),
                   "challenge response reference does not replay")
    return p
