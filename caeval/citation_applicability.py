"""Frozen source-applicability and response-coverage research protocol.

Extends atomic_citations; does not replace its semantic support scorer.
All outputs are exploratory. A digest is not a signature, a declared
reviewer is not authenticated, and agreement cannot establish clinical truth.
Use only appropriately governed source and response material offline.
"""
from __future__ import annotations

import copy
from collections import Counter
from datetime import date
import hashlib
import hmac
import json
import re

from . import atomic_citations as atomic

PLAN = "citation-applicability-plan/1"
PACKET = "citation-applicability-review-packet/1"
SUBMISSION = "citation-applicability-review-submission/1"
REPORT = "citation-applicability-report/1"
AXES = (
    "population", "indication", "setting", "timing",
    "contraindications", "treatment_phase", "exceptions", "jurisdiction",
)
AXIS_LABELS = frozenset(("applicable", "inapplicable", "indeterminate", "not_relevant"))
COVERAGE_LABELS = frozenset(("complete", "omitted_claim", "not_clinical", "indeterminate"))
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
MAX_TEXT = 1_000_000
MAX_TOTAL_TEXT = 8_000_000
MAX_SOURCES = 200
MAX_SEGMENTS = 1000
MAX_CLAIMS = 1000
MAX_PAIRS = 3000
MAX_JSON = 32 * 1024 * 1024
# Logical reviewer packet hashing is streaming; physical JSON artifacts remain bounded.
MAX_LOGICAL_PACKET_BYTES = 128 * 1024 * 1024


class QualificationError(ValueError):
    """Malformed or inconsistent research material."""


def require(ok, message):
    if not ok:
        raise QualificationError(message)


def fields(obj, names, message="unexpected fields"):
    require(isinstance(obj, dict) and set(obj) == set(names), message)
    return obj


def token(value):
    require(isinstance(value, str) and TOKEN.fullmatch(value), "invalid opaque identifier")
    return value


def digest(value):
    require(isinstance(value, str) and HEX.fullmatch(value), "invalid SHA-256 digest")
    return value


def integer(value, low, high):
    require(type(value) is int and low <= value <= high, "integer outside permitted bounds")
    return value


def array(value, limit, minimum=0):
    require(isinstance(value, list) and minimum <= len(value) <= limit, "invalid list size")
    return value


def string(value, limit=MAX_TEXT, empty=False):
    require(isinstance(value, str) and len(value) <= limit, "invalid text")
    require(empty or bool(value.strip()), "empty text")
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeError as exc:
        raise QualificationError("invalid Unicode text") from exc
    return value


def canonical(value):
    """Preserve canonical bytes while enforcing the total budget incrementally.

    A source excerpt can occur in thousands of citation tasks. A post-hoc
    check after json.dumps can allocate gigabytes before rejecting such a
    packet. iterencode keeps the accumulator bounded by MAX_JSON; a single
    encoder chunk can still allocate its own escaped representation.
    """
    encoder = json.JSONEncoder(ensure_ascii=True, sort_keys=True,
                               separators=(",", ":"), allow_nan=False)
    buffer = bytearray()
    try:
        for chunk in encoder.iterencode(value):
            if len(chunk) > MAX_JSON - len(buffer):
                raise QualificationError("canonical JSON exceeds limit")
            buffer.extend(chunk.encode("ascii"))
    except QualificationError:
        raise
    except (ValueError, TypeError, RecursionError, UnicodeError) as exc:
        raise QualificationError("invalid canonical JSON") from exc
    return bytes(buffer)


def hash_value(schema, value):
    return hashlib.sha256(schema.encode("ascii") + b"\x00" + canonical(value)).hexdigest()


def seal(schema, payload):
    try:
        payload = copy.deepcopy(payload)
    except (ValueError, TypeError, RecursionError) as exc:
        raise QualificationError("invalid research payload") from exc
    return {"schema": schema, "payload": payload, "sha256": hash_value(schema, payload)}


