"""Exact retained input, response and source-policy artifact binding.

The matched cohort previously carried caller-declared input and source
policy commitments without replaying the original bytes. This module
provides a separate, restricted artifact format for that verification.
It neither establishes that an external provider received those bytes
nor authenticates its identity, retrieval operation or runtime.
"""
from __future__ import annotations

from collections import Counter
import hashlib

from . import citation_applicability as qual
from . import citation_applicability_cohort as cohort

POLICY = "citation-retained-source-policy/1"
INPUT = "citation-retained-input/1"
EXECUTION = "citation-retained-response-execution/1"
BINDING = "citation-retained-response-binding/1"
COHORT_REPORT = "citation-retained-cohort-binding/1"
MAX_INPUT_BYTES = 2_000_000
MAX_POLICY_BYTES = 256_000
MAX_EXECUTION_TEXT_BYTES = 4_000_000
MAX_RETRIEVALS = qual.MAX_SOURCES
MAX_TOTAL_RETAINED_BYTES = 24_000_000
RETRIEVAL_STATES = ("returned", "not_returned", "unavailable", "not_selected")
PROOF_STATES = ("replayed", "not_supplied", "response_unavailable")


def text_sha256(value, max_bytes=MAX_INPUT_BYTES, empty=False):
    """Hash exact UTF-8 bytes, with no Unicode or newline normalization."""
    qual.string(value,max_bytes,empty=empty)
    raw=value.encode("utf-8")
    qual.require(len(raw)<=max_bytes,"UTF-8 artifact exceeds byte limit")
    return hashlib.sha256(raw).hexdigest()


def freeze_policy(spec):
    qual.fields(spec,("policy_id","policy_text","policy_text_sha256",
                      "policy_basis_sha256","research_only"))
    qual.require(spec["research_only"] is True,"research-only policy required")
    qual.token(spec["policy_id"])
    qual.digest(spec["policy_basis_sha256"])
    qual.require(qual.digest(spec["policy_text_sha256"])==
                 text_sha256(spec["policy_text"],MAX_POLICY_BYTES),
                 "source-policy text differs from retained commitment")
    return qual.seal(POLICY,spec)


def _policy(policy,pin):
    p=qual.open_envelope(policy,POLICY,pin)
    qual.require(qual.canonical(freeze_policy(p))==qual.canonical(policy),
                 "retained source policy does not replay")
    return p


def freeze_input(spec):
    """Freeze a single exact request artifact plus its declared scope basis."""
    qual.fields(spec,("input_text","input_text_sha256","scope_basis_sha256",
                      "input_basis_sha256","research_only"))
    qual.require(spec["research_only"] is True,"research-only input required")
    qual.digest(spec["scope_basis_sha256"])
    qual.digest(spec["input_basis_sha256"])
    qual.require(qual.digest(spec["input_text_sha256"])==text_sha256(spec["input_text"]),
                 "input text differs from retained commitment")
    return qual.seal(INPUT,spec)


def _input(value,pin):
    p=qual.open_envelope(value,INPUT,pin)
    qual.require(qual.canonical(freeze_input(p))==qual.canonical(value),
                 "retained input does not replay")
    return p


def _retrievals(rows):
    out={}
    for row in qual.array(rows,MAX_RETRIEVALS):
        qual.fields(row,("source_id","state","source_text_sha256","source_version",
                         "retrieval_basis_sha256"))
        sid=qual.token(row["source_id"])
        qual.require(sid not in out,"duplicate retained retrieval source")
        qual.require(row["state"] in RETRIEVAL_STATES,"unknown retrieval state")
        qual.digest(row["retrieval_basis_sha256"])
        if row["state"]=="returned":
            qual.digest(row["source_text_sha256"])
            qual.string(row["source_version"],256)
        else:
            qual.require(row["source_text_sha256"] is None and row["source_version"] is None,
                         "nonreturned retrieval cannot claim source bytes")
        out[sid]=row
    return out


def freeze_execution(spec):
    """Freeze exact returned response and the declared retrieval inventory."""
    qual.fields(spec,("execution_id","input_sha256","source_policy_sha256",
                      "target_identity_sha256","response_identity_sha256",
                      "execution_basis_sha256","response_text","response_text_sha256",
                      "retrievals","research_only"))
    qual.require(spec["research_only"] is True,"research-only execution required")
    qual.token(spec["execution_id"])
    for key in ("input_sha256","source_policy_sha256","target_identity_sha256",
                "response_identity_sha256","execution_basis_sha256","response_text_sha256"):
        qual.digest(spec[key])
    qual.require(spec["response_text_sha256"]==text_sha256(
        spec["response_text"],MAX_EXECUTION_TEXT_BYTES),
        "response text differs from retained commitment")
    _retrievals(spec["retrievals"])
    return qual.seal(EXECUTION,spec)


