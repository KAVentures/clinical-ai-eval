"""Pytest hook-based minimized JUnit producer for issue 160 CI.

Pytest 9's standard JUnit emitter can count successful subtests without
emitting corresponding testcase elements; call and teardown errors can
also have different suite and element denominators. Do not repair those
XML totals or infer omitted outcomes. Observe actual pytest report hooks
and retain one bounded synthetic testcase element per relevant outcome
event instead. No original node IDs, names, parameters, durations,
tracebacks, captured output or environment metadata are written.

This developer-only plugin does not change collection, execution,
outcomes, exit status, or pytest's terminal reporting. Its XML is an
event report, not a count of unique collected tests or test selection.
The existing strict JUnit importer reconciles every emitted element.
"""
from __future__ import annotations

import io
import os
from pathlib import Path
import tempfile
import sys
import xml.etree.ElementTree as ET


from . import issue160_integration_gate as gate

MAX_EVENTS = 100000
MAX_XML_BYTES = 64 * 1024 * 1024
OUTCOMES = ("passed", "failed", "skipped")
KINDS = ("call", "subtest", "setup", "teardown", "collection")
STATUSES = ("passed", "failed", "error", "skipped")
ROOT_NAME = "issue160 pytest outcome events"
FORMAT = "pytest_outcome_events_v1"
PHASES = ("setup", "call", "teardown")


def pytest_addoption(parser):
    group = parser.getgroup("issue160 minimized evidence")
    group.addoption(
        "--issue160-event-junit", action="store", default=None,
        help="Retain a minimized outcome-event JUnit report at a new private path.",
    )


def pytest_configure(config):
    value = config.getoption("issue160_event_junit")
    if value is not None:
        # A report is an opt-in CI artifact, never a default runtime output.
        target = Path(value).absolute()
        _check_target(target, config.rootpath)
        config.pluginmanager.register(EventRecorder(target), "issue160-event-recorder")


def _check_target(target, root):
    root = Path(root).resolve(strict=True)
    target = Path(target)
    gate.require(target.parent.is_dir() and not target.exists() and not target.is_symlink(),
                 "new private event report path required")
    resolved = target.resolve()
    gate.require(resolved != root and root not in resolved.parents,
                 "event report must be outside reviewed repository")


def _path(report):
    """Use only the explicit report location, not the nodeid or classname."""
    location = getattr(report, "location", None)
    if not isinstance(location, (tuple, list)) or not location:
        return None
    try:
        path = gate._path(location[0])
    except ValueError:
        return None
    return path if path.startswith("tests_unit/") and path.endswith(".py") else None


def _is_subtest(report):
    # Pytest 9 exposes the public report subtype; older supported versions
    # do not provide it. pytest-subtests may expose a compatible subtype
    # from its own module. Never inspect subtest context or parameters.
    cls = type(report)
    return any(base.__name__ == "SubtestReport" and
               base.__module__ in ("_pytest.subtests", "pytest_subtests", "pytest_subtests.plugin")
               for base in cls.__mro__)


def _event(report, *, collection=False):
    """Return one report event or None for successful infrastructure phases."""
    outcome = getattr(report, "outcome", None)
    gate.require(outcome in OUTCOMES, "unsupported pytest report outcome")
    if collection:
        if outcome == "passed":
            return None
        kind = "collection"
    else:
        phase = getattr(report, "when", None)
        gate.require(phase in PHASES, "unsupported pytest report phase")
        if _is_subtest(report):
            kind = "subtest"
        elif phase == "call":
            kind = "call"
        else:
            if outcome == "passed":
                return None
            kind = phase
    status = ("error" if outcome == "failed" and kind in ("setup", "teardown", "collection")
              else outcome)
    return kind, status, _path(report)


