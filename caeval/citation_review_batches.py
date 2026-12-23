"""Bounded deterministic batches for canonical citation reviewer packets.

Each batch is a projection of the original role-specific packet. All task
positions are retained; no prioritization or disagreement selection is
performed. A complete set of independently retained batch submissions
reassembles into the original canonical submission format and can be
consumed by the unchanged reference scorer and review custody.

Reviewer identities, dispatch and timestamps remain declared metadata.
A manifest is not a signature, credential, independent blinding proof
or clinical decision.
"""
from __future__ import annotations

from . import citation_applicability as qual

MANIFEST = "citation-review-batch-manifest/1"
BATCH = "citation-review-batch-packet/1"
SUBMISSION = "citation-review-batch-submission/1"
RECEIPT = "citation-review-batch-assembly/1"
MAX_BATCHES = 256
MAX_BATCH_TASKS = 256
MIN_BATCH_BYTES = 4096
MAX_BATCH_BYTES = 16 * 1024 * 1024


def _limits(max_tasks, max_bytes):
    qual.integer(max_tasks, 1, MAX_BATCH_TASKS)
    qual.integer(max_bytes, MIN_BATCH_BYTES, min(MAX_BATCH_BYTES, qual.MAX_JSON))


def _task_key(role, task):
    if role == "coverage":
        return (qual.token(task["segment_id"]),)
    return (qual.token(task["claim_id"]), qual.token(task["source_id"]))


def _projection(payload, packet_pin, start, stop, index):
    return {
        "plan_sha256": payload["plan_sha256"],
        "canonical_packet_sha256": packet_pin,
        "reviewer": payload["reviewer"], "role": payload["role"],
        "scope": payload["scope"], "response_context": payload["response_context"],
        "batch_index": index, "task_start": start, "task_stop": stop,
        "tasks": payload["tasks"][start:stop], "research_only": True,
    }


def _projected_size(payload, packet_pin, start, stop, index, task_sizes,
                    projection=_projection, schema=BATCH):
    """Exact encoded envelope length from independent task encodings.

    The constant hash placeholder has the same encoded length as an actual
    SHA-256 digest. Canonical encoding has no whitespace and task separators
    are exactly one byte. No oversized candidate batch is materialized.
    """
    base = projection(payload, packet_pin, start, start, index)
    base["task_stop"] = stop
    wrapper = {"schema": schema, "payload": base, "sha256": "0"*64}
    return (len(qual.canonical(wrapper)) +
            sum(task_sizes[start:stop]) + max(0, stop-start-1))


def _ranges(payload, packet_pin, max_tasks, max_bytes, projection=_projection, schema=BATCH):
    tasks = payload["tasks"]
    sizes = [len(qual.canonical(row)) for row in tasks]
    prefix = [0]
    for size in sizes:
        prefix.append(prefix[-1] + size)
    # Even an empty original task roster has one explicit empty batch.
    if not tasks:
        size = _projected_size(payload, packet_pin, 0, 0, 0, sizes, projection, schema)
        qual.require(size <= max_bytes, "empty reviewer packet exceeds batch budget")
        return [(0, 0)]
    ranges = []
    start = 0
    while start < len(tasks):
        index = len(ranges)
        qual.require(index < MAX_BATCHES, "review roster exceeds maximum batch count")
        stop = start
        # Encode fixed context once per batch; only integer width, task
        # encodings and comma separators change as the end position grows.
        base = _projected_size(payload,packet_pin,start,start,index,sizes,projection,schema)
        while stop < len(tasks) and stop-start < max_tasks:
            proposed = stop+1
            size = (base + len(str(proposed)) - len(str(start)) +
                    prefix[proposed] - prefix[start] + max(0, proposed-start-1))
            if size > max_bytes:
                break
            stop = proposed
        qual.require(stop>start, "single reviewer task exceeds batch budget")
        ranges.append((start, stop))
        start=stop
    return ranges


def _batch(payload, packet_pin, start, stop, index, max_bytes):
    result = qual.seal(BATCH, _projection(payload,packet_pin,start,stop,index))
    qual.require(len(qual.canonical(result)) <= max_bytes, "review batch exceeds byte budget")
    return result