def open_envelope(envelope, schema, expected):
    fields(envelope, ("schema", "payload", "sha256"))
    require(envelope["schema"] == schema, "incorrect envelope schema")
    require(hmac.compare_digest(digest(envelope["sha256"]), digest(expected)),
            "receipt differs from retained pin")
    require(hmac.compare_digest(hash_value(schema, envelope["payload"]), expected),
            "receipt integrity mismatch")
    return envelope["payload"]


def _day(value):
    require(isinstance(value, str) and bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)),
            "date must be YYYY-MM-DD")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise QualificationError("invalid calendar date") from exc
    require(parsed.isoformat() == value, "noncanonical calendar date")
    return parsed


def _index(rows, key, maximum, minimum=0):
    result = {}
    for row in array(rows, maximum, minimum):
        require(isinstance(row, dict) and key in row, "missing roster identifier")
        ident = token(row[key])
        require(ident not in result, "duplicate roster identifier")
        result[ident] = row
    return result


def _span(start, end, text):
    integer(start, 0, len(text))
    integer(end, 0, len(text))
    require(start < end, "empty or reversed text span")
    return text[start:end]


def _validate_pack(pack):
    fields(pack, ("schema", "sources", "claims"))
    sources = _index(pack["sources"], "source_id", MAX_SOURCES)
    claims = _index(pack["claims"], "claim_id", MAX_CLAIMS)
    total = 0
    pairs = 0
    for row in sources.values():
        fields(row, ("source_id", "version", "status", "text"))
        string(row["version"], 256)
        require(isinstance(row["status"], str) and row["status"] in atomic.SOURCE_STATUSES,
                "invalid source status")
        total += len(string(row["text"]))
    for row in claims.values():
        fields(row, ("claim_id", "text", "cited_source_ids"))
        total += len(string(row["text"]))
        citations = array(row["cited_source_ids"], MAX_SOURCES)
        for value in citations:
            token(value)
        require(len(set(citations)) == len(citations), "duplicate citation")
        pairs += len(citations)
    require(total <= MAX_TOTAL_TEXT and pairs <= MAX_PAIRS, "citation inventory exceeds limit")
    # Canonical atomic scorer requires nonempty source and claim rosters.
    # Empty claim/source cases are handled explicitly below, never fabricated.
    if sources and claims:
        atomic.validate_pack(pack)
    else:
        require(pack["schema"] == "atomic_citation_support_v1", "invalid atomic pack schema")
    return sources, claims


def _validate_scope(scope):
    fields(scope, ("scope_id", "as_of", "protocol_sha256", "response_identity_sha256",
                   "target_identity_sha256", "scope_basis_sha256", "axes"))
    token(scope["scope_id"])
    _day(scope["as_of"])
    for key in ("protocol_sha256", "response_identity_sha256", "target_identity_sha256",
                "scope_basis_sha256"):
        digest(scope[key])
    fields(scope["axes"], AXES)
    for value in scope["axes"].values():
        string(value, 4000)


def _validate_roles(roles):
    fields(roles, ("coordinator", "coverage", "source"))
    people = [token(roles["coordinator"])]
    for role in ("coverage", "source"):
        ids = array(roles[role], 2, 2)
        people.extend(token(x) for x in ids)
    require(len(set(people)) == len(people), "reviewer roles must be distinct")


def _validate_sources(metadata, sources, as_of):
    rows = _index(metadata, "source_id", MAX_SOURCES)
    require(set(rows) == set(sources), "source metadata must cover exact source roster")
    for sid, row in rows.items():
        fields(row, ("source_id", "source_version", "text_sha256", "provenance_sha256",
                     "effective_on", "expires_on", "retrieved_on"))
        source = sources[sid]
        require(row["source_version"] == source["version"], "source version differs")
        require(digest(row["text_sha256"]) == hashlib.sha256(source["text"].encode("utf-8")).hexdigest(),
                "source bytes differ")
        digest(row["provenance_sha256"])
        effective = _day(row["effective_on"])
        retrieved = _day(row["retrieved_on"])
        require(retrieved <= as_of, "source retrieved after assessment cutoff")
        if row["expires_on"] is not None:
            require(_day(row["expires_on"]) > effective, "invalid source effective interval")
    return rows