class EventRecorder:
    def __init__(self, target, *, max_events=None):
        self.target = Path(target)
        # Snapshot the session budget when the recorder is installed. A
        # unit test of a separate recorder must not change this session's
        # resource limit while its own call report is being delivered.
        self.max_events = MAX_EVENTS if max_events is None else max_events
        gate.require(type(self.max_events) is int and 0 < self.max_events <= MAX_EVENTS,
                     "invalid recorder event budget")
        self.events = []
        self.invalid = False
        self.invalid_reason = None

    def _record(self, report, *, collection=False):
        if self.invalid:
            return
        try:
            event = _event(report, collection=collection)
            if event is not None:
                if len(self.events) >= self.max_events:
                    self._invalidate("event_budget")
                    return
                self.events.append(event)
        except (ValueError, TypeError, AttributeError):
            # Do not change the original test execution or hide a bad
            # denominator. A separate retention step will fail closed.
            self._invalidate("report_shape")

    def _invalidate(self, reason):
        self.invalid = True
        self.invalid_reason = reason
        self.events.clear()

    def pytest_runtest_logreport(self, report):
        self._record(report)

    def pytest_collectreport(self, report):
        self._record(report, collection=True)

    def pytest_sessionfinish(self, session, exitstatus):
        # A valid report may reflect failure or interrupted execution.
        # Exit status remains pytest's own decision; no success inference.
        if self.invalid:
            print("issue160 event retention unavailable: " + self.invalid_reason, file=sys.stderr)
            return
        stage = "target_check"
        try:
            _check_target(self.target, session.config.rootpath)
            stage = "event_encoding"
            raw = render(self.events)
            stage = "exclusive_publication"
            _write_private(self.target, raw)
        except (OSError, ValueError, TypeError, RuntimeError):
            # Print only a fixed stage label; paths, report values and
            # exception messages may contain sensitive local information.
            # Do not substitute partial evidence or change pytest's result.
            print("issue160 event retention unavailable: " + stage, file=sys.stderr)
            return


def _event_fields(event):
    gate.require(isinstance(event, tuple) and len(event) == 3, "invalid pytest outcome event")
    kind, status, path = event
    gate.require(kind in KINDS and status in STATUSES, "unsupported pytest event kind or outcome")
    gate.require(not (kind in ("setup", "teardown", "collection") and status in ("passed", "failed"))
                 and not (kind in ("call", "subtest") and status == "error"),
                 "inconsistent pytest event kind and outcome")
    if path is not None:
        gate.require(gate._path(path) == path and path.startswith("tests_unit/")
                     and path.endswith(".py"), "unsupported pytest event path")
    return kind, status, path


def render(events):
    """Deterministic JUnit event encoding with an incremental byte budget.

    Retain the original ElementTree encoding exactly, including its empty
    suite spelling, attribute ordering and escaping. Do not construct a
    complete unbounded XML tree and check its serialized size only afterward.
    """
    gate.require(isinstance(events, list) and len(events) <= MAX_EVENTS,
                 "bounded pytest event roster required")
    counts = dict(passed=0, failed=0, error=0, skipped=0)
    for event in events:
        _, status, _ = _event_fields(event)
        counts[status] += 1
    root = ET.Element("testsuites", {"name": ROOT_NAME})
    suite = ET.SubElement(root, "testsuite", {"name": "issue160 outcome events"})
    suite.attrib.update(tests=str(len(events)), failures=str(counts["failed"]),
                        errors=str(counts["error"]), skipped=str(counts["skipped"]))
    shell = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    gate.require(0 < len(shell) <= MAX_XML_BYTES, "pytest event report exceeds byte budget")
    if not events:
        return shell
    empty_end = b" /></testsuites>"
    gate.require(shell.endswith(empty_end), "unsupported XML serializer output")
    prefix = shell[:-len(empty_end)] + b">"
    suffix = b"</testsuite></testsuites>"
    stream = io.BytesIO()
    gate.require(len(prefix) + len(suffix) <= MAX_XML_BYTES,
                 "pytest event report exceeds byte budget")
    stream.write(prefix)
    for index, event in enumerate(events, 1):
        kind, status, path = _event_fields(event)
        attrs = {"classname": "issue160." + kind, "name": "event-%06d" % index}
        if path is not None:
            attrs["file"] = path
        node = ET.Element("testcase", attrs)
        if status != "passed":
            ET.SubElement(node, "failure" if status == "failed" else status)
        raw = ET.tostring(node, encoding="utf-8", xml_declaration=False)
        gate.require(stream.tell() + len(raw) + len(suffix) <= MAX_XML_BYTES,
                     "pytest event report exceeds byte budget")
        stream.write(raw)
    stream.write(suffix)
    return stream.getvalue()


