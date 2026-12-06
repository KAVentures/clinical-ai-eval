"""Associate a retained pytest JUnit report with exact matrix test anchors.

This is a private offline report parser, not a test runner or CI
attestation. The operator independently pins the report bytes and
declares which exact matrix checkout was tested. The tool can associate
reported outcomes with explicit file attributes, not authenticate the
run, infer a test's purpose, or establish that a requirement passed.
No XML content, testcase names, traceback or captured output is emitted.
"""
from __future__ import annotations

import argparse
import codecs
from collections import Counter, defaultdict
import hashlib
import io
import re
import sys
import xml.etree.ElementTree as ET

from . import issue160_ci_evidence as ci
from . import issue160_integration_gate as gate
from . import issue160_native_capability_matrix as matrix
from . import issue160_native_capability_worklist as worklist
from . import issue160_private_combined_replay as bundle

PLAN = "issue160-retained-pytest-report-plan/1"
REPORT = "issue160-retained-pytest-anchor-observation/1"
MAX_XML_BYTES = 64 * 1024 * 1024
MAX_CASES = 100000
MAX_NODES = 800000
MAX_DEPTH = 12
MAX_IDENTITY_BYTES = 16384
MAX_RETAINED_PATHS = 20000
STATUSES = ("passed", "failed", "error", "skipped")
ASSOCIATIONS = ("selected_test_path", "other_test_path", "unavailable_selected_test_path",
                "missing_file_attribute", "unsupported_file_attribute")
FLAGS = tuple(sorted(set(matrix.FLAGS) | {
    "report_author_authenticated",
    "reported_checkout_association_authenticated",
    "test_execution_independently_reproduced",
    "provider_ci_artifact_authenticated",
    "selected_test_suite_complete",
    "per_requirement_test_success_established",
    "clinical_qualification_established",
}))
LIMITATIONS = (
    "The independently retained byte digest commits the report, not its authorship or execution history.",
    "The operator-declared checkout association is not independently authenticated.",
    "Only explicit relative pytest file attributes are used; class names and testcase names never infer paths.",
    "Reported passing cases do not establish complete test execution, clinical validity or requirement coverage.",
    "Skipped, failed, errored and unassociated cases remain visible in aggregate denominators.",
    "Only counts and selected source paths are emitted; private testcase names and output are not retained.",
)
DECLARATIONS = ("operator_retained_local_report", "operator_retained_external_report")
XML_DECLARATION = re.compile(rb"^(?:\xef\xbb\xbf)?\s*<\?xml\s+([^?]*)\?>", re.I)
ENCODING = re.compile(rb"""encoding\s*=\s*(['"])([^'"]+)\1""", re.I)
XML_FORBIDDEN = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.I)
UNSIGNED = re.compile(r"(0|[1-9][0-9]{0,8})\Z")


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _sha(raw):
    gate.require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_XML_BYTES,
                 "bounded retained XML report required")
    return hashlib.sha256(raw).hexdigest()


def freeze(value, pin, raw_pin, declaration, *, authorized=False):
    gate.require(authorized is True, "explicit private test report authorization required")
    p = worklist._header(value, pin)
    gate._digest(raw_pin)
    gate.require(declaration in DECLARATIONS, "unsupported retained report provenance declaration")
    identity = ci._identity_fields(p["identity"])
    return gate.seal(PLAN, {
        "matrix_sha256": pin,
        "combined_observation_sha256": p["combined_observation_sha256"],
        "identity": identity,
        "declared_tested_checkout_sha": identity["checkout_sha"],
        "declared_tested_checkout_tree_sha": identity["checkout_tree_sha"],
        "raw_report_sha256": raw_pin,
        "provenance_declaration": declaration,
        "checkout_association_operator_declared": True,
        "private_custody_required": True,
    })


def _plan(plan, pin, value, value_pin):
    p = gate.open_envelope(plan, PLAN, pin)
    same(plan, freeze(value, value_pin, p["raw_report_sha256"], p["provenance_declaration"],
                      authorized=True), "test report plan does not reproduce")
    return p


def _count(value):
    gate.require(isinstance(value, str) and 0 < len(value) <= len(str(MAX_CASES))
                 and UNSIGNED.fullmatch(value), "nonnegative canonical JUnit count required")
    number = int(value)
    gate.require(number <= MAX_CASES, "JUnit case count exceeds limit")
    return number


def _counts(counter):
    gate.require(set(counter) <= set(STATUSES), "unknown JUnit outcome")
    return {key: counter[key] for key in STATUSES}


def _aggregate(target, values):
    for key in STATUSES:
        target[key] += values[key]


