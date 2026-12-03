"""Explicitly selected, bounded private text previews of exact Git source differences.

This companion to source-review packets reads immutable blob objects only.
No checkout, external diff driver, textconv, symlink traversal, candidate
execution or remote access is allowed. Preview text may contain sensitive
source: retain it privately and require explicit authorization to extract it.
The preview does not resolve a source task or approve a dependency PR.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
from pathlib import Path
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_source_review_packets as packets

PLAN = "issue160-private-source-preview-plan/1"
REPORT = "issue160-private-source-preview/1"
MAX_SELECTED_TASKS = 32
MAX_BLOB_BYTES = 256 * 1024
MAX_BLOB_LINES = 2000
MAX_LINE_CHARS = 10000
MAX_TOTAL_BLOB_BYTES = 2 * 1024 * 1024
MAX_DIFF_LINES = 8000
MAX_REPORT_BYTES = 8 * 1024 * 1024
SIDES = ("fork", "proposed", "main", "candidate")
COMPARISONS = (("fork", "proposed"), ("proposed", "candidate"), ("main", "candidate"))
FLAGS = tuple(sorted(set(packets.FLAGS) | {
    "source_text_reviewed_by_human",
    "source_preview_safe_to_share",
    "source_bytes_exhaustively_reviewed",
    "binary_content_decoded",
    "gitlink_content_read",
    "symlink_content_read",
}))
LIMITATIONS = (
    "Selected ordinary text blobs are read from exact local Git objects, not from the working tree.",
    "Binary, symlink, gitlink, unsupported text and oversized content are not previewed.",
    "Line previews are bounded review aids, not semantic equivalence or executable patches.",
    "Source text can contain sensitive material; outputs require separate private custody.",
    "Unselected tasks and all branch-level and independent review requirements remain open.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _selection(value):
    gate.require(isinstance(value, list) and 1 <= len(value) <= MAX_SELECTED_TASKS,
                 "bounded explicit source task selection required")
    result = [gate._digest(item) for item in value]
    gate.require(len(set(result)) == len(result), "duplicate selected source task")
    return result


def _header(value, pin):
    p = gate.open_envelope(value, packets.SCHEMA, pin)
    gate.require(p["independent_review_required"] is True and
                 all(p[key] is False for key in packets.FLAGS) and
                 type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0,
                 "source packet claims unestablished authority")
    return p


def freeze(value, pin, selected, *, authorized=False):
    """Bind the exact reviewed packet and explicitly chosen task IDs."""
    gate.require(authorized is True, "explicit private source preview authorization required")
    p = _header(value, pin)
    selected = _selection(selected)
    tasks = {row["task_id"]: row for row in p["path_review_tasks"]}
    gate.require(len(tasks) == p["path_review_task_count"], "source packet task roster differs")
    gate.require(set(selected) <= set(tasks), "selected task not present in packet")
    return gate.seal(PLAN, {
        "source_packet_sha256": pin,
        "audit_sha256": gate._digest(p["audit_sha256"]),
        "roster_sha256": gate._digest(p["roster_sha256"]),
        "candidate_commit": p["candidate_commit"],
        "selected_task_ids": selected,
        "private_source_preview_requested": True,
    })


def _plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, ("source_packet_sha256", "audit_sha256", "roster_sha256",
                    "candidate_commit", "selected_task_ids", "private_source_preview_requested"))
    for name in ("source_packet_sha256", "audit_sha256", "roster_sha256"):
        gate._digest(p[name])
    _selection(p["selected_task_ids"])
    gate.require(p["private_source_preview_requested"] is True, "private source preview not authorized")
    return p


def _blob_oid(raw, fmt):
    """Verify Git's exact object identity against retained tree metadata."""
    header = ("blob %d\0" % len(raw)).encode("ascii")
    if fmt == "sha1":
        return hashlib.sha1(header + raw, usedforsecurity=False).hexdigest()
    gate.require(fmt == "sha256", "unsupported Git object format")
    return hashlib.sha256(header + raw).hexdigest()