def freeze(plan, plan_pin, reviewer, max_tasks=64, max_bytes=8*1024*1024):
    """Derive the exact ordered manifest and each bounded packet commitment."""
    _limits(max_tasks,max_bytes)
    payload=qual._packet_payload(plan,plan_pin,reviewer)
    packet_pin=qual._packet_pin(payload)
    ranges=_ranges(payload,packet_pin,max_tasks,max_bytes)
    rows=[]
    for index,(start,stop) in enumerate(ranges):
        batch=_batch(payload,packet_pin,start,stop,index,max_bytes)
        rows.append({
            "batch_index":index,"task_start":start,"task_stop":stop,
            "task_count":stop-start,"packet_sha256":batch["sha256"],
            "encoded_bytes":len(qual.canonical(batch)),
        })
    return qual.seal(MANIFEST,{
        "plan_sha256":plan_pin,"canonical_packet_sha256":packet_pin,
        "reviewer":reviewer,"role":payload["role"],
        "max_tasks_per_batch":max_tasks,"max_encoded_bytes_per_batch":max_bytes,
        "planned_task_count":len(payload["tasks"]),"batches":rows,
        "research_only":True,
    })


def _manifest(plan,plan_pin,manifest,manifest_pin):
    p=qual.open_envelope(manifest,MANIFEST,manifest_pin)
    qual.fields(p,("plan_sha256","canonical_packet_sha256","reviewer","role",
                   "max_tasks_per_batch","max_encoded_bytes_per_batch",
                   "planned_task_count","batches","research_only"))
    rebuilt=freeze(plan,plan_pin,p["reviewer"],p["max_tasks_per_batch"],
                   p["max_encoded_bytes_per_batch"])
    qual.require(qual.canonical(rebuilt)==qual.canonical(manifest),
                 "review batch manifest does not replay")
    return p


def packet(plan,plan_pin,manifest,manifest_pin,index):
    """Return one exact restricted batch, bound to the full packet digest."""
    p=_manifest(plan,plan_pin,manifest,manifest_pin)
    index=qual.integer(index,0,len(p["batches"])-1)
    row=p["batches"][index]
    payload=qual._packet_payload(plan,plan_pin,p["reviewer"])
    out=_batch(payload,p["canonical_packet_sha256"],row["task_start"],row["task_stop"],
               index,p["max_encoded_bytes_per_batch"])
    qual.require(out["sha256"]==row["packet_sha256"],"batch commitment differs")
    return out


def _validate_rows(role,tasks,rows):
    indexed={}
    expected={_task_key(role,t):t for t in tasks}
    validator=qual._coverage_row if role=="coverage" else qual._source_row
    for row in qual.array(rows,MAX_BATCH_TASKS):
        try:
            key=_task_key(role,row)
            qual.require(key in expected and key not in indexed,
                         "unknown or duplicate batch task")
            validator(row,expected[key])
        except (TypeError,KeyError) as exc:
            raise qual.QualificationError("invalid batch review row") from exc
        indexed[key]=row
    qual.require(set(indexed)==set(expected),"batch review does not cover exact task roster")
    return [indexed[key] for key in sorted(indexed)]


def submit(plan,plan_pin,manifest,manifest_pin,index,batch_pin,rows):
    issued=packet(plan,plan_pin,manifest,manifest_pin,index)
    qual.require(qual.digest(batch_pin)==issued["sha256"],"stale or different batch packet")
    p=issued["payload"]
    ordered=_validate_rows(p["role"],p["tasks"],rows)
    return qual.seal(SUBMISSION,{
        "plan_sha256":plan_pin,"manifest_sha256":manifest_pin,
        "canonical_packet_sha256":p["canonical_packet_sha256"],
        "batch_index":index,"batch_packet_sha256":batch_pin,
        "reviewer":p["reviewer"],"role":p["role"],"rows":ordered,
    })


