"""Shared bounded decoder for account-bound institutional review submissions.

This verifies the existing v1 schema and digest contract, not the identity
of a physician, independence of a review, or authenticity against an actor
who can rewrite both the database payload and its stored digest.
"""
import json

from . import buyer_plan, buyer_manual as manual, buyer_physician_review as review
from . import institution_access as access

MAX_NOTE=4000
# Six bytes per control character in JSON; normal UTF-8 needs at most four.
# The additional 1,000 bytes per verdict covers slot and verdict metadata.
BASE_BYTES=8192
PER_VERDICT_BYTES=25000


def byte_limit(n_slots):
    return BASE_BYTES+n_slots*PER_VERDICT_BYTES


# Internal fixed SQL projection. A BLOB result distinguishes checked TEXT
# from an unchecked database value; invalid or oversized rows become NULL.
PROJECTION="""CASE WHEN typeof(s.payload)='text'
    AND length(CAST(s.payload AS BLOB)) BETWEEN 1 AND ?
    THEN CAST(s.payload AS BLOB) END AS payload"""


def _unique_pairs(pairs):
    result={}
    for key,value in pairs:
        if key in result:
            raise ValueError("duplicate review field")
        result[key]=value
    return result


def _reject_constant(_):
    raise ValueError("nonfinite review value")


def decode(raw,*,reviewer,job,family,manifest,digest,slots):
    """Validate all v1 fields, exact flag types and complete verdict coverage."""
    try:
        if not isinstance(raw,bytes) or not 1<=len(raw)<=byte_limit(len(slots)):
            raise ValueError("invalid review storage")
        payload=json.loads(raw.decode("utf-8"),object_pairs_hook=_unique_pairs,
                           parse_constant=_reject_constant)
        manual._identifier(reviewer)
        manual._identifier(job)
        manual._identifier(family)
        manual._identifier(manifest,digest=True)
        manual._identifier(digest,digest=True)
    except (ValueError,TypeError,RecursionError) as exc:
        raise access.AccessDenied("review payload malformed or exceeds storage bounds") from exc
    expected={"schema":"institution-review/1","reviewer":reviewer,
              "job":job,"family":family,"manifest":manifest,
              "identity":"authenticated_local_account",
              "clinical_credentials_verified":False,"adjudicated":False,"decision_grade":False}
    if (not isinstance(payload,dict) or set(payload)!=set(expected)|{"verdicts"}
            or any(type(payload[k]) is not type(v) or payload[k]!=v
                   for k,v in expected.items())):
        raise access.AccessDenied("review provenance or integrity mismatch")
    verdicts=payload["verdicts"]
    if not isinstance(verdicts,list) or len(verdicts)!=len(slots):
        raise access.AccessDenied("review coverage mismatch")
    seen=set()
    for v in verdicts:
        if (not isinstance(v,dict) or set(v)!={"slot","verdict","notes"}
                or not isinstance(v["slot"],str) or v["slot"] not in slots
                or v["slot"] in seen or v["verdict"] not in review.VERDICTS
                or not isinstance(v["notes"],str) or len(v["notes"])>MAX_NOTE):
            raise access.AccessDenied("invalid stored review verdict")
        seen.add(v["slot"])
    try:
        if buyer_plan._digest(payload)!=digest:
            raise ValueError("digest differs")
    except (ValueError,TypeError,RecursionError) as exc:
        raise access.AccessDenied("review provenance or integrity mismatch") from exc
    return payload