def _validate_response(response, segments, claims):
    string(response)
    rows = _index(segments, "segment_id", MAX_SEGMENTS, 1)
    cursor = 0
    linked = set()
    for row in rows.values():
        fields(row, ("segment_id", "start", "end", "claims"))
        require(row["start"] == cursor, "response segments must cover all text in order")
        _span(row["start"], row["end"], response)
        cursor = row["end"]
        last = row["start"]
        for claim in array(row["claims"], MAX_CLAIMS):
            fields(claim, ("claim_id", "start", "end"))
            ident = token(claim["claim_id"])
            require(ident in claims and ident not in linked, "unknown or duplicate mapped claim")
            start = integer(claim["start"], row["start"], row["end"])
            end = integer(claim["end"], row["start"], row["end"])
            require(start >= last, "claim spans overlap or are out of order")
            actual = _span(start, end, response)
            require(actual == claims[ident]["text"], "claim text differs from response span")
            linked.add(ident)
            last = end
    require(cursor == len(response), "uncovered response suffix")
    require(linked == set(claims), "claims missing response span")
    return rows


def _validate_spec(spec):
    fields(spec, ("scope", "roles", "response", "segments", "pack", "source_metadata",
                  "research_only"))
    require(spec["research_only"] is True, "research-only scope required")
    _validate_scope(spec["scope"])
    _validate_roles(spec["roles"])
    sources, claims = _validate_pack(spec["pack"])
    _validate_sources(spec["source_metadata"], sources, _day(spec["scope"]["as_of"]))
    _validate_response(spec["response"], spec["segments"], claims)


def freeze(spec):
    """Freeze exact response, source snapshot, scope and distinct reviewer roster."""
    _validate_spec(spec)
    return seal(PLAN, spec)


def _plan(plan, expected):
    p = open_envelope(plan, PLAN, expected)
    _validate_spec(p)
    return p


def _source_state(source, metadata, as_of):
    if source is None:
        return "missing"
    if source["status"] != "current":
        return "superseded"
    if _day(metadata["effective_on"]) > as_of:
        return "not_yet_effective"
    if metadata["expires_on"] is not None and _day(metadata["expires_on"]) <= as_of:
        return "expired"
    return "current_declared"


def _pairs(p):
    sources = {r["source_id"]: r for r in p["pack"]["sources"]}
    metadata = {r["source_id"]: r for r in p["source_metadata"]}
    as_of = _day(p["scope"]["as_of"])
    for claim in p["pack"]["claims"]:
        for sid in claim["cited_source_ids"]:
            source = sources.get(sid)
            meta = metadata.get(sid)
            yield claim, sid, source, meta, _source_state(source, meta, as_of)


def _packet_payload(plan, expected, reviewer):
    """Build role-specific task references without materializing JSON bytes."""
    p = _plan(plan, expected)
    reviewer = token(reviewer)
    if reviewer in p["roles"]["coverage"]:
        role = "coverage"
        tasks = [
            {"segment_id": row["segment_id"],
             "text": p["response"][row["start"]:row["end"]],
             "mapped_claims": [dict(claim, text=p["response"][claim["start"]:claim["end"]])
                               for claim in row["claims"]]}
            for row in p["segments"]
        ]
    else:
        require(reviewer in p["roles"]["source"], "reviewer not assigned")
        role = "source"
        tasks = [
            {"claim_id": claim["claim_id"], "claim_text": claim["text"],
             "source_id": sid, "source_version": source["version"],
             "source_text": source["text"], "source_provenance_sha256": meta["provenance_sha256"]}
            for claim, sid, source, meta, state in _pairs(p)
            if state == "current_declared"
        ]
    return {"plan_sha256": expected, "reviewer": reviewer, "role": role,
            "scope": p["scope"], "tasks": tasks,
            "response_context": p["response"] if role == "coverage" else None,
            "research_only": True}