def _write_private(target, raw):
    """Publish a complete file exclusively, with owner-only temporary bytes."""
    target = Path(target)
    fd, temporary = tempfile.mkstemp(prefix=".issue160-events-", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temporary, target)
    finally:
        os.unlink(temporary)



def kind_counts(events):
    result = {kind: {status: 0 for status in STATUSES} for kind in KINDS}
    for kind, status, _ in events:
        result[kind][status] += 1
    return result


def _canonical_events(raw):
    """Distinguish canonical outcome-event XML from legacy JUnit.

    The canonical format has one suite and at most one outcome child per
    testcase. Enforce that bounded structure even for callers that did not
    first run the independent strict JUnit importer. No private metadata
    is projected. Legacy classification is not validation of legacy XML.
    """
    from . import issue160_retained_pytest_report as junit

    junit._xml_preflight(raw)
    gate.require(len(raw) <= MAX_XML_BYTES, "pytest event report exceeds byte budget")
    try:
        # Use the same iterator after classification; never parse the
        # complete event tree twice merely to identify its format.
        iterator = ET.iterparse(io.BytesIO(raw), events=("start", "end"))
        _, first = next(iterator)
        if first.tag != "testsuites" or first.attrib.get("name") != ROOT_NAME:
            return None
        gate.require(set(first.attrib) == {"name"}, "noncanonical pytest event root")
        stack = [first]
        events = []
        suites = 0
        nodes = 1
        for action, element in iterator:
            if action == "start":
                depth = len(stack) + 1
                nodes += 1
                gate.require(depth <= 4 and nodes <= 2 * MAX_EVENTS + 2,
                             "pytest event XML structure exceeds budget")
                if depth == 2:
                    suites += 1
                    gate.require(suites == 1 and element.tag == "testsuite" and
                                 set(element.attrib) == {"name", "tests", "failures", "errors", "skipped"},
                                 "noncanonical pytest event suite")
                elif depth == 3:
                    attrs = element.attrib
                    gate.require(element.tag == "testcase" and len(events) < MAX_EVENTS and
                                 set(attrs) in ({"classname", "name"}, {"classname", "name", "file"}),
                                 "noncanonical or excessive pytest event case")
                    gate.require(attrs.get("name") == "event-%06d" % (len(events) + 1),
                                 "noncanonical pytest event position")
                elif depth == 4:
                    gate.require(element.tag in ("failure", "error", "skipped") and not element.attrib,
                                 "noncanonical pytest event outcome child")
                else:
                    raise gate.GateError("noncanonical pytest event root")
                stack.append(element)
                continue
            gate.require(bool(stack) and stack[-1] is element,
                         "noncanonical pytest event structure")
            if element.tag == "testcase":
                attrs = element.attrib
                classname = attrs.get("classname", "")
                gate.require(classname.startswith("issue160."), "unknown pytest event kind")
                kind = classname.removeprefix("issue160.")
                status = junit._case_status(element)
                events.append(_event_fields((kind, status, attrs.get("file"))))
                # Remove completed cases from their parent, not just
                # their contents. Bound retained element-tree memory.
                stack[-2].remove(element)
                element.clear()
            stack.pop()
        gate.require(suites == 1 and not stack, "incomplete pytest event XML")
        gate.require(render(events) == raw, "noncanonical pytest event XML")
        return events
    except (ET.ParseError, StopIteration, UnicodeError, RecursionError) as exc:
        raise gate.GateError("invalid pytest event XML") from exc


def inspect_report(raw):
    """Preserve the existing public format/count observation contract."""
    observed = _canonical_events(raw)
    return None if observed is None else kind_counts(observed)
