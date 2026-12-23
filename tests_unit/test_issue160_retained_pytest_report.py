"""Bounded JUnit parsing and exact test-anchor association tests."""
import copy
import xml.etree.ElementTree as ET

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_native_capability_matrix as matrix
from tools import issue160_retained_pytest_report as report
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_native_capability_matrix import ready, inputs
from tests_unit.test_issue160_native_capability_worklist import complete


def case(name, *, file=None, status="passed", classname="synthetic.tests", line=None):
    attrs = {"name": name, "classname": classname}
    if file is not None:
        attrs["file"] = file
    if line is not None:
        attrs["line"] = line
    item = ET.Element("testcase", attrs)
    if status != "passed":
        tag = "failure" if status == "failed" else status
        child = ET.SubElement(item, tag, {"message": "private synthetic traceback"})
        child.text = "private synthetic failure detail"
    child = ET.SubElement(item, "system-out")
    child.text = "private captured output"
    return item


def suite(items, *, name="pytest", overrides=None):
    counts = {key: 0 for key in ("tests", "failures", "errors", "skipped")}
    counts["tests"] = len(items)
    for item in items:
        for child in item:
            if child.tag in ("failure", "error", "skipped"):
                counts[{"failure": "failures", "error": "errors", "skipped": "skipped"}[child.tag]] += 1
    attrs = {key: str(value) for key, value in counts.items()}
    attrs.update(name=name, time="0.1")
    if overrides:
        attrs.update(overrides)
    root = ET.Element("testsuite", attrs)
    root.extend(items)
    return root


def xml(items, *, wrapper=True, overrides=None):
    node = suite(items, overrides=overrides)
    if wrapper:
        root = ET.Element("testsuites")
        root.append(node)
    else:
        root = node
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


@pytest.fixture
def roster():
    return {"tests_unit/test_first.py": "present",
            "tests_unit/test_second.py": "present",
            "tests_unit/test_missing.py": "missing",
            "tests_unit/test_wrong.py": "wrong_type"}


@pytest.fixture
def raw():
    return xml([
        case("case-a", file="tests_unit/test_first.py"),
        case("case-b", file="tests_unit/test_first.py", status="failed"),
        case("case-c", file="tests_unit/test_first.py", status="skipped"),
        case("case-d", file="tests_unit/test_second.py", status="error"),
        case("case-e", file="tests_unit/test_missing.py"),
        case("case-f", file="tests_unit/test_wrong.py", status="skipped"),
        case("case-g", file="tests_unit/test_other.py"),
        case("case-h", classname="tests_unit.test_first", status="failed"),
        case("case-i", file="../tests_unit/test_first.py", status="error"),
    ])


def by_path(value):
    return {row["path"]: row for row in value["selected_test_paths"]}


def test_parse_exact_file_attributes_and_all_outcomes(raw, roster):
    value = report.parse(raw, roster)
    assert value["reported_suite_count"] == 1
    assert value["reported_case_count"] == 9
    assert value["reported_outcome_counts"] == {"passed": 3, "failed": 2, "error": 2, "skipped": 2}
    counts = value["association_outcome_counts"]
    assert counts["selected_test_path"] == {"passed": 1, "failed": 1, "error": 1, "skipped": 1}
    assert counts["other_test_path"]["passed"] == 1
    assert counts["unavailable_selected_test_path"] == {"passed": 1, "failed": 0, "error": 0, "skipped": 1}
    assert counts["missing_file_attribute"]["failed"] == 1
    assert counts["unsupported_file_attribute"]["error"] == 1
    assert sum(sum(row.values()) for row in counts.values()) == value["reported_case_count"]
    rows = by_path(value)
    assert rows["tests_unit/test_first.py"]["reported_case_count"] == 3
    assert rows["tests_unit/test_second.py"]["reported_outcome_counts"]["error"] == 1
    assert rows["tests_unit/test_missing.py"]["association_state"] == "reported_path_unavailable_in_candidate"
    assert rows["tests_unit/test_wrong.py"]["association_state"] == "reported_path_unavailable_in_candidate"
    assert all(not row["test_execution_verified"] and not row["complete_test_coverage_established"]
               for row in rows.values())
    for private in ("case-a", "case-i", "private synthetic traceback", "private captured output",
                    "tests_unit/test_other.py", "../tests_unit"):
        assert private not in str(value)