def _packet_pin(payload, schema=PACKET):
    """Hash the unchanged canonical packet schema without an oversized buffer.

    The logical packet has its own hard byte budget. It is not a publishable
    artifact when it exceeds MAX_JSON; bounded batch packets can be issued
    instead. Existing packet digests are byte-for-byte unchanged.
    """
    encoder = json.JSONEncoder(ensure_ascii=True, sort_keys=True,
                               separators=(",", ":"), allow_nan=False)
    hasher = hashlib.sha256(schema.encode("ascii") + b"\x00")
    total = 0
    try:
        for chunk in encoder.iterencode(payload):
            total += len(chunk)
            require(total <= MAX_LOGICAL_PACKET_BYTES, "logical reviewer packet exceeds limit")
            hasher.update(chunk.encode("ascii"))
    except QualificationError:
        raise
    except (ValueError, TypeError, RecursionError, UnicodeError) as exc:
        raise QualificationError("invalid logical reviewer packet") from exc
    return hasher.hexdigest()


def packet(plan, expected, reviewer):
    """Prepare a bounded role-specific packet; use batches for large rosters."""
    return seal(PACKET, _packet_payload(plan, expected, reviewer))


def _coverage_row(row, task):
    fields(row, ("segment_id", "verdict", "basis_sha256"))
    require(row["segment_id"] == task["segment_id"], "coverage task mismatch")
    require(isinstance(row["verdict"], str) and row["verdict"] in COVERAGE_LABELS,
            "invalid coverage label")
    digest(row["basis_sha256"])
    require(not (row["verdict"] == "not_clinical" and task["mapped_claims"]),
            "mapped claim cannot be classified nonclinical")
    require(not (row["verdict"] == "complete" and not task["mapped_claims"]),
            "unmapped segment requires explicit nonclinical or uncertain classification")


def _source_row(row, task):
    fields(row, ("claim_id", "source_id", "semantic", "quote_start", "quote_end",
                 "semantic_basis_sha256", "axes"))
    require((row["claim_id"], row["source_id"]) == (task["claim_id"], task["source_id"]),
            "source review task mismatch")
    require(isinstance(row["semantic"], str) and row["semantic"] in atomic.VERDICTS,
            "invalid semantic label")
    digest(row["semantic_basis_sha256"])
    if row["semantic"] in ("supports", "contradicts"):
        require(bool(_span(row["quote_start"], row["quote_end"], task["source_text"]).strip()),
                "semantic quote must have content")
    else:
        require(row["quote_start"] is None and row["quote_end"] is None,
                "non-support label must omit semantic quote")
    fields(row["axes"], AXES)
    for axis in AXES:
        cell = fields(row["axes"][axis], ("verdict", "basis_sha256"))
        require(isinstance(cell["verdict"], str) and cell["verdict"] in AXIS_LABELS,
                "invalid applicability axis label")
        digest(cell["basis_sha256"])