def _suite_counts(attrs):
    required = ("tests", "failures", "errors", "skipped")
    gate.require(all(key in attrs for key in required), "JUnit suite denominator missing")
    tests, failed, errors, skipped = (_count(attrs[key]) for key in required)
    gate.require(failed + errors + skipped <= tests, "JUnit suite denominators inconsistent")
    return {"passed": tests - failed - errors - skipped, "failed": failed,
            "error": errors, "skipped": skipped}


def _xml_preflight(raw):
    _sha(raw)
    gate.require(b"\x00" not in raw and not XML_FORBIDDEN.search(raw),
                 "unsafe JUnit XML declaration or encoding")
    # UTF-8 only; other encodings could bypass lexical declaration checks.
    try:
        decoder = codecs.getincrementaldecoder("utf-8-sig")(errors="strict")
        # Validate the encoding without retaining a second full decoded
        # report. Incremental decoding handles multibyte boundary splits.
        for offset in range(0, len(raw), 65536):
            decoder.decode(raw[offset:offset + 65536], final=False)
        decoder.decode(b"", final=True)
    except UnicodeError as exc:
        raise gate.GateError("JUnit XML must be UTF-8") from exc
    declaration = XML_DECLARATION.match(raw)
    if declaration:
        encoding = ENCODING.search(declaration.group(1))
        gate.require(encoding is None or encoding.group(2).lower() in (b"utf-8", b"utf8"),
                     "unsupported JUnit XML encoding")


def _identity(attrs):
    """Digest exact testcase identity without exposing potentially private names."""
    name, classname = attrs.get("name"), attrs.get("classname")
    gate.require(isinstance(name, str) and bool(name) and isinstance(classname, str),
                 "JUnit testcase identity missing")
    parts = {"file": attrs.get("file"), "classname": classname, "name": name,
             "line": attrs.get("line")}
    # Canonical escaped JSON cannot be shorter than the underlying
    # character count. Refuse impossible identities before encoding them.
    gate.require(sum(len(value) for value in parts.values() if value is not None) <= MAX_IDENTITY_BYTES,
                 "JUnit testcase identity exceeds limit")
    gate.require(len(gate.canonical(parts)) <= MAX_IDENTITY_BYTES, "JUnit testcase identity exceeds limit")
    return gate.digest(parts)


def _file(attrs):
    value = attrs.get("file")
    if value is None or value == "":
        return None, "missing_file_attribute"
    # Exact POSIX relative repository paths only. No path normalization,
    # suffix matching, absolute path stripping, classname conversion or
    # filesystem traversal. Other files stay in a separate denominator.
    try:
        path = gate._path(value)
    except ValueError:
        return None, "unsupported_file_attribute"
    if not path.startswith("tests_unit/") or not path.endswith(".py"):
        return None, "unsupported_file_attribute"
    return path, None


def _case_status(element):
    statuses = []
    for child in element:
        tag = child.tag
        if tag in ("failure", "error", "skipped"):
            statuses.append("failed" if tag == "failure" else tag)
        elif tag not in ("system-out", "system-err", "properties"):
            raise gate.GateError("unsupported JUnit testcase child")
    gate.require(len(statuses) <= 1, "multiple JUnit testcase outcomes")
    return statuses[0] if statuses else "passed"