def test_no_path_inference_from_classname(roster):
    raw = xml([case("test_case", classname="tests_unit.test_first")])
    value = report.parse(raw, roster)
    assert value["association_outcome_counts"]["missing_file_attribute"]["passed"] == 1
    assert value["selected_test_paths_with_reported_cases"] == 0
    assert value["selected_test_paths_without_reported_cases"] == len(roster)
    assert all(row["association_state"] == "no_reported_case_for_path" for row in value["selected_test_paths"])


@pytest.mark.parametrize("file", [
    "/workspace/tests_unit/test_first.py", "./tests_unit/test_first.py",
    "tests_unit/../tests_unit/test_first.py", "tests_unit//test_first.py",
    "tests_unit\\test_first.py", "test_first.py", "caeval/test_first.py",
    "tests_unit/test_first.pyc",
])
def test_unsupported_file_attribute_is_not_rewritten(roster, file):
    value = report.parse(xml([case("one", file=file)]), roster)
    assert value["association_outcome_counts"]["unsupported_file_attribute"]["passed"] == 1
    assert value["selected_test_paths_with_reported_cases"] == 0


def test_two_suites_preserve_exact_global_denominator(roster):
    root = ET.Element("testsuites", {"tests": "2", "failures": "1", "errors": "0", "skipped": "0"})
    root.append(suite([case("one", file="tests_unit/test_first.py")], name="first"))
    root.append(suite([case("two", file="tests_unit/test_second.py", status="failed")], name="second"))
    value = report.parse(ET.tostring(root), roster)
    assert value["reported_suite_count"] == 2
    assert value["reported_suite_summaries"] == [
        {"suite_position": 1, "outcome_counts": {"passed": 1, "failed": 0, "error": 0, "skipped": 0}, "case_count": 1},
        {"suite_position": 2, "outcome_counts": {"passed": 0, "failed": 1, "error": 0, "skipped": 0}, "case_count": 1},
    ]


def test_empty_suite_is_not_claimed_complete(roster):
    value = report.parse(xml([], wrapper=False), roster)
    assert value["reported_case_count"] == 0
    assert value["selected_test_paths_without_reported_cases"] == len(roster)


def test_identical_case_names_different_file_or_line_remain_distinct(roster):
    value = report.parse(xml([
        case("one", file="tests_unit/test_first.py", line="1"),
        case("one", file="tests_unit/test_first.py", line="2"),
        case("one", file="tests_unit/test_second.py", line="1"),
    ]), roster)
    assert value["reported_case_count"] == 3


def test_duplicate_exact_case_identity_refused(roster):
    row = case("one", file="tests_unit/test_first.py")
    with pytest.raises(ValueError, match="duplicate reported"):
        report.parse(xml([row, copy.deepcopy(row)]), roster)


def test_duplicate_case_across_suites_refused(roster):
    row = case("one", file="tests_unit/test_first.py")
    root = ET.Element("testsuites")
    root.append(suite([row]))
    root.append(suite([copy.deepcopy(row)]))
    with pytest.raises(ValueError, match="duplicate reported"):
        report.parse(ET.tostring(root), roster)


@pytest.mark.parametrize("overrides", [
    {"tests": "2"}, {"failures": "1"}, {"skipped": "1"},
    {"errors": "1"}, {"tests": "-1"}, {"tests": "01"},
    {"tests": "100001"}, {"tests": "1.0"}, {"errors": "true"},
])
def test_suite_denominators_are_reconciled(roster, overrides):
    with pytest.raises(ValueError):
        report.parse(xml([case("one")], overrides=overrides), roster)


