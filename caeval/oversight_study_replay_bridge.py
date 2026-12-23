"""Prospective protected study-to-research-replay bridge.

A buyer scope, research protocol, fixed audit and evaluator job roster
are committed before the keyed holdout plan is produced. The exact
native source-bound study and canonical final dossier are later replayed
into the existing research batch without retyping reviews, predictions or
results. This is supplementary research provenance, never clinical
equivalence, evidence qualification or a canonical suite execution.
External independently retained pins and actual preregistration remain
necessary: hashes alone do not prove when any document was created.
"""
from . import oversight_audit as audit
from . import oversight_holdout_bridge as holdout
from . import oversight_source_projection as projection
from . import oversight_native_audit as native
from . import oversight_native_source as source
from . import oversight_native_source_dossier as source_dossier
from . import oversight_study_ledger as ledger
from . import oversight_replay_batch as batch
from . import oversight_replay_package as replay

PROTOCOL_SCHEMA = "protected-study-replay-protocol/1"
LOCK_SCHEMA = "protected-study-replay-lock/1"
SCHEMA = "protected-study-replay-bridge/1"
INDEX_SCHEMA = "protected-study-replay-bridge-index/1"
SCOPE_SCHEMA = "protected-native-buyer-scope-binding/1"
MAX_BYTES = 100 * 1024 * 1024
PIN_FIELDS = ("bridge_sha256", "protocol_sha256", "lock_sha256",
              "source_dossier_sha256", "native_study_id", "native_binding_sha256",
              "source_roster_sha256", "ledger_dossier_sha256", "ledger_head_sha256")
AUTHORITY = ("clinical_validation", "decision_grade", "deployment_authorized")


def _deny_authority(p):
    for field in AUTHORITY:
        audit._require(p[field] is False, "research bridge cannot establish clinical authority")


def _scope(scope, expected_scope):
    """Check exact structural buyer scope; actual native state is checked at attach."""
    p = audit._open(scope, SCOPE_SCHEMA, expected_scope)
    audit._fields(p, ("buyer_plan_id", "buyer_scope_sha256", "native_selection_sha256",
        "native_required_suites", "target_identity_sha256", "target_runtime_identity_verified",
        "clinical_scope_equivalence_verified", *AUTHORITY), "invalid buyer scope commitment")
    for field in ("buyer_plan_id", "buyer_scope_sha256", "native_selection_sha256",
                  "target_identity_sha256"):
        audit._digest(p[field])
    _deny_authority(p)
    audit._require(p["target_runtime_identity_verified"] is False and
                   p["clinical_scope_equivalence_verified"] is False,
                   "buyer scope does not attest the target or clinical equivalence")
    suites = []
    for row in audit._array(p["native_required_suites"],100):
        audit._fields(row, ("suite","canonical_selection_status"), "invalid buyer suite roster")
        audit._require(row["canonical_selection_status"] in
                       ("runnable_not_execution_verified","required_but_not_run"),
                       "invalid buyer suite status")
        suites.append(audit._token(row["suite"]))
    audit._require(suites == sorted(set(suites)), "buyer suite roster must be ordered and unique")
    return p