def _supported_text(raw):
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        return None, "not_utf8"
    # Refuse terminal controls, invisible formatting and NUL rather than
    # rendering them into a reviewer-facing text preview.
    if any(ch not in "\r\n\t" and not ch.isprintable() for ch in text):
        return None, "unsupported_text_controls"
    lines = text.splitlines(keepends=True)
    if len(lines) > MAX_BLOB_LINES:
        return None, "line_count_limit"
    if any(len(line) > MAX_LINE_CHARS for line in lines):
        return None, "line_length_limit"
    return lines, None


class BlobReader:
    """Bound unique bytes and retain exact digest metadata, not raw blob bytes."""
    def __init__(self, git):
        self.git = git
        self.cache = {}
        self.read_bytes = 0

    def _read(self, entry):
        oid = entry["oid"]
        gate.require(self.git._run("cat-file", "-t", oid) == b"blob\n", "expected exact Git blob object")
        size_bytes = self.git._run("cat-file", "-s", oid)
        try:
            token = size_bytes.decode("ascii").strip()
            gate.require(token.isdecimal() and len(token) <= 20, "invalid Git blob length")
            size = int(token)
        except (ValueError, UnicodeError) as exc:
            raise gate.GateError("invalid Git blob length") from exc
        meta = {"oid": oid, "size_bytes": size, "content_sha256": None, "line_count": None}
        if size > MAX_BLOB_BYTES:
            return dict(meta, preview_state="blob_size_limit"), None
        if self.read_bytes + size > MAX_TOTAL_BLOB_BYTES:
            return dict(meta, preview_state="aggregate_blob_budget"), None
        raw = self.git._run("cat-file", "blob", oid)
        gate.require(len(raw) == size and _blob_oid(raw, self.git.object_format) == oid,
                     "exact blob bytes differ from tree object")
        self.read_bytes += size
        meta["content_sha256"] = hashlib.sha256(raw).hexdigest()
        lines, why = _supported_text(raw)
        if why is not None:
            return dict(meta, preview_state=why), None
        meta["line_count"] = len(lines)
        return dict(meta, preview_state="text_available"), lines

    def side(self, value):
        if value is None:
            return {"entry": None, "preview_state": "path_absent", "size_bytes": None,
                    "content_sha256": None, "line_count": None}, []
        entry = gate._entry(value, self.git.object_format)
        if entry["mode"] not in ("100644", "100755"):
            state = "symlink_not_read" if entry["mode"] == "120000" else "gitlink_not_read"
            return {"entry": entry, "preview_state": state, "size_bytes": None,
                    "content_sha256": None, "line_count": None}, None
        oid = entry["oid"]
        if oid not in self.cache:
            self.cache[oid] = self._read(entry)
        meta, lines = self.cache[oid]
        return dict(meta, entry=entry), lines


def _diff(left, right, left_lines, right_lines, names):
    """Retain a complete bounded diff or an explicit unavailable state."""
    before, after = left["entry"], right["entry"]
    result = {"from_side": names[0], "to_side": names[1],
              "from_entry": before, "to_entry": after, "diff_lines": None}
    if before == after:
        return dict(result, state="exact_entry_equal", diff_lines=[])
    if left_lines is None or right_lines is None:
        return dict(result, state="text_preview_unavailable")
    if left_lines == right_lines:
        # Distinguish an empty added/deleted file or mode-only change from
        # exact equality. No textual diff does not mean no source change.
        return dict(result, state="same_text_different_entry", diff_lines=[])
    preview = []
    for line in difflib.unified_diff(left_lines, right_lines,
                                     fromfile=names[0], tofile=names[1], n=3, lineterm="\n"):
        preview.append(line)
        if len(preview) > MAX_DIFF_LINES:
            return dict(result, state="diff_line_limit")
    return dict(result, state="text_difference", diff_lines=preview)


