"""Native controlled citation screening study, using the existing reference engines.

The study design binds the native plan and supplemental applicability design
before candidate collection. Evaluator tasks are derived from exact native
answers, not authored probe expectations. Only retained raw evaluator attempts
are admitted. Missing physician labels never become nonadverse references.

Controlled probes and repeated claims are not independent encounters. The
result is descriptive research evidence, not a screening qualification,
clinical risk estimate, or deployment decision.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_controlled_bridge as bridge
from . import citation_evaluator_comparison as ev
from . import citation_evaluator_artifacts as artifacts
from . import citation_evaluator_batches as batches
from . import citation_evaluator_cohort as pooled
from . import citation_evaluator_paired as paired
from . import citation_screening_policy as routing
from . import citation_protected_policy_cohort as policy_pool

DESIGN = "controlled-citation-screening-design/1"
REPORT = "controlled-citation-screening-report/1"
MAX_TOTAL_RAW_BYTES = 24 * 1024 * 1024
MAX_POOLED_TASKS = ev.MAX_TASKS
REFERENCE_STATES = ("response_unavailable", "reference_not_supplied", "reference_replayed")


PRESENTATION = "controlled-citation-evaluator-presentation/1"


def _presentation(rows, models):
    """Prespecify one exact presentation contract per declared evaluator.

    The presentation changes the evidence visible to the evaluator in a
    single call. A full-packet result and a batched result are not
    automatically interchangeable estimands. Legacy designs without this
    optional roster remain descriptive and explicitly unlocked.
    """
    out = bridge._index(rows, ("evaluator_id", "mode", "max_tasks", "max_bytes",
                               "presentation_basis_sha256"), "evaluator_id", ev.MAX_EVALUATORS)
    qual.require(set(out) == set(models), "presentation must cover exact evaluator roster")
    for row in out.values():
        qual.digest(row["presentation_basis_sha256"])
        qual.require(row["mode"] in ("full", "batched"), "unknown evaluator presentation")
        if row["mode"] == "full":
            qual.require(row["max_tasks"] is None and row["max_bytes"] is None,
                         "full presentation cannot specify batch limits")
        else:
            batches.limits._limits(row["max_tasks"], row["max_bytes"])
    return out


def _presentation_plan(plan, comparison, roster):
    """Derive exact expected packet or manifest pins, even for missing outputs."""
    entries = []
    for ident, row in sorted(roster.items()):
        entry = {"evaluator_id": ident, "mode": row["mode"],
                 "packet_sha256": None, "manifest_sha256": None,
                 "planned_batch_count": None}
        if row["mode"] == "full":
            packet = ev.evaluator_packet(plan, plan["sha256"], comparison,
                                         comparison["sha256"], ident)
            entry["packet_sha256"] = packet["sha256"]
        else:
            manifest = batches.freeze(plan, plan["sha256"], comparison, comparison["sha256"],
                                      ident, row["max_tasks"], row["max_bytes"])
            entry.update(manifest_sha256=manifest["sha256"],
                         packet_sha256=manifest["payload"]["canonical_packet_sha256"],
                         planned_batch_count=len(manifest["payload"]["batches"]))
        entries.append(entry)
    return qual.seal(PRESENTATION, {
        "plan_sha256": plan["sha256"], "comparison_sha256": comparison["sha256"],
        "expected_presentations": entries, "actual_dispatch_verified": False,
        "prospective_registration_independently_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def _check_presentation(inventory, presentation):
    if presentation is None:
        return
    expected = {r["evaluator_id"]: r for r in presentation["payload"]["expected_presentations"]}
    for ident, row in inventory.items():
        spec = expected[ident]
        if spec["mode"] == "full":
            qual.require("manifest" not in row, "evaluator presentation differs from locked full mode")
            qual.require(row["packet_sha256"] == spec["packet_sha256"],
                         "evaluator packet differs from locked presentation")
        else:
            qual.require("manifest" in row, "evaluator presentation differs from locked batch mode")
            qual.require(row["manifest_sha256"] == spec["manifest_sha256"],
                         "evaluator manifest differs from locked presentation")


def freeze(native_plan, native_pin, bridge_design, bridge_pin, evaluator_spec, policy_spec,
           presentation=None):
    """Lock a common evaluator roster and all candidate routing policies."""
    bridge._open(native_plan, native_pin, bridge_design, bridge_pin)
    models = ev._spec(evaluator_spec)
    routing._spec(policy_spec, models)
    payload = {
        "native_plan_hash": native_pin, "bridge_design_sha256": bridge_pin,
        "evaluator_spec": evaluator_spec, "policy_spec": policy_spec,
        "max_pooled_tasks_per_domain": MAX_POOLED_TASKS,
        "max_total_raw_bytes": MAX_TOTAL_RAW_BYTES, "research_only": True,
    }
    if presentation is not None:
        _presentation(presentation, models)
        payload["presentation"] = presentation
    return qual.seal(DESIGN, payload)


def _open(native_plan, native_pin, bridge_design, bridge_pin, design, design_pin):
    p = qual.open_envelope(design, DESIGN, design_pin)
    names = ("native_plan_hash", "bridge_design_sha256", "evaluator_spec",
             "policy_spec", "max_pooled_tasks_per_domain", "max_total_raw_bytes", "research_only")
    if "presentation" in p:
        names += ("presentation",)
        qual.require(p["presentation"] is not None, "null presentation is not a locked roster")
    qual.fields(p, names)
    rebuilt = freeze(native_plan, native_pin, bridge_design, bridge_pin,
                     p["evaluator_spec"], p["policy_spec"], p.get("presentation"))
    qual.require(qual.canonical(rebuilt) == qual.canonical(design),
                 "controlled screening design does not replay")
    return p


def _child(plan, spec):
    comparison = ev.freeze(plan, plan["sha256"], spec["evaluator_spec"])
    policy = routing.freeze(plan, plan["sha256"], comparison, comparison["sha256"],
                            spec["policy_spec"])
    return comparison, policy


def child_design(native_plan, native_pin, bridge_design, bridge_pin, design, design_pin,
                 tracepack, trace_pin, inventory, inventory_pin, query_id):
    """Regenerate the evaluator/policy designs for one completed native query."""
    spec = _open(native_plan, native_pin, bridge_design, bridge_pin, design, design_pin)
    plan = bridge.child_plan(native_plan, native_pin, bridge_design, bridge_pin,
                             tracepack, trace_pin, inventory, inventory_pin, query_id)
    comparison, policy = _child(plan, spec)
    result = {"plan": plan, "comparison": comparison, "policy": policy}
    if "presentation" in spec:
        models = ev._models(spec["evaluator_spec"]["evaluators"])
        result["presentation"] = _presentation_plan(plan, comparison, _presentation(spec["presentation"], models))
    return result


def _attempt_inventory(rows, models):
    out = {}
    for row in qual.array(rows, ev.MAX_EVALUATORS):
        qual.require(isinstance(row, dict), "invalid controlled evaluator inventory")
        if "manifest" in row:
            qual.fields(row, ("evaluator_id", "manifest", "manifest_sha256", "batch_attempts"))
        else:
            qual.fields(row, ("evaluator_id", "packet_sha256", "attempts"))
        ident = qual.token(row["evaluator_id"])
        qual.require(ident in models and ident not in out, "unknown or duplicate controlled evaluator")
        out[ident] = row
    return out


def _attempt_bytes(rows):
    total = 0
    for attempt in qual.array(rows, ev.MAX_TASKS):
        qual.require(isinstance(attempt, dict), "invalid retained attempt")
        if attempt.get("attempt_status") == "returned":
            total += len(artifacts._raw_text(attempt.get("raw_response")))
    return total


def _outputs(plan, comparison, rows, models, budget, presentation=None):
    """Decode exact retained attempts through the existing canonical decoder."""
    by_model = _attempt_inventory(rows, models)
    _check_presentation(by_model, presentation)
    outputs, receipts = [], []
    total_bytes = 0
    for ident, row in sorted(by_model.items()):
        if "manifest" in row:
            manifest = row["manifest"]
            m = qual.open_envelope(manifest, batches.MANIFEST, row["manifest_sha256"])
            qual.require(m.get("evaluator_id") == ident, "controlled batch evaluator differs")
            for item in qual.array(row["batch_attempts"], batches.limits.MAX_BATCHES):
                qual.fields(item, ("batch_index", "batch_packet_sha256", "attempts"))
                total_bytes += _attempt_bytes(item["attempts"])
                qual.require(total_bytes <= budget, "controlled screening raw artifact budget exceeded")
            result = batches.replay(plan, plan["sha256"], comparison, comparison["sha256"],
                                    manifest, row["manifest_sha256"], row["batch_attempts"])
        else:
            total_bytes += _attempt_bytes(row["attempts"])
            qual.require(total_bytes <= budget, "controlled screening raw artifact budget exceeded")
            result = artifacts.replay(plan, plan["sha256"], comparison, comparison["sha256"],
                                      ident, row["packet_sha256"], row["attempts"])
        output = result["output"]
        receipt = result["receipt"]
        outputs.append({"output": output, "output_sha256": output["sha256"]})
        record = {
            "evaluator_id": ident, "output_sha256": output["sha256"],
            "artifact_receipt_sha256": receipt["sha256"],
            "parse_state_counts": receipt["payload"]["parse_state_counts"],
        }
        if "manifest" in row:
            record.update(manifest_sha256=row["manifest_sha256"],
                          complete_batch_attempt_roster=receipt["payload"]["complete_batch_attempt_roster"],
                          missing_batch_indices=receipt["payload"]["missing_batch_indices"])
        receipts.append(record)
    return outputs, receipts, total_bytes


def _bucket(models, policies):
    return {"evaluators": pooled._accumulator(models),
            "policies": policy_pool._accumulator(policies),
            "parse": {ident: Counter() for ident in models},
            "supplied": Counter(), "missing": Counter(), "missing_tasks": Counter(),
            "batched": Counter(), "incomplete_batches": Counter(),
            "reference_states": Counter(), "task_counts": Counter(),
            "excluded_source_states": Counter()}


def _add(bucket, child, comparison, policy, models, policies):
    bucket["reference_states"][child["reference_status"]] += 1
    if comparison is None:
        return
    planned = comparison["payload"]["planned_task_counts"]
    for domain, count in planned.items():
        bucket["task_counts"][domain] += count
        qual.require(bucket["task_counts"][domain] <= MAX_POOLED_TASKS,
                     "controlled screening pooled task limit exceeded")
    pooled._add(bucket["evaluators"], comparison, models)
    policy_pool._add(bucket["policies"], policy, policies)
    bucket["excluded_source_states"].update(
        comparison["payload"]["deterministically_noncurrent_or_missing_source_counts"])
    seen = set()
    for receipt in child["artifact_receipts"]:
        ident = receipt["evaluator_id"]
        seen.add(ident)
        bucket["supplied"][ident] += 1
        parse = receipt["parse_state_counts"]
        bucket["parse"][ident].update({s: parse[s] for s in artifacts.PARSE_STATES})
        if "manifest_sha256" in receipt:
            bucket["batched"][ident] += 1
            if not receipt["complete_batch_attempt_roster"]:
                bucket["incomplete_batches"][ident] += 1
            bucket["missing_tasks"][ident] += parse["batch_not_supplied"]
    for ident in set(models) - seen:
        bucket["missing"][ident] += 1
        bucket["missing_tasks"][ident] += sum(planned.values())


def _summary(bucket, models, policies):
    states = bucket["reference_states"]
    known = states["reference_not_supplied"] + states["reference_replayed"]
    task_count = sum(bucket["task_counts"].values())
    artifacts_by_model = []
    for ident in sorted(models):
        parse = bucket["parse"][ident]
        supplied = bucket["supplied"][ident]
        missing = bucket["missing"][ident]
        missing_tasks = bucket["missing_tasks"][ident]
        qual.require(supplied + missing == known, "controlled evaluator response denominator differs")
        qual.require(sum(parse.values()) + missing_tasks == task_count,
                     "controlled evaluator task denominator differs")
        record = {
            "evaluator_id": ident, "completed_responses_with_attempt_inventory": supplied,
            "completed_responses_without_attempt_inventory": missing,
            "tasks_without_attempt_inventory": missing_tasks,
            "retained_attempt_parse_state_counts": {state: parse[state] for state in artifacts.PARSE_STATES},
        }
        if bucket["batched"][ident]:
            record.update(completed_responses_with_batched_attempt_inventory=bucket["batched"][ident],
                          completed_responses_with_incomplete_batched_inventory=bucket["incomplete_batches"][ident])
        artifacts_by_model.append(record)
    return {
        "planned_response_count": sum(states.values()),
        "response_reference_status_counts": {state: states[state] for state in REFERENCE_STATES},
        "completed_response_count": known,
        "responses_with_unknown_task_roster": states["response_unavailable"],
        "planned_task_counts_on_completed_responses": {d: bucket["task_counts"][d] for d in ev.DOMAINS},
        "deterministically_noncurrent_or_missing_source_counts":
            dict(sorted(bucket["excluded_source_states"].items())),
        "evaluator_results_on_completed_responses": pooled._aggregate(bucket["evaluators"], models),
        "policy_results_on_completed_responses": policy_pool._aggregate(bucket["policies"], policies),
        "retained_attempt_inventory_by_evaluator": artifacts_by_model,
    }


def report(native_plan, native_pin, bridge_design, bridge_pin, design, design_pin,
           tracepack, trace_pin, inventory, inventory_pin, evidence, attempt_sets):
    """Replay the original reference and compare all fixed screening candidates.

    Completed answers without supplied reference evidence have a known
    evaluator roster with unknown labels, unlike failed candidate answers
    whose task denominator is not known. Use the existing empty-submission
    reference calculation, explicitly marked as absent reference evidence.
    An omitted evaluator contributes unavailable predictions on every task.
    """
    spec = _open(native_plan, native_pin, bridge_design, bridge_pin, design, design_pin)
    p, _, plans, roster = bridge._replay(native_plan, native_pin, bridge_design, bridge_pin,
                                         tracepack, trace_pin, inventory, inventory_pin)
    original = bridge.report(native_plan, native_pin, bridge_design, bridge_pin, tracepack,
                             trace_pin, inventory, inventory_pin, evidence)
    references = bridge._index(evidence, ("query_id", "submissions", "report", "report_sha256"),
                               "query_id", bridge.MAX_QUERIES)
    attempts = bridge._index(attempt_sets, ("query_id", "evaluators"), "query_id", bridge.MAX_QUERIES)
    qual.require(set(attempts) <= set(plans), "evaluator attempts have no completed native response")
    models = ev._models(spec["evaluator_spec"]["evaluators"])
    policies = routing._spec(spec["policy_spec"], models)
    presentations = _presentation(spec["presentation"], models) if "presentation" in spec else None
    query_map = {r["query_id"]: r for r in p["queries"]}
    totals = _bucket(models, policies)
    by_probe = {probe: _bucket(models, policies) for probe in bridge.native.PROBES}
    children = []
    raw_bytes = 0
    for entry in roster:
        qid = entry["query_id"]
        query = query_map[qid]
        child = {
            "query_id": qid, "case_id": query["case_id"], "probe": query["probe"],
            "native_status": entry["native_status"], "plan_sha256": entry["plan_sha256"],
            "reference_status": "response_unavailable", "reference_report_sha256": None,
            "comparison_design_sha256": None, "policy_design_sha256": None,
            "comparison_report_sha256": None, "paired_report_sha256": None,
            "policy_report_sha256": None, "planned_task_counts": None,
            "artifact_receipts": [],
        }
        comparison = policy_report = None
        if presentations is not None:
            child["presentation_sha256"] = None
            child["expected_presentations"] = None
        if qid in plans:
            plan = plans[qid]
            pin = plan["sha256"]
            cd, pd = _child(plan, spec)
            presentation = None if presentations is None else _presentation_plan(plan, cd, presentations)
            if presentation is not None:
                child["presentation_sha256"] = presentation["sha256"]
                child["expected_presentations"] = presentation["payload"]["expected_presentations"]
            proof = references.get(qid)
            submissions = [] if proof is None else proof["submissions"]
            reference = qual.report(plan, pin, []) if proof is None else proof["report"]
            reference_pin = reference["sha256"]
            outputs, receipts, used = _outputs(
                plan, cd, attempts[qid]["evaluators"] if qid in attempts else [],
                models, MAX_TOTAL_RAW_BYTES - raw_bytes, presentation)
            raw_bytes += used
            comparison = ev.compare(plan, pin, cd, cd["sha256"], outputs,
                                    submissions, reference, reference_pin)
            pair_report = paired.report(plan, pin, cd, cd["sha256"], outputs,
                                        submissions, reference, reference_pin)
            policy_report = routing.report(plan, pin, cd, cd["sha256"], pd, pd["sha256"],
                                           outputs, submissions, reference, reference_pin)
            qual.require(policy_report["payload"]["base_comparison_sha256"] == comparison["sha256"],
                         "child routing report differs from canonical comparison")
            child.update(
                reference_status="reference_not_supplied" if proof is None else "reference_replayed",
                reference_report_sha256=None if proof is None else reference_pin,
                comparison_design_sha256=cd["sha256"], policy_design_sha256=pd["sha256"],
                comparison_report_sha256=comparison["sha256"], paired_report_sha256=pair_report["sha256"],
                policy_report_sha256=policy_report["sha256"],
                planned_task_counts=comparison["payload"]["planned_task_counts"],
                artifact_receipts=receipts,
            )
        _add(totals, child, comparison, policy_report, models, policies)
        _add(by_probe[query["probe"]], child, comparison, policy_report, models, policies)
        children.append(child)
    payload = {
        "native_plan_hash": native_pin, "bridge_design_sha256": bridge_pin,
        "screening_design_sha256": design_pin, "native_tracepack_hash": trace_pin,
        "inventory_sha256": inventory_pin, "supplemental_reference_report_sha256": original["sha256"],
        "synthetic": p["spec"]["synthetic"], "retained_raw_artifact_bytes_replayed": raw_bytes,
        "queries": children, "overall": _summary(totals, models, policies),
        "by_probe": [{"probe": name, **_summary(by_probe[name], models, policies)}
                     for name in bridge.native.PROBES],
        "output_frozen_before_reference_access_verified": False,
        "actual_provider_execution_verified": False, "reference_independence_verified": False,
        "actual_review_effectiveness_measured": False, "actual_clinician_time_measured": False,
        "policy_selected": False, "population_inference": False, "clinical_validation": False,
        "canonical_requirements_satisfied": False, "decision_grade": False, "deployment_authorized": False,
        "limitations": [
            "The original native capture and supplemental reference are replayed unchanged.",
            "Failed candidate responses have unknown task denominators; absent reference evidence gives unknown labels.",
            "Malformed evaluator text and omitted attempt inventories remain unavailable, never clear.",
            "Fixed-roster task and policy metrics do not establish clinical risk, repair or reviewer minutes.",
            "Controlled probes are descriptive; no policy or evaluator is selected or clinically qualified.",
        ],
    }
    if presentations is not None:
        payload["presentation_locked_by_design"] = True
        payload["presentation_roster_sha256"] = qual.hash_value(PRESENTATION, spec["presentation"])
        payload["prospective_presentation_registration_independently_verified"] = False
    return qual.seal(REPORT, payload)


def verify(native_plan, native_pin, bridge_design, bridge_pin, design, design_pin,
           tracepack, trace_pin, inventory, inventory_pin, evidence, attempt_sets, receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = report(native_plan, native_pin, bridge_design, bridge_pin, design, design_pin,
                     tracepack, trace_pin, inventory, inventory_pin, evidence, attempt_sets)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "controlled screening report does not replay")
    return rebuilt