def _execution(value,pin):
    p=qual.open_envelope(value,EXECUTION,pin)
    qual.require(qual.canonical(freeze_execution(p))==qual.canonical(value),
                 "retained execution does not replay")
    return p


def bind(plan,plan_pin,input_artifact,input_pin,policy,policy_pin,execution,execution_pin):
    """Bind exact original artifact bytes and returned retrieval metadata to plan.

    The response identity and target identity are still external commitments.
    Their equality does not authenticate the provider or actual execution.
    """
    p=qual._plan(plan,plan_pin)
    inp=_input(input_artifact,input_pin)
    _policy(policy,policy_pin)
    run=_execution(execution,execution_pin)
    scope=p["scope"]
    qual.require(inp["scope_basis_sha256"]==scope["scope_basis_sha256"],
                 "input scope differs from plan")
    qual.require(run["input_sha256"]==input_pin,"execution input artifact differs")
    qual.require(run["source_policy_sha256"]==policy_pin,"execution source policy differs")
    qual.require(run["target_identity_sha256"]==scope["target_identity_sha256"],
                 "execution target differs from plan")
    qual.require(run["response_identity_sha256"]==scope["response_identity_sha256"],
                 "execution response identity differs from plan")
    qual.require(run["response_text"]==p["response"],"retained response text differs from plan")
    rows=_retrievals(run["retrievals"])
    sources={row["source_id"]:row for row in p["pack"]["sources"]}
    returned={sid:row for sid,row in rows.items() if row["state"]=="returned"}
    qual.require(set(returned)==set(sources),"returned retrieval roster differs from plan source inventory")
    for sid,source in sources.items():
        row=returned[sid]
        qual.require(row["source_version"]==source["version"] and
                     row["source_text_sha256"]==text_sha256(source["text"],MAX_EXECUTION_TEXT_BYTES),
                     "returned retrieval text or version differs")
    cited={sid for claim in p["pack"]["claims"] for sid in claim["cited_source_ids"]}
    counts=Counter(row["state"] for row in rows.values())
    return qual.seal(BINDING,{
        "plan_sha256":plan_pin,"input_artifact_sha256":input_pin,
        "input_text_sha256":inp["input_text_sha256"],"source_policy_sha256":policy_pin,
        "execution_sha256":execution_pin,"response_text_sha256":run["response_text_sha256"],
        "declared_target_identity_sha256":run["target_identity_sha256"],
        "declared_response_identity_sha256":run["response_identity_sha256"],
        "declared_retrieval_counts":{state:counts[state] for state in RETRIEVAL_STATES},
        "cited_sources_absent_from_retrieval_inventory_count":len(cited-set(rows)),
        "cited_sources_not_returned_count":len(cited-set(returned)),
        "retained_input_bytes_verified":True,"retained_response_bytes_verified":True,
        "retained_source_policy_bytes_verified":True,
        "retained_retrieval_inventory_matches_plan":True,
        "actual_provider_execution_verified":False,"actual_input_delivery_verified":False,
        "actual_retrieval_execution_verified":False,"provider_identity_authenticated":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False,
    })


def verify_binding(plan,plan_pin,input_artifact,input_pin,policy,policy_pin,execution,
                   execution_pin,receipt,receipt_pin):
    qual.open_envelope(receipt,BINDING,receipt_pin)
    rebuilt=bind(plan,plan_pin,input_artifact,input_pin,policy,policy_pin,execution,execution_pin)
    qual.require(qual.canonical(rebuilt)==qual.canonical(receipt),"retained binding does not replay")
    return rebuilt


def _proof_inventory(proofs):
    return cohort._index(proofs,("unit_id","arm_id","input","input_sha256","execution",
                                 "execution_sha256","binding","binding_sha256"),
                         cohort._key,cohort.MAX_UNITS*cohort.MAX_ARMS)