def _collect(plan,plan_pin,manifest,manifest_pin,items):
    """Validate all supplied batch receipts against one replayed manifest.

    Reuse the prevalidated logical packet and manifest while iterating
    rather than replaying every unrelated batch for every submission.
    """
    m=_manifest(plan,plan_pin,manifest,manifest_pin)
    payload=qual._packet_payload(plan,plan_pin,m["reviewer"])
    out={}
    for item in qual.array(items,MAX_BATCHES):
        qual.fields(item,("submission","submission_sha256"))
        receipt=item["submission"]
        value=qual.open_envelope(receipt,SUBMISSION,item["submission_sha256"])
        qual.fields(value,("plan_sha256","manifest_sha256","canonical_packet_sha256",
                           "batch_index","batch_packet_sha256","reviewer","role","rows"))
        index=qual.integer(value["batch_index"],0,len(m["batches"])-1)
        qual.require(index not in out,"duplicate batch submission")
        row=m["batches"][index]
        issued=_batch(payload,m["canonical_packet_sha256"],row["task_start"],row["task_stop"],
                      index,m["max_encoded_bytes_per_batch"])
        qual.require(issued["sha256"]==row["packet_sha256"],"manifest batch pin differs")
        ordered=_validate_rows(m["role"],issued["payload"]["tasks"],value["rows"])
        rebuilt=qual.seal(SUBMISSION,{
            "plan_sha256":plan_pin,"manifest_sha256":manifest_pin,
            "canonical_packet_sha256":m["canonical_packet_sha256"],
            "batch_index":index,"batch_packet_sha256":issued["sha256"],
            "reviewer":m["reviewer"],"role":m["role"],"rows":ordered,
        })
        qual.require(qual.canonical(rebuilt)==qual.canonical(receipt),
                     "batch submission does not replay")
        out[index]=receipt
    return m,out


def assemble(plan,plan_pin,manifest,manifest_pin,items):
    """Assemble complete batches; partial reviewers remain absent in scoring.

    A partial assembly returns an explicit inventory and no canonical
    submission. No partial labels are silently introduced into the original
    two-reader reference model.
    """
    m,indexed=_collect(plan,plan_pin,manifest,manifest_pin,items)
    expected=set(range(len(m["batches"])))
    missing=sorted(expected-set(indexed))
    submission=None
    if not missing:
        rows=[row for i in sorted(indexed) for row in indexed[i]["payload"]["rows"]]
        submission=qual.submit(plan,plan_pin,m["reviewer"],m["canonical_packet_sha256"],rows)
    review=qual.seal(RECEIPT,{
        "plan_sha256":plan_pin,"manifest_sha256":manifest_pin,
        "canonical_packet_sha256":m["canonical_packet_sha256"],
        "reviewer":m["reviewer"],"role":m["role"],
        "planned_batch_count":len(expected),"submitted_batch_count":len(indexed),
        "planned_task_count":m["planned_task_count"],
        "submitted_task_count":sum(len(r["payload"]["rows"]) for r in indexed.values()),
        "batch_submission_sha256s":[indexed[i]["sha256"] for i in sorted(indexed)],
        "missing_batch_indices":missing,"complete_batch_roster":not missing,
        "canonical_submission_sha256":None if submission is None else submission["sha256"],
        "reviewer_identity_authenticated":False,"clinical_validation":False,
        "decision_grade":False,"deployment_authorized":False,
    })
    return {"receipt":review,"submission":submission}


def verify(plan,plan_pin,manifest,manifest_pin,items,receipt,receipt_pin,submission,submission_pin):
    qual.open_envelope(receipt,RECEIPT,receipt_pin)
    rebuilt=assemble(plan,plan_pin,manifest,manifest_pin,items)
    qual.require(qual.canonical(rebuilt["receipt"])==qual.canonical(receipt),
                 "batch assembly receipt does not replay")
    if rebuilt["submission"] is None:
        qual.require(submission is None and submission_pin is None,
                     "partial assembly cannot claim canonical submission")
    else:
        qual.open_envelope(submission,qual.SUBMISSION,submission_pin)
        qual.require(qual.canonical(rebuilt["submission"])==qual.canonical(submission),
                     "canonical assembled submission differs")
    return rebuilt
