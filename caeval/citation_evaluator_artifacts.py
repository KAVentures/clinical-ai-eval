"""Exact retained evaluator-output artifacts and deterministic decoding.

No model is contacted by this module. The operator supplies a complete
execution-attempt roster from approved custody. The only accepted available
output is a strict, bounded JSON object identifying the issued task and
packet and declaring a screening disposition. Invalid text remains a failed
attempt, not a clear label. The receipt is an integrity/replay check, not an
attestation of the actual provider execution or absence of clinical bias.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json

from . import citation_applicability as qual
from . import citation_evaluator_comparison as ev
from . import citation_applicability_cli as io

SCHEMA="citation-evaluator-artifact-replay/1"
OUTPUT_SCHEMA="citation-evaluator-response/1"
MAX_RAW_TEXT=16_384
MAX_TOTAL_TEXT=8_000_000
FAILURE_REASONS=frozenset(("timeout","execution_error","not_returned","version_unverified",
                           "not_executed","withdrawn"))
PARSE_STATES=("decoded","invalid_encoding_or_size","invalid_json","invalid_schema",
              "wrong_packet","wrong_task","invalid_disposition","unavailable")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _raw_text(value):
    # Outer artifact encoding must be valid UTF-8. An invalid transport
    # encoding is recorded by the producer as an execution failure.
    qual.require(isinstance(value,str),"returned artifact must be text")
    try:
        raw=value.encode("utf-8",errors="strict")
    except UnicodeError as exc:
        raise qual.QualificationError("invalid artifact UTF-8") from exc
    qual.require(len(raw)<=MAX_RAW_TEXT,"returned artifact exceeds retained size limit")
    return raw


def _decode(raw,packet_pin,task):
    """Classify a bounded retained response without executing content."""
    if not raw or len(raw)>MAX_RAW_TEXT:
        return "invalid_encoding_or_size",None
    try:
        text=raw.decode("utf-8",errors="strict")
    except UnicodeError:
        return "invalid_encoding_or_size",None
    try:
        value=json.loads(text,object_pairs_hook=io._unique,parse_constant=io._constant)
    except (ValueError,TypeError,RecursionError):
        return "invalid_json",None
    if not isinstance(value,dict) or set(value)!={"schema","packet_sha256","task","prediction"}:
        return "invalid_schema",None
    if value["schema"]!=OUTPUT_SCHEMA:
        return "invalid_schema",None
    if value["packet_sha256"]!=packet_pin:
        return "wrong_packet",None
    try:
        actual=ev._task_key(value["task"])
    except (ValueError,TypeError,KeyError):
        return "wrong_task",None
    if actual!=ev._task_key(task):
        return "wrong_task",None
    if value["prediction"] not in ("flag","clear","abstain"):
        return "invalid_disposition",None
    return "decoded",value["prediction"]


def _attempts(tasks,attempts):
    roster={ev._task_key(t):t for t in tasks}
    rows={}
    total=0
    for attempt in qual.array(attempts,ev.MAX_TASKS):
        qual.fields(attempt,("task","attempt_status","raw_response","failure_reason",
                             "execution_basis_sha256"))
        key=ev._task_key(attempt["task"])
        qual.require(key in roster and key not in rows,"unknown or duplicate attempt task")
        qual.digest(attempt["execution_basis_sha256"])
        state=attempt["attempt_status"]
        if state=="returned":
            qual.require(attempt["failure_reason"] is None,"returned attempt has failure reason")
            raw=_raw_text(attempt["raw_response"])
            total+=len(raw)
            qual.require(total<=MAX_TOTAL_TEXT,"attempt artifact roster exceeds size limit")
        elif state=="unavailable":
            qual.require(attempt["raw_response"] is None and isinstance(attempt["failure_reason"], str)
                         and attempt["failure_reason"] in FAILURE_REASONS,
                         "unavailable attempt requires reason and no response text")
            raw=None
        else:
            raise qual.QualificationError("invalid attempt state")
        rows[key]=(attempt,raw)
    qual.require(set(rows)==set(roster),"attempt inventory must include every planned task")
    return rows


def replay(plan,plan_pin,design,design_pin,evaluator_id,packet_pin,attempts):
    """Construct canonical screening output and a separate retained-attempt receipt."""
    design_value,models=ev._design(plan,plan_pin,design,design_pin)
    qual.require(qual.token(evaluator_id) in models,"evaluator not in roster")
    packet=ev.evaluator_packet(plan,plan_pin,design,design_pin,evaluator_id)
    qual.require(qual.digest(packet_pin)==packet["sha256"],"artifact packet differs")
    rows=_attempts(design_value["tasks"],attempts)
    output_rows=[]
    diagnostics=[]
    for key,(attempt,raw) in sorted(rows.items()):
        task=attempt["task"]
        if raw is None:
            state,prediction="unavailable",None
            reason=attempt["failure_reason"]
            digest=None
        else:
            state,prediction=_decode(raw,packet_pin,task)
            reason=None if state=="decoded" else "execution_error"
            digest=_sha(raw)
        output_rows.append({"task":task,"prediction":prediction or "unavailable",
                            "output_sha256":digest if state=="decoded" else None,
                            "unavailable_reason":reason})
        diagnostics.append({"task":task,"attempt_status":attempt["attempt_status"],
                            "parse_state":state,"raw_response_sha256":digest,
                            "raw_response_byte_count":None if raw is None else len(raw),
                            "declared_execution_basis_sha256":attempt["execution_basis_sha256"],
                            "screening_prediction":prediction or "unavailable",
                            "unavailable_reason":reason})
    output=ev.freeze_output(plan,plan_pin,design,design_pin,evaluator_id,packet_pin,output_rows)
    counts=Counter(r["parse_state"] for r in diagnostics)
    receipt=qual.seal(SCHEMA,{
        "plan_sha256":plan_pin,"design_sha256":design_pin,"packet_sha256":packet_pin,
        "evaluator_id":evaluator_id,"output_sha256":output["sha256"],
        "planned_task_count":len(diagnostics),
        "parse_state_counts":{state:counts[state] for state in PARSE_STATES},
        "retained_returned_artifact_count":sum(r["raw_response_sha256"] is not None for r in diagnostics),
        "diagnostics":diagnostics,
        "all_declared_attempts_represented":True,
        "provider_execution_independently_verified":False,
        "model_identity_independently_verified":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False,
        "limitations":[
            "Retained text decoding does not verify who generated the text.",
            "Malformed returned text is unavailable, not an adverse or nonadverse reference.",
            "Execution basis digests require external custody and verification.",
        ],
    })
    return {"output":output,"receipt":receipt}


def verify(plan,plan_pin,design,design_pin,evaluator_id,packet_pin,attempts,
           output,output_pin,receipt,receipt_pin):
    qual.open_envelope(output,ev.OUTPUT,output_pin)
    qual.open_envelope(receipt,SCHEMA,receipt_pin)
    rebuilt=replay(plan,plan_pin,design,design_pin,evaluator_id,packet_pin,attempts)
    qual.require(qual.canonical(rebuilt["output"])==qual.canonical(output) and
                 qual.canonical(rebuilt["receipt"])==qual.canonical(receipt),
                 "retained evaluator artifacts do not replay")
    return rebuilt