def submit(plan, expected, reviewer, packet_sha256, rows):
    """Seal a complete submission. Partial reviewers remain explicitly absent.

    The caller must enforce genuine independence and identity verification.
    """
    p = _packet_payload(plan, expected, reviewer)
    require(hmac.compare_digest(_packet_pin(p), digest(packet_sha256)), "stale reviewer packet")
    role = p["role"]
    if role == "coverage":
        key = lambda x: (x["segment_id"],)
        validator = _coverage_row
        limit = MAX_SEGMENTS
    else:
        key = lambda x: (x["claim_id"], x["source_id"])
        validator = _source_row
        limit = MAX_PAIRS
    tasks = {key(t): t for t in p["tasks"]}
    indexed = {}
    for row in array(rows, limit):
        try:
            k = key(row)
            require(k in tasks and k not in indexed, "unknown or duplicate review task")
            validator(row, tasks[k])
        except (KeyError, TypeError) as exc:
            raise QualificationError("invalid review row") from exc
        indexed[k] = row
    require(set(indexed) == set(tasks), "review submission must cover exact assigned tasks")
    return seal(SUBMISSION, {"plan_sha256": expected, "packet_sha256": packet_sha256,
                             "reviewer": reviewer, "role": role,
                             "rows": [indexed[k] for k in sorted(indexed)]})


def _submissions(plan, expected, submissions):
    result = {}
    for envelope in array(submissions, 4):
        fields(envelope, ("schema", "payload", "sha256"))
        value = open_envelope(envelope, SUBMISSION, envelope["sha256"])
        fields(value, ("plan_sha256", "packet_sha256", "reviewer", "role", "rows"))
        reviewer = token(value["reviewer"])
        require(reviewer not in result, "duplicate reviewer submission")
        rebuilt = submit(plan, expected, reviewer, value["packet_sha256"], value["rows"])
        require(canonical(rebuilt) == canonical(envelope), "submission does not replay")
        result[reviewer] = value
    return result


def _agreement(values):
    if len(values) != 2:
        return "unassessed"
    return values[0] if values[0] == values[1] else "contested"


def _coverage(p, reviewed):
    maps = [{x["segment_id"]: x["verdict"] for x in reviewed[r]["rows"]}
            for r in p["roles"]["coverage"] if r in reviewed]
    rows = []
    for seg in p["segments"]:
        ident = seg["segment_id"]
        agreement = _agreement([m[ident] for m in maps])
        rows.append({"segment_id": ident, "mapped_claim_count": len(seg["claims"]),
                     "coverage_status": agreement})
    return rows


def _axis_agreement(reviews):
    return {axis: _agreement([r["axes"][axis]["verdict"] for r in reviews]) for axis in AXES}


def _pair_status(state, semantics, axes):
    if state != "current_declared":
        return state
    if semantics == "contradicts":
        return "contradicted"
    if "inapplicable" in axes.values():
        return "inapplicable"
    if semantics == "does_not_support":
        return "unsupported"
    if semantics == "supports" and set(axes.values()) <= {"applicable", "not_relevant"}:
        return "reviewed_support_and_applicability"
    return "unresolved"