def freeze_protocol(scope, expected_scope, spec):
    """Commit prospectively to endpoint, purpose, exact scope and evaluator jobs.

    The output digest is the protocol_sha256 in the original keyed holdout
    settings. The caller must independently retain it before collection.
    The fixed audit is always present; each prespecified evaluator has one
    exact version-bound qualification job. No optional extra jobs can be
    added after results become known. Other research methods retain their
    independently frozen programme and cannot be silently attached here.
    """
    sp = _scope(scope, expected_scope)
    audit._fields(spec, ("study_id","endpoint_id","programme_protocol_sha256",
        "runtime_basis_sha256","source_custody_basis_sha256","reference_protocol_sha256",
        "fixed_job","evaluators"), "invalid prospective study replay protocol")
    suites = {r["suite"] for r in sp["native_required_suites"]}

    def normalize(row, evaluator=False):
        fields = ("job_id","purpose_sha256","related_suites","association_basis_sha256")
        audit._fields(row, fields+("evaluator_sha256",) if evaluator else fields,
                      "invalid prospective replay job")
        related = sorted(audit._token(s) for s in audit._array(row["related_suites"],100))
        audit._require(len(related)==len(set(related)) and set(related)<=suites,
                       "unknown or duplicate related native suite")
        out = {"job_id":audit._token(row["job_id"]),
               "purpose_sha256":audit._digest(row["purpose_sha256"]),
               "related_suites":related,
               "association_basis_sha256":audit._digest(row["association_basis_sha256"])}
        if evaluator:
            out["evaluator_sha256"] = audit._digest(row["evaluator_sha256"])
        return out

    fixed = normalize(spec["fixed_job"])
    evaluators = sorted((normalize(r,True) for r in audit._array(
        spec["evaluators"], min(ledger.MAX_EVALUATORS,batch.MAX_JOBS-1))),
        key=lambda r:r["job_id"])
    names = [fixed["job_id"],*(r["job_id"] for r in evaluators)]
    ids = [r["evaluator_sha256"] for r in evaluators]
    audit._require(len(set(names))==len(names) and len(set(ids))==len(ids),
                   "duplicate fixed/evaluator job or evaluator identity")
    return audit._seal(PROTOCOL_SCHEMA,{
        "scope":scope, "scope_sha256":expected_scope,
        "study_id":audit._token(spec["study_id"]), "endpoint_id":audit._token(spec["endpoint_id"]),
        **{k:audit._digest(spec[k]) for k in ("programme_protocol_sha256","runtime_basis_sha256",
            "source_custody_basis_sha256","reference_protocol_sha256")},
        "fixed_job":fixed,"evaluators":evaluators,
        "external_preregistration_verified":False,"clinical_scope_equivalence_verified":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})


def verify_protocol(protocol, expected_protocol):
    p = audit._open(protocol, PROTOCOL_SCHEMA, expected_protocol)
    names = ("study_id","endpoint_id","programme_protocol_sha256",
        "runtime_basis_sha256","source_custody_basis_sha256","reference_protocol_sha256",
        "fixed_job","evaluators")
    rebuilt = freeze_protocol(p["scope"],p["scope_sha256"],{k:p[k] for k in names})
    audit._require(rebuilt==protocol,"prospective study replay protocol does not reproduce")
    return p


def _batch_plan(p):
    fixed = p["fixed_job"]
    jobs = [{"job_id":fixed["job_id"],"method_id":"fixed_audit",
             "purpose_sha256":fixed["purpose_sha256"],"scope_basis_sha256":p["scope_sha256"],
             "depends_on":[]}]
    for item in p["evaluators"]:
        jobs.append({"job_id":item["job_id"],"method_id":"evaluator_qualification",
                     "purpose_sha256":item["purpose_sha256"],"scope_basis_sha256":p["scope_sha256"],
                     "depends_on":[fixed["job_id"]]})
    return batch.freeze({"batch_id":p["study_id"],
        "programme_protocol_sha256":p["programme_protocol_sha256"],
        "runtime_basis_sha256":p["runtime_basis_sha256"],
        "source_custody_basis_sha256":p["source_custody_basis_sha256"],
        "jobs":jobs,"research_only":True})


def lock(protocol, expected_protocol, holdout_binding, expected_holdout,
         roster, expected_roster, native_binding, expected_native_binding):
    """Bind the frozen original plan and native study before opening its draw.

    The original holdout commitment is verified structurally, not with
    private native keys. The approved custodian must separately replay
    the keyed holdout and full custody preparation. This function binds
    the outputs of those original steps, not a second partition engine.
    """
    p = verify_protocol(protocol,expected_protocol)
    h = audit._open(holdout_binding,holdout.SCHEMA,expected_holdout)
    audit._require(h["protocol_sha256"]==expected_protocol,
                   "original holdout did not commit to this prospective protocol")
    plan = h["audit_plan"]
    spec = audit.verify_plan(plan,plan["sha256"])
    audit._require(spec["study_id"]==p["study_id"] and spec["endpoint_id"]==p["endpoint_id"],
                   "original study or endpoint differs from prospective protocol")
    projection.verify(plan,plan["sha256"],roster,expected_roster)
    audit._require(roster["payload"]["holdout_binding_sha256"]==expected_holdout,
                   "source roster does not bind the exact holdout receipt")
    b = audit._open(native_binding,native.BINDING_SCHEMA,expected_native_binding)
    audit._require(native._binding(plan,plan["sha256"],b["custodian_id"],
                                  expected_roster,source.MODE)==native_binding,
                   "native study binding differs from original source-bound plan")
    return audit._seal(LOCK_SCHEMA,{
        "protocol":protocol,"protocol_sha256":expected_protocol,
        "holdout_binding":holdout_binding,"holdout_binding_sha256":expected_holdout,
        "source_roster":roster,"source_roster_sha256":expected_roster,
        "native_binding":native_binding,"native_binding_sha256":expected_native_binding,
        "native_study_id":native._id(native_binding),"original_plan_sha256":plan["sha256"],
        "batch_plan":_batch_plan(p),
        "external_preregistration_verified":False,"keyed_holdout_replayed_here":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})