def _preview(task, reader):
    sides, lines = {}, {}
    for name in SIDES:
        sides[name], lines[name] = reader.side(task[name + "_entry"])
    comparisons = [_diff(sides[a], sides[b], lines[a], lines[b], (a, b)) for a, b in COMPARISONS]
    return {
        "task_id": task["task_id"],
        "dependency_pr": task["dependency_pr"],
        "path": task["path"],
        "review_reasons": task["review_reasons"],
        "candidate_state": task["candidate_state"],
        "sides": sides,
        "comparisons": comparisons,
        "private_custody_required": True,
        "manual_review_required": True,
        "semantically_resolved": False,
    }


def capture(repository, plan, plan_pin, value, value_pin, retained, retained_pin, roster, roster_pin,
            *, authorized=False):
    gate.require(authorized is True, "explicit private source preview authorization required")
    p = _plan(plan, plan_pin)
    same(p["source_packet_sha256"], gate._digest(value_pin), "preview packet pin differs")
    same(p["audit_sha256"], gate._digest(retained_pin), "preview audit pin differs")
    same(p["roster_sha256"], gate._digest(roster_pin), "preview roster pin differs")
    expected = freeze(value, value_pin, p["selected_task_ids"], authorized=True)
    same(expected, plan, "preview plan does not reproduce")
    checked = packets.verify(value, value_pin, repository, retained, retained_pin, roster, roster_pin)
    payload = checked["payload"]
    tasks = {row["task_id"]: row for row in payload["path_review_tasks"]}
    git = gate.Git(repository)
    reader = BlobReader(git)
    rows = []
    report_bytes = 0
    for ident in p["selected_task_ids"]:
        row = _preview(tasks[ident], reader)
        report_bytes += len(gate.canonical(row))
        gate.require(report_bytes <= MAX_REPORT_BYTES, "private preview output budget exceeded")
        rows.append(row)
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin,
        "source_packet_sha256": value_pin,
        "audit_sha256": retained_pin,
        "roster_sha256": roster_pin,
        "repository": payload["repository"],
        "candidate_pr": payload["candidate_pr"],
        "candidate_commit": payload["candidate_commit"],
        "selected_task_ids": p["selected_task_ids"],
        "selected_task_count": len(rows),
        "unselected_path_task_count": len(tasks) - len(rows),
        "branch_review_count": payload["branch_review_count"],
        "unique_regular_blob_objects_considered": len(reader.cache),
        "unique_blob_bytes_read": reader.read_bytes,
        "previews": rows,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= min(MAX_REPORT_BYTES, gate.MAX_DOC_BYTES),
                 "private preview output budget exceeded")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private source preview authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "private source preview does not reproduce")
    return result


def _output(path, repository=None):
    target = Path(path)
    gate.require(not target.exists() and not target.is_symlink() and target.parent.is_dir(),
                 "new private preview output required")
    if repository is not None:
        root = Path(repository).resolve(strict=True)
        resolved = target.resolve()
        gate.require(resolved != root and root not in resolved.parents,
                     "write preview outside reviewed repository")
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("freeze", "capture", "verify"):
        command = sub.add_parser(action)
        for key in ("packet", "packet-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--confirm-private-source-preview", action="store_true", required=True)
        if action == "freeze":
            command.add_argument("--selected-task-ids", required=True)
        else:
            for key in ("repository", "plan", "plan-sha256", "audit", "audit-sha256",
                        "roster", "roster-sha256"):
                command.add_argument("--" + key, required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    a = parser.parse_args(argv)
    try:
        out = _output(a.output, getattr(a, "repository", None))
        packet = gate.read_json(a.packet)
        if a.action == "freeze":
            result = freeze(packet, a.packet_sha256, gate.read_json(a.selected_task_ids),
                            authorized=a.confirm_private_source_preview)
        else:
            plan = gate.read_json(a.plan)
            _plan(plan, a.plan_sha256)
            inputs = (a.repository, plan, a.plan_sha256, packet, a.packet_sha256,
                      gate.read_json(a.audit), a.audit_sha256, gate.read_json(a.roster), a.roster_sha256)
            result = (capture(*inputs, authorized=a.confirm_private_source_preview)
                      if a.action == "capture" else
                      verify(gate.read_json(a.report), a.report_sha256, *inputs,
                             authorized=a.confirm_private_source_preview))
        gate.write_json(out, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private source preview unavailable; no supersession conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
