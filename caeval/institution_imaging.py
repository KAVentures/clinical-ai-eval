"""Audited institution-controlled diagnostic imaging study lifecycle.

Private reference cohort and individual results are never available to operators.
A frozen study ID cannot be replaced, and submissions cannot be retried with
different content. This is a separate exploratory research lane.
"""
import json
from . import diagnostic_imaging as imaging, institution_access as access
from . import institution_worker_write as writes

FROZEN = "diagnostic-imaging-study-frozen"
SUBMITTED = "diagnostic-imaging-predictions-locked"
SEALED = "diagnostic-imaging-study-sealed"
MAX_STUDIES = 30
MAX_INPUT = 1024 * 1024


def _actor(conn, actor, *roles):
    access.require(actor, *roles)
    user = conn.execute("SELECT role,enabled FROM users WHERE id=?", (actor["user_id"],)).fetchone()
    if not user or user["enabled"]!=1 or user["role"] != actor["role"]:
        raise access.AccessDenied("active imaging research account required")


def _schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS diagnostic_imaging_studies(
        id TEXT PRIMARY KEY, payload TEXT NOT NULL, digest TEXT NOT NULL,
        actor TEXT NOT NULL, audit_seq INTEGER NOT NULL UNIQUE)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS diagnostic_imaging_submissions(
        study TEXT NOT NULL REFERENCES diagnostic_imaging_studies(id),
        candidate TEXT NOT NULL, payload TEXT NOT NULL, digest TEXT NOT NULL,
        actor TEXT NOT NULL, audit_seq INTEGER NOT NULL UNIQUE,
        PRIMARY KEY(study,candidate))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS diagnostic_imaging_seals(
        study TEXT PRIMARY KEY REFERENCES diagnostic_imaging_studies(id),
        digest TEXT NOT NULL, actor TEXT NOT NULL, audit_seq INTEGER NOT NULL UNIQUE)""")
    from . import institution_imaging_reference as reference
    reference._schema(conn)
    from . import institution_imaging_transport as transport
    transport.schema(conn)


def _json(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def _audit(conn, actor, action, obj):
    return writes.audit(conn,actor["user_id"],action,obj)


_INSERTS={
    "diagnostic_imaging_studies":("id","payload","digest","actor","audit_seq"),
    "diagnostic_imaging_submissions":("study","candidate","payload","digest","actor","audit_seq"),
    "diagnostic_imaging_seals":("study","digest","actor","audit_seq"),
    "imaging_reference_protocols":("id","payload","digest","actor","audit_seq"),
    "imaging_reference_ratings":("study","actor","payload","digest","audit_seq"),
    "imaging_reference_links":("study","plan_digest","digest","actor","audit_seq"),
    "diagnostic_imaging_collection_receipts":("study","candidate","payload","digest","actor","audit_seq"),
}


def _insert(conn,table,values):
    """Check one exact native record; table and column names are fixed."""
    columns=_INSERTS[table]
    expected=tuple(values)
    if "payload" in columns:
        raw=expected[columns.index("payload")]
        if not isinstance(raw,str) or not 1<=len(raw.encode("utf-8"))<=imaging.MAX_FILE:
            raise access.AccessDenied("imaging payload exceeds storage limit")
    def verify():
        row=conn.execute("SELECT "+",".join(columns)+" FROM "+table+" WHERE audit_seq=?",
                         (expected[-1],)).fetchone()
        return row is not None and tuple(row)==expected
    writes.one(conn,"INSERT INTO "+table+"("+",".join(columns)+") VALUES("+",".join("?" for _ in columns)+")",
               expected,verify,label="imaging record "+table)


_PAYLOAD="""CASE WHEN typeof(payload)='text'
    AND length(CAST(payload AS BLOB)) BETWEEN 1 AND ?
    THEN CAST(payload AS BLOB) END AS payload"""


def _payload_rows(conn,table,key,value,*,maximum_rows):
    """Fixed native schema projection; never materialize unchecked payloads."""
    cols=_INSERTS[table]
    if "payload" not in cols or key!=cols[0]:
        raise access.AccessDenied("invalid imaging storage projection")
    projection=",".join(_PAYLOAD if col=="payload" else col for col in cols)
    rows=conn.execute("SELECT "+projection+" FROM "+table+" WHERE "+key+"=? ORDER BY audit_seq LIMIT ?",
                      (imaging.MAX_FILE,value,maximum_rows+1)).fetchall()
    if len(rows)>maximum_rows:
        raise access.AccessDenied("imaging record inventory exceeds limit")
    return rows


def _payload(raw):
    try:
        value=imaging._decode(raw)
        if not isinstance(value,dict):
            raise ValueError("invalid native imaging payload")
        return value
    except (ValueError,TypeError,RecursionError) as exc:
        raise access.AccessDenied("invalid or oversized imaging payload") from exc


def _audit_inventory(conn,table,action,cols,maximum):
    if table not in _INSERTS or any(k not in _INSERTS[table] for k in cols):
        raise access.AccessDenied("invalid imaging audit projection")
    fields=",".join(dict.fromkeys(("audit_seq","actor",*cols)))
    rows=conn.execute("SELECT "+fields+" FROM "+table+" LIMIT ?",(maximum+1,)).fetchall()
    events=conn.execute("SELECT seq,actor,object_id FROM audit WHERE action=? AND outcome='ok' LIMIT ?",
                        (action,maximum+1)).fetchall()
    if len(rows)>maximum or len(events)>maximum:
        raise access.AccessDenied("imaging audit inventory exceeds limit")
    try:
        if any(type(r["audit_seq"]) is not int or r["audit_seq"]<=0
               or not isinstance(r["actor"],str)
               or any(not isinstance(r[k],str) for k in cols) for r in rows):
            raise ValueError("invalid imaging audit fields")
        expected={(r["audit_seq"],r["actor"],":".join(r[k] for k in cols)) for r in rows}
        actual={(r["seq"],r["actor"],r["object_id"]) for r in events}
    except (TypeError,ValueError) as exc:
        raise access.AccessDenied("imaging audit inventory malformed") from exc
    if len(expected)!=len(rows) or len(actual)!=len(events) or expected!=actual:
        raise access.AccessDenied("imaging audit inventory mismatch")


def _inventory(conn):
    """Detect deleted/extra records and incorrect event linkage, not OS compromise."""
    for table,action,cols,limit in (
            ("diagnostic_imaging_studies",FROZEN,("id","digest"),MAX_STUDIES),
            ("diagnostic_imaging_submissions",SUBMITTED,("study","candidate","digest"),MAX_STUDIES*imaging.MAX_CANDIDATES),
            ("diagnostic_imaging_seals",SEALED,("study","digest"),MAX_STUDIES)):
        _audit_inventory(conn,table,action,cols,limit)
    from . import institution_imaging_reference as reference
    reference._inventory(conn)
    from . import institution_imaging_transport as transport
    transport.inventory(conn)


def _get(conn, ident):
    if not imaging._token(ident):
        raise access.AccessDenied("invalid study identifier")
    rows=_payload_rows(conn,"diagnostic_imaging_studies","id",ident,maximum_rows=1)
    if not rows:
        raise access.AccessDenied("unknown imaging study")
    row=rows[0]
    plan=_payload(row["payload"])
    imaging._verify_plan(plan)
    if plan["digest"] != row["digest"] or plan["spec"]["study_id"] != ident:
        raise access.AccessDenied("imaging study integrity mismatch")
    from . import institution_imaging_reference as reference
    reference.check_link(conn,plan)
    docs = []
    for sub in sorted(_payload_rows(conn,"diagnostic_imaging_submissions","study",ident,
                       maximum_rows=imaging.MAX_CANDIDATES),key=lambda r:r["candidate"]):
        doc=_payload(sub["payload"])
        imaging._predictions(plan, doc)
        if (imaging._digest(doc) != sub["digest"] or doc["candidate"]["id"] != sub["candidate"]
                or sub["audit_seq"] <= row["audit_seq"]):
            raise access.AccessDenied("imaging submission integrity mismatch")
        docs.append(doc)
    from . import institution_imaging_transport as transport
    transport.check(conn,plan,docs)
    seal = conn.execute("SELECT * FROM diagnostic_imaging_seals WHERE study=?", (ident,)).fetchone()
    evidence = None
    if seal:
        evidence = imaging.package(plan, docs)
        last = conn.execute("SELECT max(audit_seq) FROM diagnostic_imaging_submissions WHERE study=?", (ident,)).fetchone()[0]
        if seal["digest"] != evidence["digest"] or seal["audit_seq"] <= max(row["audit_seq"], last or 0):
            raise access.AccessDenied("sealed imaging evidence integrity mismatch")
    return plan, docs, evidence


def _status(plan, docs, evidence, *, committee=False):
    spec = plan["spec"]
    submitted = {d["candidate"]["id"] for d in docs}
    result = {"id": spec["study_id"], "task_id": spec["task_id"], "modality": spec["modality"],
              "n_cases": len(spec["cases"]), "state": "sealed" if evidence else "collecting",
              "candidates": [{**c, "submitted": c["id"] in submitted} for c in spec["candidates"]],
              "decision_grade": False}
    # No reference prevalence, case labels, strata, salt or individual
    # predictions. Committee sees coverage only, not even subgroup metrics.
    if evidence:
        result["evidence_digest"] = evidence["digest"]
        result["roster_complete"] = evidence["report"]["roster_complete"]
        if not committee:
            result["metrics"] = [
                {"candidate": c["candidate"], "status": c["status"],
                 "overall": c["metrics"]["overall"] if c["metrics"] else None}
                for c in evidence["report"]["candidates"]]
    return result


def _import_allowed(conn,plan):
    from . import institution_imaging_reference as reference
    if reference.reserved(conn,plan["spec"]["study_id"]) or plan["spec"]["reference_method"]==reference.ref.METHOD:
        raise access.AccessDenied("reserved reference study must use independent review finalization")


def preview(directory, actor, spec):
    with access.db(directory) as conn:
        _actor(conn, actor, "admin")
        _schema(conn)
        conn.execute("BEGIN")
        _inventory(conn)
        # Deterministic validation only. The preview nonce is never exported.
        p = imaging.freeze(spec, private_nonce="0"*64, confirmed=True)
        _import_allowed(conn,p)
        if conn.execute("SELECT 1 FROM diagnostic_imaging_studies WHERE id=?", (p["spec"]["study_id"],)).fetchone():
            raise access.AccessDenied("study ID already frozen")
        return {"spec": p["spec"], "approval_digest": imaging._digest(p["spec"]),
                "n_cases": len(p["spec"]["cases"]), "decision_grade": False}


def freeze(directory, actor, spec, approval_digest, *, confirmed=False):
    if confirmed is not True:
        raise access.AccessDenied("explicit prospective freeze required")
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        _actor(conn, actor, "admin")
        _inventory(conn)
        plan = imaging.freeze(spec, confirmed=True)
        _import_allowed(conn,plan)
        if imaging._digest(plan["spec"]) != approval_digest:
            raise access.AccessDenied("study differs from approved preview")
        ident = plan["spec"]["study_id"]
        if conn.execute("SELECT 1 FROM diagnostic_imaging_studies WHERE id=?", (ident,)).fetchone():
            raise access.AccessDenied("study ID already frozen")
        if conn.execute("SELECT count(*) FROM diagnostic_imaging_studies").fetchone()[0] >= MAX_STUDIES:
            raise access.AccessDenied("imaging study limit reached")
        seq = _audit(conn, actor, FROZEN, ident+":"+plan["digest"])
        _insert(conn,"diagnostic_imaging_studies",(ident, _json(plan), plan["digest"], actor["user_id"], seq))
        return ident


def overview(directory, actor, *, committee=False):
    with access.db(directory) as conn:
        _actor(conn, actor, *(("admin", "operator", "observer") if committee else ("admin", "operator")))
        _schema(conn)
        conn.execute("BEGIN")
        _inventory(conn)
        result = []
        for row in conn.execute("SELECT id FROM diagnostic_imaging_studies ORDER BY audit_seq").fetchall():
            try:
                result.append(_status(*_get(conn, row["id"]), committee=committee or actor["role"] != "admin"))
            except (ValueError, KeyError, TypeError, AttributeError, RuntimeError):
                result.append({"id": row["id"], "state": "unavailable", "decision_grade": False})
        return result


def detail(directory, actor, ident):
    with access.db(directory) as conn:
        _actor(conn, actor, "admin", "operator")
        _schema(conn)
        conn.execute("BEGIN")
        _inventory(conn)
        result = _status(*_get(conn, ident), committee=actor["role"] != "admin")
        from . import institution_imaging_transport as transport
        result["collection_receipts"] = transport.status(conn,ident)
        return result


def download(directory, actor, ident, candidate, kind):
    if kind not in ("exchange", "template"):
        raise access.AccessDenied("invalid candidate export")
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        _actor(conn, actor, "admin", "operator")
        _inventory(conn)
        plan, _, evidence = _get(conn, ident)
        if evidence:
            raise access.AccessDenied("sealed study cannot export candidate material")
        doc = (imaging.exchange if kind == "exchange" else imaging.template)(plan, candidate)
        _audit(conn, actor, "diagnostic-imaging-candidate-exported", ident+":"+candidate+":"+kind+":"+imaging._digest(doc))
        return doc


def submit(directory, actor, ident, doc, *, confirmed=False, receipt=None):
    if confirmed is not True:
        raise access.AccessDenied("explicit prediction lock required")
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        _actor(conn, actor, "admin", "operator")
        _inventory(conn)
        plan, docs, evidence = _get(conn, ident)
        if evidence:
            raise access.AccessDenied("study already sealed")
        imaging._predictions(plan, doc)
        from . import institution_imaging_transport as transport
        if receipt is not None:
            transport.validate(plan,receipt)
            if imaging._digest(receipt["predictions"]) != imaging._digest(doc):
                raise access.AccessDenied("receipt differs from submitted predictions")
        candidate = doc["candidate"]["id"]
        digest = imaging._digest(doc)
        for prior in docs:
            if prior["candidate"]["id"] == candidate:
                if imaging._digest(prior) != digest:
                    raise access.AccessDenied("cannot replace locked candidate predictions")
                prior_receipt = conn.execute("SELECT digest FROM diagnostic_imaging_collection_receipts WHERE study=? AND candidate=?",(ident,candidate)).fetchone()
                if (prior_receipt["digest"] if prior_receipt else None) != (receipt["digest"] if receipt is not None else None):
                    raise access.AccessDenied("cannot replace locked collection provenance")
                return digest
        seq = _audit(conn, actor, SUBMITTED, ident+":"+candidate+":"+digest)
        _insert(conn,"diagnostic_imaging_submissions",(ident, candidate, _json(doc), digest, actor["user_id"], seq))
        if receipt is not None:
            transport.record(conn,actor,ident,receipt)
        return digest


def _seal_binding(plan, docs):
    # Preview binds exact submissions but does not disclose reference labels
    # or scores. No interim scientific report is released.
    return imaging._digest([plan["digest"], sorted(imaging._digest(d) for d in docs)])


def seal_preview(directory, actor, ident):
    with access.db(directory) as conn:
        _actor(conn, actor, "admin")
        _schema(conn)
        conn.execute("BEGIN")
        _inventory(conn)
        plan, docs, evidence = _get(conn, ident)
        if evidence:
            raise access.AccessDenied("study already sealed")
        return {"approval_digest": _seal_binding(plan, docs),
                "n_submitted": len(docs), "n_expected": len(plan["spec"]["candidates"])}


def seal(directory, actor, ident, approval_digest, *, confirmed=False, allow_incomplete=False):
    if confirmed is not True:
        raise access.AccessDenied("explicit study seal required")
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        _actor(conn, actor, "admin")
        _inventory(conn)
        plan, docs, prior = _get(conn, ident)
        if prior:
            raise access.AccessDenied("study already sealed")
        if _seal_binding(plan, docs) != approval_digest:
            raise access.AccessDenied("study submission inventory changed since preview")
        if len(docs) < len(plan["spec"]["candidates"]) and allow_incomplete is not True:
            raise access.AccessDenied("explicit incomplete-roster seal required")
        evidence = imaging.package(plan, docs)
        seq = _audit(conn, actor, SEALED, ident+":"+evidence["digest"])
        _insert(conn,"diagnostic_imaging_seals",(ident, evidence["digest"], actor["user_id"], seq))
        return evidence["digest"]


def export(directory, actor, ident, expected_digest, *, confirmed=False):
    if confirmed is not True:
        raise access.AccessDenied("explicit restricted evidence export required")
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        _actor(conn, actor, "admin")
        _inventory(conn)
        _, _, evidence = _get(conn, ident)
        if not evidence or evidence["digest"] != expected_digest:
            raise access.AccessDenied("exact sealed evidence digest required")
        _audit(conn, actor, "diagnostic-imaging-private-evidence-exported", ident+":"+expected_digest)
        return evidence