def verify_lock(locked, expected_lock, expected_protocol):
    p = audit._open(locked,LOCK_SCHEMA,expected_lock)
    audit._require(p["protocol_sha256"]==audit._digest(expected_protocol),
                   "locked protocol differs from independent pin")
    rebuilt = lock(p["protocol"],expected_protocol,p["holdout_binding"],p["holdout_binding_sha256"],
                   p["source_roster"],p["source_roster_sha256"],p["native_binding"],
                   p["native_binding_sha256"])
    audit._require(rebuilt==locked,"protected study replay lock does not reproduce")
    return p


def _source_pins(p, source_pin, dossier_pin, head_pin):
    return {"expected_package":audit._digest(source_pin),"expected_study":p["native_study_id"],
            "expected_binding":p["native_binding_sha256"],"expected_roster":p["source_roster_sha256"],
            "expected_dossier":audit._digest(dossier_pin),"expected_head":audit._digest(head_pin)}


def _arguments(p, state):
    protocol = p["protocol"]["payload"]
    fixed = protocol["fixed_job"]
    expected = {r["evaluator_sha256"] for r in protocol["evaluators"]}
    # A missing prespecified screening roster cannot be silently dropped;
    # neither can an unregistered evaluator be inserted into the study.
    audit._require(set(state.predictions)<=expected,
                   "finalized study contains an evaluator outside the prospective roster")
    common = {"plan":state.plan,"expected_plan":state.plan["sha256"],
              "expected_draw":state.draw["sha256"],"reviews":state.reviews}
    rows = [{"job_id":fixed["job_id"],"arguments":dict(common,receipt=state.draw),
             "pending_reason_sha256":None}]
    for item in protocol["evaluators"]:
        key, identity = item["job_id"], item["evaluator_sha256"]
        if identity not in state.predictions:
            # This reason is structural and reproducible, not a fabricated
            # external explanation for why the evaluator was not available.
            rows.append({"job_id":key,"arguments":None,
                "pending_reason_sha256":audit._hash("protected-missing-frozen-evaluator/1",
                    {"job_id":key,"evaluator_sha256":identity,"plan_sha256":state.plan["sha256"]})})
        else:
            pred = state.predictions[identity]
            rows.append({"job_id":key,"arguments":dict(common,draw=state.draw,
                predictions=pred,expected_predictions=pred["sha256"]),"pending_reason_sha256":None})
    return rows


def _check_results(p, package, state):
    protocol = p["protocol"]["payload"]
    fixed, evaluator_reports = state.reports()
    original = {r["evaluator_sha256"]:r["report"] for r in evaluator_reports}
    results = {r["job_id"]:r for r in package["payload"]["report"]["payload"]["job_results"]}
    fixed_row = results[protocol["fixed_job"]["job_id"]]
    audit._require(fixed_row["status"]=="recomputed" and fixed_row["result"]==fixed,
                   "fixed replay does not equal the original scientific report")
    for item in protocol["evaluators"]:
        row = results[item["job_id"]]
        identity = item["evaluator_sha256"]
        if identity not in original:
            audit._require(row["status"]=="inputs_pending" and row["result"] is None,
                           "missing frozen evaluator was not preserved as pending")
        else:
            audit._require(row["status"]=="recomputed" and row["result"]==original[identity],
                           "evaluator replay does not equal original scientific report")


