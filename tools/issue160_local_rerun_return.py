"""Return one explicit local test review response to the original sender.

The recipient must have both independently obtained original transport
pins. A returned document binds the explicit response input to the
ordinary canonical handoff response. The sender must retain independent
return and original transport pins. Returned notes are private, not
encrypted, and are not an accepted journal suffix.

The batch item projection is a preparation operation. It does not
replay native evidence or authenticate a reviewer. The local rerun
batch or single-response import must reproduce all native evidence
before proposing journal changes.
"""
from __future__ import annotations

import argparse
import sys

from . import issue160_changed_test_rerun_plan as selection
from . import issue160_integration_gate as gate
from . import issue160_local_focused_test_rerun as rerun
from . import issue160_local_rerun_batch as batch
from . import issue160_local_rerun_handoff as supplement
from . import issue160_local_rerun_handoff_package as transport
from . import issue160_local_rerun_inspection as inspect
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_handoff as handoff

SCHEMA = "issue160-local-rerun-returned-response/1"
PREPARED = "issue160-local-rerun-returned-batch-item/1"
MAX_RETURN_BYTES = 4 * 1024 * 1024
FLAGS = tuple(sorted(set(supplement.FLAGS) | {
    "response_author_authenticated",
    "original_native_evidence_replayed",
    "return_accepted",
    "journal_mutated",
    "encryption_provided",
}))
LIMITATIONS = (
    "The returned document contains self-declared private reviewer note text and evidence digest references.",
    "It binds the exact original transport pins, scoped supplement and canonical response.",
    "Independent digests commit retained bytes or canonical documents, not reviewer identity, authorization or truth.",
    "Recipient response sealing and sender-side batch item preparation do not replay original native evidence.",
    "A returned response is not a proposed or accepted journal suffix.",
    "The response is not encrypted. Use approved secure transport and access controls.",
    "The canonical local-rerun import or batch must independently replay all native inputs before proposing notes.",
    "No review task, requirement, clinical qualification, merge or deployment is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _build(raw, manifest_pin, package_pin, reviewer, response_input):
    manifest, h, value = transport.open_package(raw, manifest_pin, package_pin, authorized=True)
    response = supplement.seal_response(value, value["sha256"], h, h["sha256"],
                                        reviewer, response_input, authorized=True)
    p = manifest["payload"]
    result = gate.seal(SCHEMA, {
        "original_transport_manifest_sha256": manifest_pin,
        "original_transport_sha256": package_pin,
        "handoff_sha256": h["sha256"],
        "supplement_sha256": value["sha256"],
        "journal_sha256": p["journal_sha256"],
        "inspection_sha256": p["inspection_sha256"],
        "identity": p["identity"],
        "reviewer_label": reviewer,
        "response_input_sha256": gate.digest(response_input),
        "response_input": response_input,
        "response_sha256": response["sha256"],
        "canonical_response": response,
        "observation_count": response["payload"]["observation_count"],
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        "closed_task_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= MAX_RETURN_BYTES,
                 "returned local response exceeds byte budget")
    return result, h, value


def seal(raw, manifest_pin, package_pin, reviewer, response_input, *, authorized=False):
    gate.require(authorized is True, "explicit private returned-response authorization required")
    gate.require(len(gate.canonical(response_input)) <= handoff.MAX_RESPONSE_BYTES,
                 "explicit response input exceeds byte budget")
    return _build(raw, manifest_pin, package_pin, reviewer, response_input)[0]


def _header(returned, pin, manifest_pin, package_pin):
    p = gate.open_envelope(returned, SCHEMA, pin)
    gate.require(len(gate.canonical(returned)) <= MAX_RETURN_BYTES,
                 "returned local response exceeds byte budget")
    gate.fields(p, ("original_transport_manifest_sha256", "original_transport_sha256",
                    "handoff_sha256", "supplement_sha256", "journal_sha256",
                    "inspection_sha256", "identity", "reviewer_label", "response_input_sha256",
                    "response_input", "response_sha256", "canonical_response", "observation_count",
                    "private_custody_required", "independent_review_required",
                    "closed_requirement_count", "closed_task_count", *FLAGS, "limitations"))
    same(p["original_transport_manifest_sha256"], gate._digest(manifest_pin),
         "returned response belongs to another transport manifest")
    same(p["original_transport_sha256"], gate._digest(package_pin),
         "returned response belongs to another transport byte commitment")
    for key in ("handoff_sha256", "supplement_sha256", "journal_sha256", "inspection_sha256"):
        gate._digest(p[key])
    gate.require(p["private_custody_required"] is True and p["independent_review_required"] is True
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0
                 and type(p["closed_task_count"]) is int and p["closed_task_count"] == 0
                 and all(p[key] is False for key in FLAGS), "returned response claims unestablished authority")
    same(p["limitations"], list(LIMITATIONS), "returned response limitations differ")
    gate.require(isinstance(p["response_input"], list) and 1 <= len(p["response_input"]) <= handoff.MAX_RESPONSES,
                 "bounded explicit response input required")
    gate.require(len(gate.canonical(p["response_input"])) <= handoff.MAX_RESPONSE_BYTES,
                 "explicit response input exceeds byte budget")
    same(gate.digest(p["response_input"]), p["response_input_sha256"], "returned explicit input digest differs")
    response = gate.open_envelope(p["canonical_response"], handoff.RESPONSE, p["response_sha256"])
    same(response["observation_count"], p["observation_count"], "returned observation denominator differs")
    same(len(p["response_input"]), p["observation_count"], "returned explicit observation denominator differs")
    same(response["reviewer_label"], p["reviewer_label"], "returned reviewer label differs")
    same(response["handoff_sha256"], p["handoff_sha256"], "returned canonical handoff differs")
    same(response["journal_sha256"], p["journal_sha256"], "returned canonical journal differs")
    return p


def _replay(returned, pin, raw, manifest_pin, package_pin):
    p = _header(returned, pin, manifest_pin, package_pin)
    expected, h, value = _build(raw, manifest_pin, package_pin,
                                p["reviewer_label"], p["response_input"])
    same(returned, expected, "returned local response does not reproduce")
    return h, value


def verify(returned, pin, raw, manifest_pin, package_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private returned-response authorization required")
    _replay(returned, pin, raw, manifest_pin, package_pin)
    return returned


def _evidence_links(p, local, local_pin, receipt, receipt_pin, plan, plan_pin):
    l = gate.open_envelope(local, inspect.SCHEMA, local_pin)
    r = gate.open_envelope(receipt, rerun.SCHEMA, receipt_pin)
    q = gate.open_envelope(plan, selection.PLAN, plan_pin)
    for obj in (l, r, q):
        same(obj["identity"], p["identity"], "returned item candidate identity differs")
        same(obj["candidate_tree_sha256"], p["candidate_tree_sha256"], "returned item candidate tree differs")
        same(obj["changed_test_report_sha256"], p["changed_test_report_sha256"],
             "returned item changed-test report differs")
    same(l["local_rerun_sha256"], receipt_pin, "returned item inspection receipt differs")
    same(l["rerun_plan_sha256"], plan_pin, "returned item inspection plan differs")
    same(r["rerun_plan_sha256"], plan_pin, "returned item receipt plan differs")
    for obj, flags in ((l, inspect.FLAGS), (r, rerun.FLAGS), (q, selection.FLAGS)):
        gate.require(all(obj[key] is False for key in flags)
                     and obj["private_custody_required"] is True
                     and obj["independent_review_required"] is True
                     and type(obj["closed_task_count"]) is int and obj["closed_task_count"] == 0
                     and type(obj["closed_requirement_count"]) is int and obj["closed_requirement_count"] == 0,
                     "returned item evidence claims unestablished authority")
    return l, r, q


def prepare_item(returned, pin, raw, manifest_pin, package_pin, local, local_pin,
                 receipt, receipt_pin, plan, plan_pin, *, authorized=False):
    """Prepare a canonical batch item and independently retainable roster entry.

    Only the exact returned response and local evidence commitments are
    checked here. The original source and native report are required by
    the later batch replay; this function does not execute or qualify tests.
    """
    gate.require(authorized is True, "explicit private returned batch item authorization required")
    h, value = _replay(returned, pin, raw, manifest_pin, package_pin)
    p = value["payload"]
    same(p["inspection_sha256"], local_pin, "returned item local inspection differs")
    same(p["local_rerun_sha256"], receipt_pin, "returned item local receipt differs")
    same(p["rerun_plan_sha256"], plan_pin, "returned item rerun plan differs")
    _evidence_links(p, local, local_pin, receipt, receipt_pin, plan, plan_pin)
    payload = returned["payload"]
    item = {
        "handoff": h, "response": payload["canonical_response"], "supplement": value,
        "inspection": local, "receipt": receipt, "rerun_plan": plan,
        "response_input": payload["response_input"],
    }
    batch._size(item)
    row = {field: item[key]["sha256"] for field, key in zip(batch.PIN_FIELDS[:-1], batch.ITEM_FIELDS[:-1])}
    row["response_input_sha256"] = gate.digest(item["response_input"])
    batch._roster([row])
    result = gate.seal(PREPARED, {
        "returned_response_sha256": pin,
        "original_transport_manifest_sha256": manifest_pin,
        "original_transport_sha256": package_pin,
        "journal_sha256": p["journal_sha256"],
        "changed_test_report_sha256": p["changed_test_report_sha256"],
        "identity": p["identity"],
        "item_sha256": gate.digest(item),
        "roster_entry_sha256": gate.digest(row),
        "item": item,
        "roster_entry": row,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_task_count": 0,
        "closed_requirement_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES,
                 "prepared returned batch item exceeds byte budget")
    return result


def verify_item(prepared, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private returned batch item authorization required")
    gate.open_envelope(prepared, PREPARED, pin)
    result = prepare_item(*inputs, authorized=True)
    same(prepared, result, "prepared returned batch item does not reproduce")
    return result


def project_item(prepared, pin, format, *, authorized=False):
    """Extract one exact canonical item or roster entry from a retained preparation.

    This is transport-level preparation only. A later native batch must
    independently verify the declared pin roster and all evidence.
    """
    gate.require(authorized is True, "explicit private returned batch projection authorization required")
    p = gate.open_envelope(prepared, PREPARED, pin)
    gate.fields(p, ("returned_response_sha256", "original_transport_manifest_sha256",
                    "original_transport_sha256", "journal_sha256", "changed_test_report_sha256",
                    "identity", "item_sha256", "roster_entry_sha256", "item", "roster_entry",
                    "private_custody_required", "independent_review_required", "closed_task_count",
                    "closed_requirement_count", *FLAGS, "limitations"))
    gate.require(p["private_custody_required"] is True and p["independent_review_required"] is True
                 and type(p["closed_task_count"]) is int and p["closed_task_count"] == 0
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0
                 and all(p[key] is False for key in FLAGS), "prepared item claims unestablished authority")
    same(p["limitations"], list(LIMITATIONS), "prepared item limitations differ")
    for key in ("returned_response_sha256", "original_transport_manifest_sha256", "original_transport_sha256",
                "journal_sha256", "changed_test_report_sha256"):
        gate._digest(p[key])
    item = p["item"]
    gate.fields(item, batch.ITEM_FIELDS)
    batch._size(item)
    same(gate.digest(item), p["item_sha256"], "prepared item digest differs")
    row = batch._roster([p["roster_entry"]])[0]
    same(gate.digest(row), p["roster_entry_sha256"], "prepared roster digest differs")
    for field, key in zip(batch.PIN_FIELDS[:-1], batch.ITEM_FIELDS[:-1]):
        same(row[field], item[key]["sha256"], "prepared item pin roster differs")
    same(row["response_input_sha256"], gate.digest(item["response_input"]),
         "prepared explicit input differs")
    sp, reviewer, _ = supplement._header(item["supplement"], row["supplement_sha256"],
                                         item["handoff"], row["handoff_sha256"])
    for key in ("inspection_sha256", "local_rerun_sha256", "rerun_plan_sha256"):
        same(sp[key], row[key], "prepared item evidence commitment differs")
    _evidence_links(sp, item["inspection"], row["inspection_sha256"], item["receipt"],
                    row["local_rerun_sha256"], item["rerun_plan"], row["rerun_plan_sha256"])
    gate.open_envelope(item["response"], handoff.RESPONSE, row["response_sha256"])
    expected = supplement.seal_response(item["supplement"], row["supplement_sha256"],
                                         item["handoff"], row["handoff_sha256"], reviewer,
                                         item["response_input"], authorized=True)
    same(expected, item["response"], "prepared response does not reproduce")
    same(sp["journal_sha256"], p["journal_sha256"], "prepared item journal differs")
    same(sp["changed_test_report_sha256"], p["changed_test_report_sha256"], "prepared item report differs")
    same(sp["identity"], p["identity"], "prepared item identity differs")
    gate.require(format in ("item", "roster-entry"), "unsupported returned batch projection")
    return item if format == "item" else row


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("seal", "verify", "prepare-item", "verify-item", "project-item"):
        cmd = sub.add_parser(action)
        cmd.add_argument("--output", required=True)
        cmd.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action != "project-item":
            for key in ("transport", "transport-manifest-sha256", "transport-sha256"):
                cmd.add_argument("--" + key, required=True)
        if action == "seal":
            cmd.add_argument("--reviewer", required=True)
            cmd.add_argument("--response-input", required=True)
        elif action != "project-item":
            cmd.add_argument("--returned", required=True)
            cmd.add_argument("--returned-sha256", required=True)
        if action in ("prepare-item", "verify-item"):
            for key in ("inspection", "inspection-sha256", "receipt", "receipt-sha256",
                        "rerun-plan", "rerun-plan-sha256"):
                cmd.add_argument("--" + key, required=True)
        if action in ("verify-item", "project-item"):
            cmd.add_argument("--prepared", required=True)
            cmd.add_argument("--prepared-sha256", required=True)
        if action == "project-item":
            cmd.add_argument("--format", choices=("item", "roster-entry"), required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        target = bundle._target(a.output)
        auth = a.confirm_private_custody
        if a.action == "project-item":
            result = project_item(gate.read_json(a.prepared), a.prepared_sha256, a.format, authorized=auth)
            pin = gate.digest(result)
        else:
            package = (bundle._read_regular(a.transport, transport.MAX_PACKAGE),
                       a.transport_manifest_sha256, a.transport_sha256)
            if a.action == "seal":
                result = seal(*package, a.reviewer, gate.read_json(a.response_input), authorized=auth)
            else:
                returned = (gate.read_json(a.returned), a.returned_sha256, *package)
                if a.action == "verify":
                    result = verify(*returned, authorized=auth)
                else:
                    inputs = (*returned, gate.read_json(a.inspection), a.inspection_sha256,
                              gate.read_json(a.receipt), a.receipt_sha256,
                              gate.read_json(a.rerun_plan), a.rerun_plan_sha256)
                    result = (prepare_item(*inputs, authorized=auth) if a.action == "prepare-item" else
                              verify_item(gate.read_json(a.prepared), a.prepared_sha256,
                                          *inputs, authorized=auth))
            pin = result["sha256"]
        gate.write_json(target, result)
        print(pin)
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private local rerun response unavailable; no review conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
