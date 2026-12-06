"""Prepare the exact ordered input directory for a local rerun review batch.

Each returned item must have an independently retained preparation pin.
This convenience layer assembles the existing batch plan and its numbered
response items without modifying the original journal or accepting notes.
The manifest is published last, and the original native replay remains
mandatory before a proposal is generated.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_integration_gate as gate
from . import issue160_local_rerun_batch as batch
from . import issue160_local_rerun_return as returned
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_batch as ordinary
from . import issue160_private_review_directory as directory

SCHEMA = "issue160-local-rerun-batch-input-directory/1"
CUSTODY = "issue160-local-rerun-batch-input-directory-custody/1"
MANIFEST = "manifest.json"
PLAN = "batch-plan.json"
RESPONSES = "responses"
MAX_MANIFEST_BYTES = 256 * 1024
MAX_PLAN_BYTES = 1024 * 1024
FLAGS = tuple(sorted(set(returned.FLAGS) | set(batch.FLAGS) | {
    "prepared_response_authors_authenticated",
    "native_batch_replayed",
    "directory_safe_to_disclose",
    "directory_encrypted",
}))
LIMITATIONS = (
    "This is a private convenience input directory, not a journal or an import proposal.",
    "All prepared item commitments and their explicit order are operator supplied.",
    "The directory includes private response text and local receipt metadata; it is not encrypted.",
    "The manifest commits exact member bytes and their canonical item digests.",
    "Transport inspection does not reproduce original native source, CI or local execution.",
    "The ordinary local rerun batch still requires original native evidence and independent pins.",
    "No review task, requirement, merge, or deployment is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _pins(values):
    gate.require(isinstance(values, list) and 1 <= len(values) <= ordinary.MAX_RESPONSES,
                 "bounded ordered prepared-response digest roster required")
    result = [gate._digest(value) for value in values]
    gate.require(len(result) == len(set(result)), "duplicate prepared-response digest")
    return result


def _name(index):
    return "response-%03d.json" % index


def _row(name, raw):
    return {"name": name, "size_bytes": len(raw), "sha256": bundle._sha(raw)}


def _manifest(plan, plan_bytes, pins, items, item_bytes):
    p = plan["payload"]
    rows = []
    for index, (pin, item, raw, roster) in enumerate(
            zip(pins, items, item_bytes, p["ordered_local_response_roster"]), 1):
        rows.append({
            **_row(_name(index), raw),
            "prepared_response_sha256": pin,
            "item_sha256": gate.digest(item),
            "roster_entry_sha256": gate.digest(roster),
        })
    same(len(rows), len(p["ordered_local_response_roster"]), "directory response denominator differs")
    result = gate.seal(SCHEMA, {
        "identity": p["identity"],
        "journal_sha256": p["journal_sha256"],
        "changed_test_report_sha256": p["changed_test_report_sha256"],
        "batch_plan_sha256": plan["sha256"],
        "batch_plan_member": _row(PLAN, plan_bytes),
        "ordered_prepared_response_sha256": pins,
        "ordered_response_members": rows,
        "response_count": len(rows),
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_task_count": 0,
        "closed_requirement_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(directory._json(result)) <= MAX_MANIFEST_BYTES, "batch input manifest exceeds byte budget")
    return result


def build(journal, journal_pin, report, report_pin, prepared, pins, *, authorized=False):
    gate.require(authorized is True, "explicit private batch directory authorization required")
    pins = _pins(pins)
    gate.require(isinstance(prepared, list) and len(prepared) == len(pins),
                 "exact prepared-response document roster required")
    batch._report_header(report, report_pin, journal, journal_pin)
    items, rows, raw_items = [], [], []
    total = 0
    for value, pin in zip(prepared, pins):
        item, row = returned.project_parts(value, pin, authorized=True)
        p = value["payload"]
        same(p["journal_sha256"], journal_pin, "prepared response belongs to another journal")
        same(p["changed_test_report_sha256"], report_pin, "prepared response belongs to another changed-test report")
        same(p["identity"], report["payload"]["identity"], "prepared response identity differs")
        raw = directory._json(item)
        gate.require(len(raw) <= batch.MAX_ITEM_BYTES, "batch directory item exceeds byte budget")
        total += len(raw)
        gate.require(total <= batch.MAX_INPUT_BYTES, "batch directory aggregate byte budget exceeded")
        items.append(item)
        rows.append(row)
        raw_items.append(raw)
    plan = batch.freeze(journal, journal_pin, report, report_pin, rows, authorized=True)
    plan_bytes = directory._json(plan)
    gate.require(len(plan_bytes) <= MAX_PLAN_BYTES, "batch directory plan exceeds byte budget")
    manifest = _manifest(plan, plan_bytes, pins, items, raw_items)
    return manifest, plan, items


def _header(value, pin):
    p = gate.open_envelope(value, SCHEMA, pin)
    gate.fields(p, ("identity", "journal_sha256", "changed_test_report_sha256", "batch_plan_sha256",
                    "batch_plan_member", "ordered_prepared_response_sha256", "ordered_response_members",
                    "response_count", "private_custody_required", "independent_review_required",
                    "closed_task_count", "closed_requirement_count", *FLAGS, "limitations"))
    gate.require(p["private_custody_required"] is True and p["independent_review_required"] is True
                 and type(p["closed_task_count"]) is int and p["closed_task_count"] == 0
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0
                 and all(p[key] is False for key in FLAGS), "batch input directory claims unestablished authority")
    same(p["limitations"], list(LIMITATIONS), "batch input directory limitations differ")
    for key in ("journal_sha256", "changed_test_report_sha256", "batch_plan_sha256"):
        gate._digest(p[key])
    pins = _pins(p["ordered_prepared_response_sha256"])
    rows = p["ordered_response_members"]
    gate.require(isinstance(rows, list) and len(rows) == len(pins), "directory response roster differs")
    same(len(rows), p["response_count"], "directory response denominator differs")
    plan = p["batch_plan_member"]
    gate.fields(plan, ("name", "size_bytes", "sha256"))
    same(plan["name"], PLAN, "directory plan member differs")
    gate.require(type(plan["size_bytes"]) is int and 0 < plan["size_bytes"] <= MAX_PLAN_BYTES,
                 "directory plan size differs")
    gate._digest(plan["sha256"])
    total = 0
    for index, (row, prepared_pin) in enumerate(zip(rows, pins), 1):
        gate.fields(row, ("name", "size_bytes", "sha256", "prepared_response_sha256",
                          "item_sha256", "roster_entry_sha256"))
        same(row["name"], _name(index), "directory response member order differs")
        same(row["prepared_response_sha256"], prepared_pin, "directory prepared-response pin differs")
        gate.require(type(row["size_bytes"]) is int and 0 < row["size_bytes"] <= batch.MAX_ITEM_BYTES,
                     "directory response size differs")
        total += row["size_bytes"]
        gate.require(total <= batch.MAX_INPUT_BYTES, "batch directory aggregate byte budget exceeded")
        for key in ("sha256", "item_sha256", "roster_entry_sha256"):
            gate._digest(row[key])
    return p


def _member(path, row):
    raw = bundle._read_regular(path, row["size_bytes"])
    same(len(raw), row["size_bytes"], "batch directory member size differs")
    same(bundle._sha(raw), row["sha256"], "batch directory member byte digest differs")
    doc = bundle._json(raw)
    gate.require(raw == directory._json(doc), "noncanonical batch directory JSON bytes")
    return doc


def read(root, pin, *, authorized=False):
    gate.require(authorized is True, "explicit private batch directory authorization required")
    root = Path(root)
    root_names = (MANIFEST, PLAN, RESPONSES)
    entries, root_before = batch._capture_members(root, root_names,
                                                 label="batch input", regular=False)
    gate.require(entries[RESPONSES].is_dir(), "unsupported batch input directory member")
    raw_manifest = bundle._read_regular(entries[MANIFEST], MAX_MANIFEST_BYTES)
    manifest = bundle._json(raw_manifest)
    p = _header(manifest, pin)
    gate.require(raw_manifest == directory._json(manifest), "noncanonical batch input manifest bytes")
    plan = _member(entries[PLAN], p["batch_plan_member"])
    q = gate.open_envelope(plan, batch.PLAN, p["batch_plan_sha256"])
    for key in ("identity", "journal_sha256", "changed_test_report_sha256"):
        same(q[key], p[key], "batch input plan scope differs")
    roster = batch._roster(q["ordered_local_response_roster"])
    same(len(roster), p["response_count"], "batch input plan response count differs")
    responses = entries[RESPONSES]
    response_names = [_name(index) for index in range(1, len(roster) + 1)]
    actual, response_before = batch._capture_members(responses, response_names,
                                                    label="batch input response")
    items, raws = [], []
    for row, declared in zip(p["ordered_response_members"], roster):
        entry = actual[row["name"]]
        gate.require(not entry.is_symlink() and entry.is_file(), "unsupported batch input response member")
        item = _member(entry, row)
        gate.fields(item, batch.ITEM_FIELDS)
        same(gate.digest(item), row["item_sha256"], "batch input item canonical digest differs")
        same(gate.digest(declared), row["roster_entry_sha256"], "batch input roster digest differs")
        for key, field in zip(batch.ITEM_FIELDS[:-1], batch.PIN_FIELDS[:-1]):
            same(item[key]["sha256"], declared[field], "batch input item pin roster differs")
        same(gate.digest(item["response_input"]), declared["response_input_sha256"],
             "batch input explicit response digest differs")
        batch._retained_item(declared, item, journal_pin=p["journal_sha256"],
                             report_pin=p["changed_test_report_sha256"], identity=p["identity"],
                             tree_pin=q["candidate_tree_sha256"])
        items.append(item)
        raws.append(directory._json(item))
    # Rebuild the exact manifest after retained envelope and response
    # consistency checks. Native batch preflight and replay remain required.
    rebuilt = _manifest(plan, directory._json(plan), p["ordered_prepared_response_sha256"], items, raws)
    same(rebuilt, manifest, "batch input directory manifest does not reproduce")
    batch._confirm_members(responses, response_names, response_before,
                           label="batch input response")
    batch._confirm_members(root, root_names, root_before,
                           label="batch input", regular=False)
    return manifest, plan, items


def publish(root, *inputs, protected=(), authorized=False):
    gate.require(authorized is True, "explicit private batch directory authorization required")
    target = directory._location(root, *protected)
    manifest, plan, items = build(*inputs, authorized=True)
    target.mkdir(mode=0o700)
    created = []
    try:
        response_dir = target / RESPONSES
        response_dir.mkdir(mode=0o700)
        for index, item in enumerate(items, 1):
            path = response_dir / _name(index)
            gate.write_json(path, item)
            created.append(path)
        path = target / PLAN
        gate.write_json(path, plan)
        created.append(path)
        # Publish manifest last. An incomplete directory is never a
        # complete, independently verifiable batch input package.
        path = target / MANIFEST
        gate.write_json(path, manifest)
        created.append(path)
        same(read(target, manifest["sha256"], authorized=True), (manifest, plan, items),
             "published batch input directory differs")
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        for path in reversed(created):
            try:
                path.unlink()
            except OSError:
                pass
        for path in (target / RESPONSES, target):
            try:
                path.rmdir()
            except OSError:
                pass
        raise
    return manifest


def inspect_custody(root, pin, *, authorized=False):
    manifest, plan, items = read(root, pin, authorized=authorized)
    p = manifest["payload"]
    return gate.seal(CUSTODY, {
        "manifest_sha256": pin,
        "identity": p["identity"],
        "batch_plan_sha256": plan["sha256"],
        "journal_sha256": p["journal_sha256"],
        "changed_test_report_sha256": p["changed_test_report_sha256"],
        "ordered_prepared_response_sha256": p["ordered_prepared_response_sha256"],
        "response_count": len(items),
        "exact_retained_bytes_match_manifest": True,
        "canonical_item_roster_commitments_checked": True,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_task_count": 0,
        "closed_requirement_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })


def verify(root, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private batch directory authorization required")
    actual = read(root, pin, authorized=True)
    expected = build(*inputs, authorized=True)
    same(actual, expected, "batch input directory does not reproduce")
    return actual[0]


def _prepared(root, pins):
    pins = _pins(pins)
    names = ["prepared-%03d.json" % index for index in range(1, len(pins) + 1)]
    found, before = batch._capture_members(root, names, label="prepared response")
    gate._preflight_directory_bytes(before, dict.fromkeys(names, batch.MAX_ITEM_BYTES + MAX_PLAN_BYTES),
                                    batch.MAX_INPUT_BYTES + MAX_PLAN_BYTES)
    result, total = [], 0
    for name in names:
        entry = found[name]
        gate.require(not entry.is_symlink() and entry.is_file(), "unsupported prepared response member")
        remaining = batch.MAX_INPUT_BYTES + MAX_PLAN_BYTES - total
        gate.require(remaining > 0, "prepared response input budget exceeded")
        raw = bundle._read_regular(entry, min(batch.MAX_ITEM_BYTES + MAX_PLAN_BYTES, remaining))
        total += len(raw)
        gate.require(total <= batch.MAX_INPUT_BYTES + MAX_PLAN_BYTES, "prepared response input budget exceeded")
        result.append(bundle._json(raw))
    batch._confirm_members(root, names, before, label="prepared response")
    return result


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("publish", "inspect-custody", "verify"):
        cmd = sub.add_parser(action)
        cmd.add_argument("--directory", required=True)
        cmd.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action != "publish":
            cmd.add_argument("--manifest-sha256", required=True)
            cmd.add_argument("--output", required=True)
        if action != "inspect-custody":
            for key in ("journal", "journal-sha256", "changed-test-report", "changed-test-report-sha256",
                        "prepared", "prepared-pins"):
                cmd.add_argument("--" + key, required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        auth = a.confirm_private_custody
        if a.action == "inspect-custody":
            out = bundle._target(a.output, a.directory)
            result = inspect_custody(a.directory, a.manifest_sha256, authorized=auth)
        else:
            pins = gate.read_json(a.prepared_pins)
            items = _prepared(a.prepared, pins)
            inputs = (gate.read_json(a.journal), a.journal_sha256,
                      gate.read_json(a.changed_test_report), a.changed_test_report_sha256, items, pins)
            if a.action == "publish":
                result = publish(a.directory, *inputs, protected=(a.prepared,), authorized=auth)
                print(result["sha256"])
                print(result["payload"]["batch_plan_sha256"])
                return 0
            out = bundle._target(a.output, a.directory, a.prepared)
            result = verify(a.directory, a.manifest_sha256, *inputs, authorized=auth)
        gate.write_json(out, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private local batch input directory unavailable; no review conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