def test_root_denominators_are_reconciled(roster):
    root = ET.Element("testsuites", {"tests": "3", "failures": "0", "errors": "0", "skipped": "0"})
    root.append(suite([case("one")]))
    with pytest.raises(ValueError, match="root denominator"):
        report.parse(ET.tostring(root), roster)


def test_missing_suite_denominator_refused(roster):
    root = suite([case("one")])
    del root.attrib["errors"]
    with pytest.raises(ValueError, match="denominator missing"):
        report.parse(ET.tostring(root), roster)


def test_multiple_outcome_elements_refused(roster):
    row = case("one", status="failed")
    ET.SubElement(row, "error")
    with pytest.raises(ValueError):
        report.parse(xml([row]), roster)


@pytest.mark.parametrize("raw", [
    b"<!DOCTYPE testsuite><testsuite tests='0' failures='0' errors='0' skipped='0'/>",
    b"<!DOCTYPE testsuite [<!ENTITY x SYSTEM 'file:///etc/passwd'>]><testsuite/>",
    b"<?xml version='1.0' encoding='iso-8859-1'?><testsuite/>",
    b"\x00<testsuite/>",
    b"\xff<testsuite/>",
    b"<testsuites/>",
    b"<wrong/>",
    b"<testsuites><testcase name='one' classname='x'/></testsuites>",
    b"<testsuite tests='0' failures='0' errors='0' skipped='0'><testsuite/></testsuite>",
    b"<testsuite tests='1' failures='0' errors='0' skipped='0'><testcase/></testsuite>",
    b"<testsuite tests='0' failures='0' errors='0' skipped='0'>",
])
def test_unsafe_or_malformed_xml_refused(roster, raw):
    with pytest.raises(ValueError):
        report.parse(raw, roster)


def test_no_external_xml_resolution(roster, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("XML parser reached unsafe declaration")
    monkeypatch.setattr(ET, "iterparse", forbidden)
    with pytest.raises(ValueError, match="unsafe"):
        report.parse(b"<!DOCTYPE testsuite [<!ENTITY x SYSTEM 'file:///secret'>]><testsuite/>", roster)


def test_utf8_bom_is_supported(roster):
    value = report.parse(b"\xef\xbb\xbf" + xml([case("åäö", file="tests_unit/test_first.py")]), roster)
    assert value["reported_case_count"] == 1


@pytest.mark.parametrize("limit,value", [
    ("MAX_XML_BYTES", 1), ("MAX_NODES", 2), ("MAX_DEPTH", 1),
    ("MAX_CASES", 1), ("MAX_IDENTITY_BYTES", 1),
])
def test_parser_resource_limits(roster, raw, monkeypatch, limit, value):
    monkeypatch.setattr(report, limit, value)
    with pytest.raises(ValueError):
        report.parse(raw, roster)


@pytest.mark.parametrize("bad", [
    {"tests_unit/test_first.py": "approved"},
    {"../tests_unit/test_first.py": "present"},
    {"caeval/test_first.py": "present"},
    {"tests_unit/test_first.pyc": "present"},
])
def test_invalid_selected_anchor_roster(bad):
    with pytest.raises(ValueError):
        report.parse(xml([]), bad)


@pytest.fixture
def retained(complete):
    value, pin, matrix_inputs = complete
    selected = [row for row in value["payload"]["selected_artifacts"]
                if row["kind"] == "test" and row["candidate_state"] == "present"]
    assert selected
    raw = xml([
        case("private-case-one", file=selected[0]["path"]),
        case("private-case-two", file=selected[0]["path"], status="failed"),
        case("private-case-three", classname=selected[0]["path"].replace("/", "."), status="skipped"),
    ])
    plan = report.freeze(value, pin, report._sha(raw), report.DECLARATIONS[0], authorized=True)
    return value, pin, plan, plan["sha256"], raw, matrix_inputs


def capture(args):
    return report.capture(*args, authorized=True)


def test_report_associates_exact_matrix_without_execution_attestation(retained):
    value, pin, plan, plan_pin, raw, _ = retained
    result = capture(retained)
    p = result["payload"]
    assert p["plan_sha256"] == plan_pin
    assert p["matrix_sha256"] == pin
    assert p["raw_report_sha256"] == report._sha(raw)
    assert p["identity"] == value["payload"]["identity"]
    assert p["reported_case_count"] == 3
    assert p["association_outcome_counts"]["selected_test_path"]["passed"] == 1
    assert p["association_outcome_counts"]["selected_test_path"]["failed"] == 1
    assert p["association_outcome_counts"]["missing_file_attribute"]["skipped"] == 1
    assert p["requirement_count"] == value["payload"]["requirement_count"]
    assert p["native_matrix_replayed"]
    assert p["checkout_association_operator_declared"]
    assert p["requirement_case_reference_counts_may_overlap"]
    assert p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in report.FLAGS)
    assert "private-case-one" not in str(result)
    assert "private captured output" not in str(result)
    assert report.verify(result, result["sha256"], *retained, authorized=True) == result