def parse(raw, selected):
    """Parse bounded standard pytest JUnit suites and reconcile denominators.

    A suite must contain direct testcase children. Nested suites, custom
    outcome vocabularies and inconsistent aggregate totals are refused.
    XML metadata, messages and test output are never projected.
    """
    _xml_preflight(raw)
    gate.require(isinstance(selected, dict) and len(selected) <= cap_test_limit(),
                 "bounded selected test roster required")
    for path, state in selected.items():
        gate.require(gate._path(path) == path and path.startswith("tests_unit/")
                     and path.endswith(".py") and state in matrix.ANCHOR_STATES,
                     "invalid selected test anchor")
    global_counts = Counter()
    association_counts = {key: Counter() for key in ASSOCIATIONS}
    by_path = defaultdict(Counter)
    identities = set()
    suite_summaries = []
    root_declared = None
    depth, nodes, suite_index = 0, 0, 0
    stack = []
    suite = None
    active_case = None
    try:
        for event, element in ET.iterparse(io.BytesIO(raw), events=("start", "end")):
            tag = element.tag
            if event == "start":
                depth += 1
                nodes += 1
                gate.require(depth <= MAX_DEPTH and nodes <= MAX_NODES, "JUnit XML structure exceeds budget")
                parent = stack[-1].tag if stack else None
                if depth == 1:
                    gate.require(tag in ("testsuites", "testsuite"), "unsupported JUnit document root")
                    if tag == "testsuites" and any(k in element.attrib for k in ("tests", "failures", "errors", "skipped")):
                        root_declared = _suite_counts(element.attrib)
                if tag == "testsuite":
                    gate.require(suite is None and (depth == 1 or depth == 2 and parent == "testsuites"),
                                 "nested or misplaced JUnit suite")
                    gate.require(suite_index < MAX_CASES, "JUnit suite count exceeds limit")
                    suite = {"declared": _suite_counts(element.attrib), "observed": Counter()}
                elif tag == "testcase":
                    gate.require(suite is not None and parent == "testsuite" and active_case is None,
                                 "misplaced JUnit testcase")
                    gate.require(len(identities) < MAX_CASES, "JUnit testcase limit exceeded")
                    ident = _identity(element.attrib)
                    gate.require(ident not in identities, "duplicate reported JUnit testcase identity")
                    identities.add(ident)
                    path, unavailable = _file(element.attrib)
                    active_case = {"path": path, "unavailable": unavailable, "status": None}
                elif tag == "testsuites":
                    gate.require(depth == 1, "nested JUnit suite container")
                elif parent == "testsuites":
                    raise gate.GateError("unsupported JUnit suite container child")
                elif parent == "testsuite":
                    gate.require(tag in ("properties", "system-out", "system-err"),
                                 "unsupported JUnit suite child")
                elif parent == "testcase":
                    gate.require(tag in ("failure", "error", "skipped", "system-out", "system-err", "properties"),
                                 "unsupported JUnit testcase child")
                    if tag in ("failure", "error", "skipped"):
                        gate.require(active_case is not None and active_case["status"] is None,
                                     "multiple JUnit testcase outcomes")
                        active_case["status"] = "failed" if tag == "failure" else tag
                elif parent == "properties":
                    gate.require(tag == "property", "unsupported JUnit property child")
                elif parent in ("failure", "error", "skipped", "system-out", "system-err", "property"):
                    raise gate.GateError("nested markup in JUnit text-only element")
                else:
                    gate.require(False, "unsupported JUnit XML structure")
                stack.append(element)
                continue
            gate.require(bool(stack) and stack[-1] is element,
                         "invalid JUnit element stack")
            parent = stack[-2] if len(stack) > 1 else None
            if tag == "testcase":
                gate.require(active_case is not None, "missing JUnit testcase state")
                status = active_case["status"] or "passed"
                path, unavailable = active_case["path"], active_case["unavailable"]
                active_case = None
                if unavailable:
                    association = unavailable
                elif path not in selected:
                    association = "other_test_path"
                elif selected[path] != "present":
                    association = "unavailable_selected_test_path"
                else:
                    association = "selected_test_path"
                association_counts[association][status] += 1
                global_counts[status] += 1
                suite["observed"][status] += 1
                if path in selected:
                    gate.require(path in by_path or len(by_path) < MAX_RETAINED_PATHS,
                                 "retained test path roster exceeds limit")
                    by_path[path][status] += 1
            elif tag == "testsuite":
                observed = _counts(suite["observed"])
                same(observed, suite["declared"], "reported JUnit suite count does not reproduce")
                suite_index += 1
                suite_summaries.append({"suite_position": suite_index, "outcome_counts": observed,
                                        "case_count": sum(observed.values())})
                gate.require(suite_index <= MAX_CASES, "JUnit suite count exceeds limit")
                suite = None
            # Identity and outcome tags have already been observed at
            # start events. Discard every completed child, including
            # direct testcase children; no case accumulates empty nodes.
            if parent is not None:
                parent.remove(element)
            element.clear()
            stack.pop()
            depth -= 1
    except (ET.ParseError, UnicodeError, RecursionError) as exc:
        raise gate.GateError("invalid retained JUnit XML") from exc
    gate.require(suite_index > 0 and not stack and suite is None and active_case is None,
                 "JUnit report has no complete suite")
    counts = _counts(global_counts)
    if root_declared is not None:
        same(counts, root_declared, "JUnit root denominator differs from suites")
    same(sum(counts.values()), len(identities), "JUnit testcase count differs")
    for key in STATUSES:
        same(sum(association_counts[category][key] for category in ASSOCIATIONS), counts[key],
             "JUnit association denominator differs")
    gate.require(len(by_path) <= MAX_RETAINED_PATHS, "retained test path roster exceeds limit")
    rows = []
    for path, source_state in sorted(selected.items()):
        observed = _counts(by_path[path])
        total = sum(observed.values())
        rows.append({
            "path": path,
            "candidate_source_state": source_state,
            "reported_outcome_counts": observed,
            "reported_case_count": total,
            "association_state": (
                "no_reported_case_for_path" if not total else
                "reported_path_unavailable_in_candidate" if source_state != "present" else
                "reported_cases_associated_by_exact_file_attribute"
            ),
            "test_execution_verified": False,
            "complete_test_coverage_established": False,
        })
    return {
        "reported_suite_count": suite_index,
        "reported_suite_summaries": suite_summaries,
        "reported_case_count": len(identities),
        "reported_outcome_counts": counts,
        "association_outcome_counts": {key: _counts(association_counts[key]) for key in ASSOCIATIONS},
        "selected_test_paths": rows,
        "selected_test_path_count": len(rows),
        "selected_test_paths_with_reported_cases": sum(row["reported_case_count"] > 0 for row in rows),
        "selected_test_paths_without_reported_cases": sum(row["reported_case_count"] == 0 for row in rows),
    }