def build(locked, expected_lock, expected_protocol, original_source_dossier,
          expected_source_dossier, expected_ledger_dossier, expected_head):
    """Reconstruct exact native reports in the existing replay package."""
    p = verify_lock(locked,expected_lock,expected_protocol)
    pins = _source_pins(p,expected_source_dossier,expected_ledger_dossier,expected_head)
    verified = source_dossier.verify(original_source_dossier,**pins)
    original = original_source_dossier["payload"]
    audit._require(original["native_binding"]==p["native_binding"] and
                   original["source_roster"]==p["source_roster"],
                   "source dossier does not bind the prospectively locked source study")
    state = ledger.replay(original["canonical_ledger_dossier"]["payload"]["events"],expected_head)
    audit._require(state.phase=="finalized" and state.plan==p["holdout_binding"]["payload"]["audit_plan"],
                   "final native study differs from prospectively locked original plan")
    plan = p["batch_plan"]
    inputs = batch.prepare_inputs(plan,plan["sha256"],_arguments(p,state))
    package = replay.build(plan,plan["sha256"],inputs,inputs["sha256"])
    _check_results(p,package,state)
    result = audit._seal(SCHEMA,{
        "lock":locked,"source_dossier":original_source_dossier,"replay_package":package,
        "pins":{"protocol_sha256":expected_protocol,"lock_sha256":expected_lock,
            "source_dossier_sha256":expected_source_dossier,
            "native_study_id":p["native_study_id"],"native_binding_sha256":p["native_binding_sha256"],
            "source_roster_sha256":p["source_roster_sha256"],
            "ledger_dossier_sha256":expected_ledger_dossier,"ledger_head_sha256":expected_head},
        "source_dossier_verification_sha256":verified["sha256"],
        "original_report_equality_checked":True,"external_preregistration_verified":False,
        "external_source_bytes_checked":False,"historical_actor_authenticity_verified":False,
        "clinical_scope_equivalence_verified":False,"publication_safe":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
    audit._require(len(audit._canonical(result))<=MAX_BYTES,"study replay bridge exceeds byte limit")
    return result


def pins(value):
    """Strict externally retained pin document; never derive it for verification."""
    audit._fields(value,PIN_FIELDS,"independent study replay bridge pins required")
    return {k:audit._digest(value[k]) for k in PIN_FIELDS}


def verify(bundle, independent_pins):
    expected = pins(independent_pins)
    audit._require(len(audit._canonical(bundle))<=MAX_BYTES,"study replay bridge exceeds byte limit")
    p = audit._open(bundle,SCHEMA,expected["bridge_sha256"])
    audit._require(p["pins"]=={k:v for k,v in expected.items() if k!="bridge_sha256"},
                   "study replay bridge differs from independent pins")
    rebuilt = build(p["lock"],expected["lock_sha256"],expected["protocol_sha256"],
        p["source_dossier"],expected["source_dossier_sha256"],expected["ledger_dossier_sha256"],
        expected["ledger_head_sha256"])
    audit._require(rebuilt==bundle,"study replay bridge does not reproduce")
    return p


def index(bundle, independent_pins):
    """Restricted metadata-only provenance of the exact native-to-replay link."""
    p = verify(bundle,independent_pins)
    protocol = p["lock"]["payload"]["protocol"]["payload"]
    rows = [protocol["fixed_job"],*protocol["evaluators"]]
    mappings = [{k:row[k] for k in ("job_id","related_suites","association_basis_sha256")}
                for row in sorted(rows,key=lambda r:r["job_id"])]
    pkg = p["replay_package"]
    return audit._seal(INDEX_SCHEMA,{
        "independent_pins":pins(independent_pins),
        "buyer_scope_sha256":protocol["scope_sha256"],
        "replay_package_sha256":pkg["sha256"],
        "mappings":mappings,"original_report_equality_checked":True,
        "source_dossier_replayed":True,"native_input_values_included":False,
        "native_result_payloads_included":False,"external_preregistration_verified":False,
        "external_source_bytes_checked":False,"historical_actor_authenticity_verified":False,
        "clinical_scope_equivalence_verified":False,"publication_safe":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