def test_requirement_associations_never_double_count_global_cases(retained):
    p = capture(retained)["payload"]
    selected = by_path(p)
    for row in p["requirements"]:
        expected = {key: sum(selected[path]["reported_outcome_counts"][key] for path in row["selected_test_paths"])
                    for key in report.STATUSES}
        assert row["reported_case_reference_counts"] == expected
        assert not row["individual_requirement_test_execution_verified"]
        assert not row["requirement_closed"]
    assert p["reported_case_count"] == 3


@pytest.mark.parametrize("position", [1, 3])
def test_wrong_independent_pin_precedes_matrix_replay(retained, monkeypatch, position):
    args = list(retained)
    args[position] = "f"*64
    monkeypatch.setattr(matrix, "verify", lambda *a, **k: pytest.fail("bad pin replayed"))
    with pytest.raises(ValueError):
        capture(args)


def test_raw_report_digest_must_match_before_parsing(retained, monkeypatch):
    args = list(retained)
    args[4] += b" "
    monkeypatch.setattr(report, "parse", lambda *a, **k: pytest.fail("wrong raw bytes parsed"))
    with pytest.raises(ValueError, match="byte digest differs"):
        capture(args)


def test_resealed_plan_checkout_identity_refused(retained, monkeypatch):
    args = list(retained)
    changed = reseal(args[2], lambda p: p.update(declared_tested_checkout_sha="f"*40))
    args[2:4] = [changed, changed["sha256"]]
    monkeypatch.setattr(matrix, "verify", lambda *a, **k: pytest.fail("wrong plan replayed"))
    with pytest.raises(ValueError, match="plan does not reproduce"):
        capture(args)


def test_no_automatic_provenance_upgrade(retained):
    value, pin, _, _, raw, _ = retained
    with pytest.raises(ValueError, match="provenance declaration"):
        report.freeze(value, pin, report._sha(raw), "verified_github_ci", authorized=True)


def test_private_custody_required_before_parsing(retained, monkeypatch):
    monkeypatch.setattr(report, "parse", lambda *a, **k: pytest.fail("unapproved XML parse"))
    with pytest.raises(ValueError, match="authorization"):
        report.capture(*retained)