def cap_test_limit():
    # Selected paths are bounded by the native capability specification.
    return min(MAX_RETAINED_PATHS, 4096)


def _projection(value, pin, plan, plan_pin, raw):
    p = _plan(plan, plan_pin, value, pin)
    same(_sha(raw), p["raw_report_sha256"], "retained test report byte digest differs")
    m = value["payload"]
    selected = {}
    for artifact in m["selected_artifacts"]:
        if artifact["kind"] == "test":
            path = artifact["path"]
            gate.require(path not in selected, "duplicate selected test anchor")
            selected[path] = artifact["candidate_state"]
    report = parse(raw, selected)
    by_path = matrix._index(report["selected_test_paths"], "path")
    requirements = []
    for row in m["requirements"]:
        paths = sorted(path for path in row["selected_paths"] if path in by_path)
        records = [by_path[path] for path in paths]
        # Counts can overlap across requirements sharing an anchor. Keep
        # exact per-path records in the global roster and do not compute
        # a global denominator by summing these requirement references.
        counts = Counter()
        for record in records:
            _aggregate(counts, record["reported_outcome_counts"])
        requirements.append({
            "requirement_id": row["id"],
            "selected_test_paths": paths,
            "selected_test_path_count": len(paths),
            "paths_with_reported_cases": [record["path"] for record in records if record["reported_case_count"]],
            "paths_without_reported_cases": [record["path"] for record in records if not record["reported_case_count"]],
            "reported_case_reference_counts": _counts(counts),
            "individual_requirement_test_execution_verified": False,
            "requirement_closed": False,
        })
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin,
        "matrix_sha256": pin,
        "combined_observation_sha256": p["combined_observation_sha256"],
        "identity": p["identity"],
        "raw_report_sha256": p["raw_report_sha256"],
        "provenance_declaration": p["provenance_declaration"],
        "checkout_association_operator_declared": True,
        **report,
        "requirements": requirements,
        "requirement_count": len(requirements),
        "requirement_test_path_reference_count": sum(row["selected_test_path_count"] for row in requirements),
        "requirement_case_reference_counts_may_overlap": True,
        "native_matrix_replayed": True,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "test anchor observation exceeds limit")
    return result


def capture(value, pin, plan, plan_pin, raw, matrix_inputs, *, authorized=False):
    gate.require(authorized is True, "explicit private test report authorization required")
    result = _projection(value, pin, plan, plan_pin, raw)
    matrix.verify(value, pin, *matrix_inputs, authorized=True)
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private test report authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "test anchor observation does not reproduce")
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    init = sub.add_parser("freeze")
    for key in ("matrix", "matrix-sha256", "raw-report-sha256", "output"):
        init.add_argument("--" + key, required=True)
    init.add_argument("--declaration", choices=DECLARATIONS, required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "package", "manifest-sha256", "package-sha256",
                    "matrix", "matrix-sha256", "plan", "plan-sha256", "raw-report", "output"):
            command.add_argument("--" + key, required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    for command in sub.choices.values():
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
    a = p.parse_args(argv)
    try:
        value = gate.read_json(a.matrix)
        if a.action == "freeze":
            target = bundle._target(a.output)
            result = freeze(value, a.matrix_sha256, a.raw_report_sha256, a.declaration,
                            authorized=a.confirm_private_custody)
        else:
            target = bundle._target(a.output, a.repository)
            plan = gate.read_json(a.plan)
            _plan(plan, a.plan_sha256, value, a.matrix_sha256)
            raw = bundle._read_regular(a.raw_report, MAX_XML_BYTES)
            package = bundle._read_regular(a.package, bundle.MAX_PACKAGE)
            inputs = (value, a.matrix_sha256, plan, a.plan_sha256, raw,
                      (a.repository, package, a.manifest_sha256, a.package_sha256))
            result = (capture(*inputs, authorized=a.confirm_private_custody) if a.action == "capture" else
                      verify(gate.read_json(a.report), a.report_sha256, *inputs,
                             authorized=a.confirm_private_custody))
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Retained test anchor observation unavailable; no qualification conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
