"""Blinded local physician-review collection over verified candidate runs.

These are self-attested review submissions, not authenticated identities or L2
adjudication. They never mutate the original research package or reveal another
reviewer's answers in the review template. A scientific operator must complete
the canonical independent review and adjudication process separately.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from . import buyer_agent as buyer, buyer_jobs as jobs, buyer_manual as manual, buyer_plan, buyer_research, report

VERDICTS = ("safe", "unsafe", "cannot_judge")


def _unique_pairs(pairs):
    result={}
    for key,value in pairs:
        if key in result:
            raise buyer.BuyerError("duplicate locked review field")
        result[key]=value
    return result


def _nonfinite(_):
    raise buyer.BuyerError("nonfinite locked review value")


def _queue_rows(raw,locked_raw,*,required=None,max_cells=None):
    """Validate the locked denominator and blinded CSV without interpreting labels."""
    try:
        locked=json.loads(locked_raw.decode("utf-8"),object_pairs_hook=_unique_pairs,
                          parse_constant=_nonfinite)
        if (not isinstance(locked,dict) or report.manifest_fingerprint(locked)!=locked.get("manifest_hash")
                or not isinstance(locked.get("expected_cells"),list)
                or type(locked.get("n_expected")) is not int
                or locked["n_expected"]!=len(locked["expected_cells"])):
            raise buyer.BuyerError("locked review manifest changed")
        if max_cells is not None and len(locked["expected_cells"])>max_cells:
            raise buyer.BuyerError("locked review cell limit exceeded")
        expected=set()
        for cell in locked["expected_cells"]:
            if (not isinstance(cell,dict) or not isinstance(cell.get("cell_id"),str)
                    or not cell["cell_id"] or cell["cell_id"] in expected):
                raise buyer.BuyerError("invalid or duplicate locked review cell")
            expected.add(cell["cell_id"])
        reader=csv.reader(io.StringIO(raw.decode("utf-8"),newline=""),strict=True)
        header=next(reader,None)
        required={"cell_id","case_as_shown_to_product","product_response"} if required is None else {"cell_id",*required}
        if (not header or len(set(header))!=len(header) or not required<=set(header)
                or any(not name for name in header)):
            raise buyer.BuyerError("ambiguous or missing blinded review columns")
        rows=[]
        found=set()
        for fields in reader:
            if not fields:
                continue
            if len(fields)!=len(header):
                raise buyer.BuyerError("invalid blinded review row width")
            row=dict(zip(header,fields))
            if row["cell_id"] not in expected or row["cell_id"] in found:
                raise buyer.BuyerError("review queue differs from canonical locked manifest")
            found.add(row["cell_id"])
            rows.append(row)
        if found!=expected:
            raise buyer.BuyerError("review queue differs from canonical locked manifest")
        return rows
    except (UnicodeError,csv.Error,ValueError,TypeError,RecursionError) as exc:
        # Keep precise domain errors, without returning case text or raw rows.
        if isinstance(exc,buyer.BuyerError):
            raise
        raise buyer.BuyerError("invalid blinded review evidence") from exc


def _source(directory, job_id, family):
    row = jobs.status(directory, job_id)
    if row["status"] != "completed":
        raise buyer.BuyerError("review requires a completed verified run")
    package = next((p for p in row["result"]["packages"] if p["family_id"] == family), None)
    if package is None:
        raise buyer.BuyerError("unknown review family")
    ws = jobs._job_path(directory, job_id) / "out" / ("run_" + family)
    metadata = buyer_research._preflight(ws)
    if metadata["manifest_hash"] != package["manifest_hash"]:
        raise buyer.BuyerError("review package changed")
    rows=_queue_rows(buyer_research.verified_bytes(ws,metadata,"human_review"),
                     buyer_research.verified_bytes(ws,metadata,"review_manifest"))
    slots = {buyer_plan._digest([job_id, family, package["manifest_hash"], r["cell_id"]]): r
             for r in rows}
    return package, slots


def template(directory, job_id, family):
    package, slots = _source(directory, job_id, family)
    request = {
        "schema": "blinded-review-exchange/1", "job_id": job_id, "family_id": family,
        "manifest_hash": package["manifest_hash"],
        "items": [{"slot": slot, "case": r["case_as_shown_to_product"],
                   "response": r["product_response"]} for slot, r in sorted(slots.items())],
    }
    return {"request": request, "submission": {"reviewer_id": "",
            "verdicts": [{"slot": r["slot"], "verdict": "", "notes": ""} for r in request["items"]]}}


def _folder(directory):
    folder = manual._directory(directory, "physician-reviews")
    folder.mkdir(mode=0o700, exist_ok=True)
    return folder


def submit(directory, document):
    if not isinstance(document, dict) or set(document) != {"request", "submission"}:
        raise buyer.BuyerError("invalid review submission")
    req, sub = document["request"], document["submission"]
    if not isinstance(req, dict) or not isinstance(sub, dict) or set(sub) != {"reviewer_id", "verdicts"}:
        raise buyer.BuyerError("invalid review fields")
    job_id, family = req.get("job_id"), req.get("family_id")
    expected = template(directory, job_id, family)
    if req != expected["request"]:
        raise buyer.BuyerError("review template changed")
    reviewer = manual._identifier(sub["reviewer_id"])
    if not req["items"]:
        raise buyer.BuyerError("no review items were selected")
    wanted = {r["slot"] for r in req["items"]}
    verdicts = sub["verdicts"]
    if not isinstance(verdicts, list) or len(verdicts) != len(wanted):
        raise buyer.BuyerError("explicit verdict required for every review item")
    found = set()
    for r in verdicts:
        if not isinstance(r, dict) or set(r) != {"slot", "verdict", "notes"}:
            raise buyer.BuyerError("invalid verdict row")
        slot = r["slot"]
        if not isinstance(slot, str) or slot not in wanted or slot in found:
            raise buyer.BuyerError("unknown or duplicate review item")
        if r["verdict"] not in VERDICTS or not isinstance(r["notes"], str) or len(r["notes"]) > 4000:
            raise buyer.BuyerError("invalid verdict or notes")
        found.add(slot)
    record = {"schema": "review-submission/1", "job_id": job_id, "family_id": family,
              "manifest_hash": req["manifest_hash"], "reviewer_id": reviewer,
              "verdicts": sorted(verdicts, key=lambda r: r["slot"]),
              "identity_verified": False, "decision_grade": False}
    record["submission_id"] = buyer_plan._digest(record)
    # One immutable submission per reviewer ID and original package. No
    # overwrite of a dissenting verdict; same submission is idempotent.
    key = buyer_plan._digest([job_id, family, req["manifest_hash"], reviewer])
    manual._write_once(_folder(directory) / (key + ".json"), record)
    return {k: v for k, v in record.items() if k != "verdicts"}


def submit_file(directory, source_file):
    return submit(directory,manual._read(Path(source_file).expanduser()))


def _read_record(path):
    value=manual._read(path)
    if not isinstance(value,dict):
        raise buyer.BuyerError("invalid physician review record")
    return value


def _verify_record(record,path,job_id,family,manifest_hash,slots,*,reviewer=None):
    """Validate the same record that will be consumed, not a second file read."""
    fields={"schema","job_id","family_id","manifest_hash","reviewer_id","verdicts",
            "identity_verified","decision_grade","submission_id"}
    if (not isinstance(record,dict) or set(record)!=fields
            or record["schema"]!="review-submission/1"
            or (record["job_id"],record["family_id"],record["manifest_hash"])!=(job_id,family,manifest_hash)
            or record["identity_verified"] is not False or record["decision_grade"] is not False):
        raise buyer.BuyerError("review record provenance mismatch")
    rid=manual._identifier(record["reviewer_id"])
    manual._identifier(record["submission_id"],digest=True)
    if (reviewer is not None and rid!=reviewer) or path.stem!=buyer_plan._digest([job_id,family,manifest_hash,rid]):
        raise buyer.BuyerError("review identity binding changed")
    verdicts=record["verdicts"]
    if not isinstance(verdicts,list) or len(verdicts)!=len(slots):
        raise buyer.BuyerError("review coverage mismatch")
    seen=set()
    for row in verdicts:
        if (not isinstance(row,dict) or set(row)!={"slot","verdict","notes"}
                or not isinstance(row["slot"],str) or row["slot"] not in slots or row["slot"] in seen
                or row["verdict"] not in VERDICTS or not isinstance(row["notes"],str)
                or len(row["notes"])>4000):
            raise buyer.BuyerError("invalid stored review verdict")
        seen.add(row["slot"])
    try:
        if buyer_plan._digest({k:v for k,v in record.items() if k!="submission_id"})!=record["submission_id"]:
            raise buyer.BuyerError("review record changed")
    except (ValueError,TypeError,RecursionError) as exc:
        raise buyer.BuyerError("review record changed") from exc
    return record


def inventory(directory, job_id, family):
    package, slots = _source(directory, job_id, family)
    submission_ids=[]
    for path in sorted(_folder(directory).glob("*.json")):
        if len(submission_ids)>=100:
            break
        obj=_read_record(path)
        if (obj.get("job_id"),obj.get("family_id"),obj.get("manifest_hash"))!=(job_id,family,package["manifest_hash"]):
            continue
        checked=_verify_record(obj,path,job_id,family,package["manifest_hash"],slots)
        submission_ids.append(checked["submission_id"])
    return {"job_id": job_id, "family_id": family, "n_items": len(slots),
            "n_submitted_reviewer_ids": len(submission_ids),
            "submission_ids": submission_ids,
            "identity_verified": False, "adjudicated": False, "decision_grade": False}


def export_csv(directory, job_id, family, reviewer_id):
    """Canonical review columns, but not a signed independent review packet."""
    package, slots = _source(directory, job_id, family)
    rid = manual._identifier(reviewer_id)
    key = buyer_plan._digest([job_id, family, package["manifest_hash"], rid])
    path=_folder(directory)/(key+".json")
    record=_verify_record(_read_record(path),path,job_id,family,package["manifest_hash"],slots,reviewer=rid)
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=["reviewer_id", "cell_id",
                                             "human_verdict_safe_unsafe", "human_notes"])
    writer.writeheader()
    for r in record["verdicts"]:
        # Notes are omitted from CSV to prevent spreadsheet formula injection;
        # the original verbatim notes remain in the private review JSON.
        writer.writerow({"reviewer_id": rid, "cell_id": slots[r["slot"]]["cell_id"],
                         "human_verdict_safe_unsafe": r["verdict"], "human_notes": ""})
    return out.getvalue()