def test_resealed_observation_cannot_establish_requirement_success(retained):
    result = capture(retained)
    changed = reseal(result, lambda p: p.update(per_requirement_test_success_established=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        report.verify(changed, changed["sha256"], *retained, authorized=True)


def test_cli_freeze_capture_verify_output_protection(retained, tmp_path, capsys):
    value, pin, plan, plan_pin, raw, (root, package, mp, pp) = retained
    matrix_path = tmp_path / "matrix.json"
    plan_path = tmp_path / "plan.json"
    raw_path = tmp_path / "report.xml"
    package_path = tmp_path / "package.zip"
    gate.write_json(matrix_path, value)
    raw_path.write_bytes(raw)
    package_path.write_bytes(package)
    flags = ["--matrix", str(matrix_path), "--matrix-sha256", pin, "--confirm-private-custody"]
    assert report.main(["freeze", *flags, "--raw-report-sha256", report._sha(raw),
                        "--declaration", report.DECLARATIONS[0], "--output", str(plan_path)]) == 0
    assert gate.read_json(plan_path) == plan
    flags += ["--repository", str(root), "--package", str(package_path),
              "--manifest-sha256", mp, "--package-sha256", pp,
              "--plan", str(plan_path), "--plan-sha256", plan_pin, "--raw-report", str(raw_path)]
    out = tmp_path / "observation.json"
    assert report.main(["capture", *flags, "--output", str(out)]) == 0
    result = gate.read_json(out)
    assert result == capture(retained)
    checked = tmp_path / "verified.json"
    assert report.main(["verify", *flags, "--report", str(out), "--report-sha256",
                        result["sha256"], "--output", str(checked)]) == 0
    assert gate.read_json(checked) == result
    for target in (out, root / "forbidden.json"):
        assert report.main(["capture", *flags, "--output", str(target)]) == 2
    assert "private-case-one" not in capsys.readouterr().out



@pytest.mark.parametrize("parent,child", [
    ("system-out", "failure"), ("system-err", "error"),
    ("failure", "skipped"), ("properties", "error"),
    ("property", "failure"), ("system-out", "arbitrary"),
])
def test_nested_markup_cannot_hide_reported_outcomes(roster, parent, child):
    row = case("one")
    # Start with a simple outcome-free testcase.
    for node in list(row):
        row.remove(node)
    if parent == "property":
        node = ET.SubElement(ET.SubElement(row, "properties"), "property", {"name": "x", "value": "y"})
    else:
        node = ET.SubElement(row, parent)
    ET.SubElement(node, child)
    with pytest.raises(ValueError):
        report.parse(xml([row]), roster)


def test_properties_and_escaped_output_remain_accepted_and_private(roster):
    row = case("private-name", file="tests_unit/test_first.py")
    properties = ET.SubElement(row, "properties")
    ET.SubElement(properties, "property", {"name": "private-key", "value": "private-value"})
    output = next(node for node in row if node.tag == "system-out")
    output.text = "escaped <failure>text</failure>, not a reported failure"
    value = report.parse(xml([row]), roster)
    assert value["reported_outcome_counts"]["passed"] == 1
    assert "private-name" not in str(value)
    assert "private-value" not in str(value)
    assert "escaped" not in str(value)


def test_streamed_utf8_validation_accepts_split_multibyte_sequence(roster):
    # Align a two-byte UTF-8 character across the 64 KiB validation boundary.
    prefix = b'<testsuite tests="1" failures="0" errors="0" skipped="0"><system-out>'
    padding = b"x" * (65535 - len(prefix))
    tail = b'</system-out><testcase name="one" classname="x" file="tests_unit/test_first.py"/></testsuite>'
    raw = prefix + padding + "å".encode("utf-8") + tail
    assert raw[65535:65537] == "å".encode("utf-8")
    assert report.parse(raw, roster)["reported_case_count"] == 1
    with pytest.raises(ValueError, match="UTF-8"):
        report.parse(raw[:65536] + b"!" + raw[65537:], roster)


def test_large_identity_refused_before_canonical_serialization(monkeypatch):
    attrs = {"name": "x" * (report.MAX_IDENTITY_BYTES + 1), "classname": "fixture"}
    monkeypatch.setattr(gate, "canonical",
                        lambda *a, **k: pytest.fail("oversized identity serialized"))
    with pytest.raises(ValueError, match="identity exceeds"):
        report._identity(attrs)


def test_legacy_parser_detaches_completed_cases_and_preserves_outcome_tags(roster, monkeypatch):
    root = ET.Element("testsuites")
    for group in range(3):
        rows = [case("case-%s-%s" % (group, index), file="tests_unit/test_first.py",
                     status=("passed", "failed", "error", "skipped")[index % 4])
                for index in range(8)]
        for row in rows:
            props = ET.SubElement(row, "properties")
            ET.SubElement(props, "property", {"name": "private", "value": "secret"})
        root.append(suite(rows))
    raw = ET.tostring(root, encoding="utf-8")
    original = ET.iterparse
    observed = []

    def spy(*a, **k):
        stack = []
        for action, element in original(*a, **k):
            if action == "start":
                stack.append(element)
                yield action, element
            else:
                parent = stack[-2] if len(stack) > 1 else None
                yield action, element
                if parent is not None:
                    assert element not in list(parent), "completed XML child retained"
                    observed.append(element.tag)
                stack.pop()

    monkeypatch.setattr(ET, "iterparse", spy)
    result = report.parse(raw, roster)
    assert result["reported_suite_count"] == 3
    assert result["reported_case_count"] == 24
    assert result["reported_outcome_counts"] == dict.fromkeys(report.STATUSES, 6)
    assert observed.count("testcase") == 24
    assert observed.count("testsuite") == 3
    assert "secret" not in str(result)


def test_case_children_detached_even_for_wide_case(roster, monkeypatch):
    row = case("wide", file="tests_unit/test_first.py", status="failed")
    for index in range(5000):
        ET.SubElement(row, "system-out").text = "private output %d" % index
    original = ET.iterparse
    checked = []

    def spy(*args, **kwargs):
        stack = []
        for action, element in original(*args, **kwargs):
            if action == "start":
                stack.append(element)
                yield action, element
            else:
                parent = stack[-2] if len(stack) > 1 else None
                yield action, element
                if parent is not None and parent.tag == "testcase":
                    assert element not in list(parent)
                    checked.append(element.tag)
                stack.pop()

    monkeypatch.setattr(ET, "iterparse", spy)
    result = report.parse(xml([row]), roster)
    assert result["reported_outcome_counts"]["failed"] == 1
    assert len(checked) >= 5000
    assert "private output" not in str(result)


def test_second_outcome_refused_before_case_end(roster, monkeypatch):
    row = case("duplicate-outcome", status="failed")
    ET.SubElement(row, "error")
    original = ET.iterparse

    def spy(*args, **kwargs):
        for action, element in original(*args, **kwargs):
            if action == "end" and element.tag == "testcase":
                pytest.fail("duplicate outcome was not rejected at the start event")
            yield action, element

    monkeypatch.setattr(ET, "iterparse", spy)
    with pytest.raises(gate.GateError, match="multiple JUnit testcase outcomes"):
        report.parse(xml([row], overrides={"errors": "0"}), roster)


def test_duplicate_identity_refused_before_second_case_children(roster, monkeypatch):
    rows = [case("same"), case("same")]
    original = ET.iterparse
    visits = []

    def spy(*args, **kwargs):
        for action, element in original(*args, **kwargs):
            if action == "start" and element.tag == "testcase":
                visits.append(element)
            if len(visits) == 2 and element is not visits[-1]:
                pytest.fail("duplicate testcase children parsed")
            yield action, element

    monkeypatch.setattr(ET, "iterparse", spy)
    with pytest.raises(gate.GateError, match="duplicate reported"):
        report.parse(xml(rows), roster)
    assert len(visits) == 2


@pytest.mark.parametrize("value", ["0" * 100000, "9" * 100000, "1" * 4301])
def test_oversized_suite_denominator_refused_before_integer_conversion(value):
    with pytest.raises(gate.GateError, match="canonical JUnit count"):
        report._count(value)


def test_retained_path_budget_checked_before_second_path_is_added(roster, monkeypatch):
    rows = [case("one", file="tests_unit/test_first.py"),
            case("two", file="tests_unit/test_second.py")]
    selected = {"tests_unit/test_first.py": "present", "tests_unit/test_second.py": "present"}
    monkeypatch.setattr(report, "MAX_RETAINED_PATHS", 1)
    # Isolate the observed-path budget from the earlier selected-roster cap.
    monkeypatch.setattr(report, "cap_test_limit", lambda: 4096)
    with pytest.raises(gate.GateError, match="retained test path roster"):
        report.parse(xml(rows), selected)