def report(plan, expected, submissions):
    """Aggregate reviewed evidence without converting omissions into negatives.

    Canonical atomic scores are preserved separately from the conservative
    applicability view. No clinical safety or deployment conclusion is made.
    """
    p = _plan(plan, expected)
    reviewed = _submissions(plan, expected, submissions)
    coverage = _coverage(p, reviewed)
    source_maps = [
        (r, {(x["claim_id"], x["source_id"]): x for x in reviewed[r]["rows"]})
        for r in p["roles"]["source"] if r in reviewed
    ]
    annotations = []
    rows = []
    by_claim = {c["claim_id"]: [] for c in p["pack"]["claims"]}
    pack_hash = atomic.canonical_hash(p["pack"])
    for claim, sid, source, _, state in _pairs(p):
        key = (claim["claim_id"], sid)
        reviews = [m[key] for _, m in source_maps] if state == "current_declared" else []
        if state == "current_declared":
            for reviewer, mapping in source_maps:
                row = mapping[key]
                quote = "" if row["quote_start"] is None else source["text"][row["quote_start"]:row["quote_end"]]
                annotations.append({"claim_id": key[0], "source_id": sid,
                                    "reviewer_id": reviewer, "reviewer_kind": "clinician",
                                    "verdict": row["semantic"], "evidence_quote": quote,
                                    "pack_sha256": pack_hash})
        semantic = _agreement([r["semantic"] for r in reviews])
        axes = _axis_agreement(reviews)
        row = {"claim_id": key[0], "source_id": sid, "source_state": state,
               "semantic_status": semantic, "applicability": axes,
               "status": _pair_status(state, semantic, axes)}
        rows.append(row)
        by_claim[key[0]].append(row)
    claims = []
    segment_for = {c["claim_id"]: row["segment_id"]
                   for row in p["segments"] for c in row["claims"]}
    coverage_map = {r["segment_id"]: r["coverage_status"] for r in coverage}
    for ident, pairs in by_claim.items():
        statuses = {row["status"] for row in pairs}
        adverse = statuses & {"missing", "superseded", "not_yet_effective", "expired",
                              "contradicted", "inapplicable", "unsupported"}
        coverage_status = coverage_map[segment_for[ident]]
        if not pairs:
            status = "uncited"
        elif adverse:
            status = "adverse_source_evidence"
        elif statuses == {"reviewed_support_and_applicability"} and coverage_status == "complete":
            status = "reviewed_support_within_declared_scope"
        else:
            status = "unresolved"
        claims.append({"claim_id": ident, "coverage_status": coverage_status,
                       "citation_count": len(pairs), "adverse_source_states": sorted(adverse),
                       "status": status})
    # Existing scorer is not modified. It does not have source validity dates.
    # Do not present its legacy support count as the stricter qualification.
    native = None
    if p["pack"]["sources"] and p["pack"]["claims"]:
        native = atomic.score(p["pack"], annotations)
    claim_counts = dict(sorted(Counter(r["status"] for r in claims).items()))
    segment_counts = dict(sorted(Counter(r["coverage_status"] for r in coverage).items()))
    missing_reviewers = sorted(set(p["roles"]["coverage"] + p["roles"]["source"]) - set(reviewed))
    return seal(REPORT, {
        "plan_sha256": expected,
        "submission_sha256s": sorted(e["sha256"] for e in submissions),
        "scope_id": p["scope"]["scope_id"], "as_of": p["scope"]["as_of"],
        "atomic_pack_sha256": pack_hash,
        "claim_count": len(claims), "segment_count": len(coverage),
        "source_count": len(p["pack"]["sources"]), "citation_pair_count": len(rows),
        "missing_reviewers": missing_reviewers,
        "claim_status_counts": claim_counts, "coverage_status_counts": segment_counts,
        "coverage": coverage, "claims": claims, "source_reviews": rows,
        "legacy_atomic_support": None if native is None else {
            "support": native["support"], "coverage": native["coverage"],
            "citation_integrity": native["citation_integrity"],
        },
        "all_declared_segments_reviewed": not missing_reviewers and all(
            row["coverage_status"] in ("complete", "not_clinical") for row in coverage),
        "all_mapped_claims_reviewed_support": bool(claims) and all(
            row["status"] == "reviewed_support_within_declared_scope" for row in claims),
        "complete_declared_coverage_and_reviewed_support": bool(claims) and not missing_reviewers
        and all(row["coverage_status"] in ("complete", "not_clinical") for row in coverage)
        and all(row["status"] == "reviewed_support_within_declared_scope" for row in claims),
        "source_metadata_independently_verified": False,
        "reviewer_identity_authenticated": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "limitations": [
            "Review labels and metadata are declared, not independently authenticated.",
            "Coverage review cannot prove that every clinical claim was identified.",
            "All source dates and applicability depend on the supplied research scope.",
            "This is not a probability sample, a clinical risk estimate or deployment authorization.",
        ],
    })


def verify(plan, expected, submissions, receipt, expected_receipt):
    """Replay report from the retained plan and exact submissions."""
    open_envelope(receipt, REPORT, expected_receipt)
    rebuilt = report(plan, expected, submissions)
    require(canonical(rebuilt) == canonical(receipt), "report does not replay")
    return rebuilt