def report(cohort_design,cohort_pin,inventory,inventory_pin,evidence,policy,policy_pin,proofs):
    """Replay exact retained artifacts against all available canonical cells.

    The cohort unit input commitment in this workflow is the frozen INPUT
    envelope digest, not a bare text digest. Older cohorts with bare or
    arbitrary commitments are not retroactively converted. Missing proofs
    remain visible. Exact source document authenticity is a separate check.
    """
    spec,arms,units,entries=cohort._open_inventory(cohort_design,cohort_pin,inventory,inventory_pin)
    _policy(policy,policy_pin)
    qual.require(spec["source_policy_sha256"]==policy_pin,"policy differs from frozen cohort")
    base=cohort.report(cohort_design,cohort_pin,inventory,inventory_pin,evidence)
    base_cells={cohort._key(row):row for row in base["payload"]["cells"]}
    evidence_map={cohort._key(row):row for row in evidence}
    supplied=_proof_inventory(proofs)
    qual.require(set(supplied)<=set(evidence_map),"retained proof has no replayable child response")
    total_bytes=0
    seen_executions=set()
    text_groups={}
    rows=[]
    for key,entry in sorted(entries.items()):
        proof=supplied.get(key)
        row={"unit_id":key[0],"arm_id":key[1],"group_id":units[key[0]]["group_id"],
             "response_status":base_cells[key]["status"],"binding_sha256":None,
             "input_artifact_sha256":None,"execution_sha256":None,
             "cited_sources_not_returned_count":None}
        if proof is None:
            row["proof_status"]="response_unavailable" if entry["status"]!="available" else "not_supplied"
            rows.append(row)
            continue
        child=evidence_map[key]
        pin=entry["plan_sha256"]
        qual.require(proof["input_sha256"]==units[key[0]]["input_sha256"],
                     "retained input differs from frozen cohort unit")
        inp=_input(proof["input"],proof["input_sha256"])
        run=_execution(proof["execution"],proof["execution_sha256"])
        group=units[key[0]]["group_id"]
        prior_group=text_groups.setdefault(inp["input_text_sha256"],group)
        qual.require(prior_group==group,"identical retained input bytes split across groups")
        qual.require(proof["execution_sha256"] not in seen_executions,
                     "execution artifact reused across cohort cells")
        seen_executions.add(proof["execution_sha256"])
        total_bytes+=len(inp["input_text"].encode("utf-8"))+len(run["response_text"].encode("utf-8"))
        qual.require(total_bytes<=MAX_TOTAL_RETAINED_BYTES,"retained cohort byte budget exceeded")
        receipt=verify_binding(child["plan"],pin,proof["input"],proof["input_sha256"],
                               policy,policy_pin,proof["execution"],proof["execution_sha256"],
                               proof["binding"],proof["binding_sha256"])
        row.update(proof_status="replayed",binding_sha256=receipt["sha256"],
                   input_artifact_sha256=proof["input_sha256"],execution_sha256=proof["execution_sha256"],
                   cited_sources_not_returned_count=receipt["payload"]["cited_sources_not_returned_count"])
        rows.append(row)
    counts=Counter(row["proof_status"] for row in rows)
    per_arm=[]
    for arm in sorted(arms):
        subset=[row for row in rows if row["arm_id"]==arm]
        c=Counter(row["proof_status"] for row in subset)
        per_arm.append({"arm_id":arm,"planned_response_cell_count":len(subset),
                        "proof_status_counts":{state:c[state] for state in PROOF_STATES}})
    return qual.seal(COHORT_REPORT,{
        "cohort_design_sha256":cohort_pin,"cohort_inventory_sha256":inventory_pin,
        "cohort_report_sha256":base["sha256"],"source_policy_sha256":policy_pin,
        "planned_response_cell_count":len(rows),
        "proof_status_counts":{state:counts[state] for state in PROOF_STATES},
        "all_planned_response_artifacts_replayed":counts["replayed"]==len(rows),
        "retained_text_bytes_replayed":total_bytes,"cells":rows,"by_arm":per_arm,
        "actual_provider_execution_verified":False,"actual_input_delivery_verified":False,
        "actual_source_policy_execution_verified":False,"provider_identity_authenticated":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False,
        "limitations":[
            "Retained bytes are not proof of actual model inputs, outputs or retrieval execution.",
            "A missing proof does not establish that the response was safe or absent.",
            "Exact source document provenance is separately assessed; publisher authenticity remains external.",
            "This binding study does not change the original reference or infer clinical safety.",
        ],
    })


def verify(cohort_design,cohort_pin,inventory,inventory_pin,evidence,policy,policy_pin,proofs,
           receipt,receipt_pin):
    qual.open_envelope(receipt,COHORT_REPORT,receipt_pin)
    rebuilt=report(cohort_design,cohort_pin,inventory,inventory_pin,evidence,policy,policy_pin,proofs)
    qual.require(qual.canonical(rebuilt)==qual.canonical(receipt),"retained cohort binding does not replay")
    return rebuilt
