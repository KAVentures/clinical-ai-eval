"""Optional private pytest timing profile for integration planning.

This is operational telemetry, not an outcome report or clinical evidence.
Only canonical test-file paths, collected item counts, aggregate phase
report counts and elapsed microseconds are retained. No test names,
parameters, captured output, exception messages or node IDs are exported.
The plugin does not change test selection, ordering or exit status.
"""
from __future__ import annotations

from collections import Counter
import copy
import math
from pathlib import Path
import sys
import time

from . import issue160_integration_gate as gate
from . import issue160_pytest_event_junit as events

SCHEMA = "issue160-pytest-file-timing/1"
PHASES = ("setup", "call", "teardown")
MAX_FILES = 20_000
MAX_ITEMS = 200_000
MAX_REPORTS = 3 * MAX_ITEMS
MAX_DURATION_US = 7 * 24 * 60 * 60 * 1_000_000
MAX_PROFILE_BYTES = 16 * 1024 * 1024
FLAGS = (
    "all_repository_tests_selected",
    "full_ci_verified",
    "test_outcomes_verified",
    "test_execution_reproduced",
    "clinical_qualification_established",
)
LIMITATIONS = (
    "Per-file durations are sums of observed serial pytest setup, call and teardown reports.",
    "Subtest durations are not added separately because the enclosing call may already include them.",
    "Session wall time and summed phase time are different denominators.",
    "A collected item count is not a unique clinical case count or proof of full repository test selection.",
    "Timing depends on runner, environment, order, caches and shared fixtures; no performance guarantee is implied.",
    "The source commit is a supplied label, not a verified execution attestation.",
    "No outcome evidence, CI requirement, review or clinical qualification is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _path(value):
    path = events._path(value)
    return path


def _source(value):
    if value is None:
        return None
    gate.require(isinstance(value, str) and len(value) in (40, 64),
                 "full timing source commit required")
    return gate._oid(value, "sha1" if len(value) == 40 else "sha256")


def _version(value):
    gate.require(isinstance(value, str) and len(value) <= 16,
                 "invalid Python version label")
    parts = value.split(".")
    gate.require(len(parts) == 2 and all(part.isascii() and part.isdigit() and
                 str(int(part)) == part for part in parts), "invalid Python version label")
    return value


def _integer(value, limit, label):
    gate.require(type(value) is int and 0 <= value <= limit, "invalid " + label)
    return value


def _duration_us(value, limit=None):
    limit = MAX_DURATION_US if limit is None else limit
    gate.require(type(value) in (float, int) and 0 <= value <= limit / 1_000_000
                 and math.isfinite(value), "invalid phase duration")
    return _integer(round(value * 1_000_000), limit, "phase duration")


def _empty(path):
    return {"path": path, "collected_item_count": 0,
            "phase_report_counts": {phase: 0 for phase in PHASES},
            "phase_duration_us": {phase: 0 for phase in PHASES}}


def _row(row, *, unknown=False):
    gate.fields(row, ("path", "collected_item_count", "phase_report_counts", "phase_duration_us"))
    if unknown:
        gate.require(row["path"] is None, "unknown timing bucket has a path")
    else:
        path = gate._path(row["path"])
        gate.require(path.startswith("tests_unit/") and path.endswith(".py"), "unsupported timing path")
    _integer(row["collected_item_count"], MAX_ITEMS, "collected item count")
    for key, limit in (("phase_report_counts", MAX_REPORTS), ("phase_duration_us", MAX_DURATION_US)):
        gate.fields(row[key], PHASES)
        for phase in PHASES:
            _integer(row[key][phase], limit, key)
    for phase in PHASES:
        gate.require(row["phase_report_counts"][phase] or row["phase_duration_us"][phase] == 0,
                     "phase duration without an observed phase report")


def _totals(rows):
    counts, durations = Counter(), Counter()
    collected = 0
    for row in rows:
        counts.update(row["phase_report_counts"])
        durations.update(row["phase_duration_us"])
        collected += row["collected_item_count"]
    gate.require(collected <= MAX_ITEMS and sum(counts.values()) <= MAX_REPORTS and
                 sum(durations.values()) <= MAX_DURATION_US, "timing aggregate budget exceeded")
    return collected, {phase: counts[phase] for phase in PHASES}, {phase: durations[phase] for phase in PHASES}


def _payload(source, version, collection_finished, deselected, collection_errors,
             exitstatus, wall_us, rows, unknown):
    collected, counts, durations = _totals([*rows, unknown])
    return {
        "source_commit_label": source,
        "python_version": version,
        "collection_finished": collection_finished,
        "deselected_item_count": deselected,
        "collection_error_report_count": collection_errors,
        "pytest_exit_status": exitstatus,
        "session_wall_us": wall_us,
        "known_file_count": len(rows),
        "collected_item_count": collected,
        "phase_report_counts": counts,
        "phase_duration_us": durations,
        "summed_phase_duration_us": sum(durations.values()),
        "files": rows,
        "unlocated": unknown,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    }


def validate(value, pin):
    """Check a canonical operational profile without attesting execution."""
    p = gate.open_envelope(value, SCHEMA, pin)
    gate.fields(p, ("source_commit_label", "python_version", "collection_finished",
                    "deselected_item_count", "collection_error_report_count", "pytest_exit_status",
                    "session_wall_us", "known_file_count", "collected_item_count",
                    "phase_report_counts", "phase_duration_us", "summed_phase_duration_us",
                    "files", "unlocated", *FLAGS, "limitations"))
    source, version = _source(p["source_commit_label"]), _version(p["python_version"])
    gate.require(type(p["collection_finished"]) is bool, "invalid collection completion flag")
    deselected = _integer(p["deselected_item_count"], MAX_ITEMS, "deselected count")
    errors = _integer(p["collection_error_report_count"], MAX_ITEMS, "collection error count")
    exitstatus = _integer(p["pytest_exit_status"], 255, "pytest exit status")
    wall = _integer(p["session_wall_us"], MAX_DURATION_US, "session wall time")
    rows = p["files"]
    gate.require(isinstance(rows, list) and len(rows) <= MAX_FILES, "invalid timing file roster")
    for row in rows:
        _row(row)
    paths = [row["path"] for row in rows]
    same(paths, sorted(set(paths)), "timing file roster order differs")
    _row(p["unlocated"], unknown=True)
    expected = _payload(source, version, p["collection_finished"], deselected, errors,
                        exitstatus, wall, rows, p["unlocated"])
    same(p, expected, "timing profile accounting or authority differs")
    gate.require(len(gate.canonical(value)) <= MAX_PROFILE_BYTES, "timing profile exceeds byte budget")
    return p


class TimingRecorder:
    def __init__(self, target, source=None, *, clock=time.monotonic_ns):
        self.target = Path(target)
        self.source = _source(source)
        self.version = "%d.%d" % sys.version_info[:2]
        self.clock = clock
        self.start = clock()
        # The outer pytest session also executes the recorder's own unit
        # tests. Snapshot limits so monkeypatches in those tests cannot
        # change the outer session's report budget during its call hook.
        self.max_files = MAX_FILES
        self.max_items = MAX_ITEMS
        self.max_reports = MAX_REPORTS
        self.max_duration = MAX_DURATION_US
        self.rows = {}
        self.unknown = _empty(None)
        self.collection_finished = False
        self.deselected = 0
        self.collection_errors = 0
        self.collected = 0
        self.reports = 0
        self.duration = 0
        self.invalid = None

    def _row(self, path):
        if path is None:
            return self.unknown
        if path not in self.rows:
            gate.require(len(self.rows) < self.max_files, "timing file budget exceeded")
            self.rows[path] = _empty(path)
        return self.rows[path]

    def _invalidate(self, reason):
        self.invalid = reason
        self.rows.clear()
        self.unknown = _empty(None)

    def pytest_collection_finish(self, session):
        if self.invalid:
            return
        try:
            gate.require(not self.collection_finished, "duplicate collection completion")
            for item in session.items:
                gate.require(self.collected < self.max_items, "timing collection budget exceeded")
                self._row(_path(item))["collected_item_count"] += 1
                self.collected += 1
            self.collection_finished = True
        except (ValueError, TypeError, AttributeError, OverflowError):
            self._invalidate("collection")

    def pytest_deselected(self, items):
        if self.invalid:
            return
        try:
            self.deselected = _integer(self.deselected + len(items), self.max_items, "deselected count")
        except (ValueError, TypeError, AttributeError, OverflowError):
            self._invalidate("collection")

    def pytest_collectreport(self, report):
        if self.invalid:
            return
        try:
            outcome = getattr(report, "outcome", None)
            gate.require(outcome in events.OUTCOMES, "invalid collection report outcome")
            if outcome == "failed":
                self.collection_errors = _integer(self.collection_errors + 1, self.max_items, "collection error count")
        except (ValueError, TypeError, AttributeError, OverflowError):
            self._invalidate("collection")

    def pytest_runtest_logreport(self, report):
        if self.invalid:
            return
        try:
            # Successful infrastructure phases are timing observations,
            # even though they are not outcome-event records.
            if events._is_subtest(report):
                return
            phase = getattr(report, "when", None)
            gate.require(phase in PHASES and getattr(report, "outcome", None) in events.OUTCOMES,
                         "invalid phase report")
            duration = _duration_us(getattr(report, "duration", None), self.max_duration)
            gate.require(self.reports < self.max_reports and self.duration + duration <= self.max_duration,
                         "timing phase budget exceeded")
            row = self._row(_path(report))
            row["phase_report_counts"][phase] += 1
            row["phase_duration_us"][phase] += duration
            self.reports += 1
            self.duration += duration
        except (ValueError, TypeError, AttributeError, OverflowError):
            self._invalidate("phase")

    def profile(self, exitstatus):
        gate.require(self.invalid is None, "timing recorder unavailable")
        elapsed = (self.clock() - self.start) // 1000
        value = gate.seal(SCHEMA, _payload(
            self.source, self.version, self.collection_finished, self.deselected,
            self.collection_errors, int(exitstatus), elapsed,
            [copy.deepcopy(self.rows[path]) for path in sorted(self.rows)], copy.deepcopy(self.unknown)))
        validate(value, value["sha256"])
        return value

    def pytest_sessionfinish(self, session, exitstatus):
        if self.invalid:
            print("issue160 timing unavailable: " + self.invalid, file=sys.stderr)
            return
        try:
            events._check_target(self.target, session.config.rootpath)
            gate.write_json(self.target, self.profile(exitstatus))
        except (OSError, ValueError, TypeError, RuntimeError, OverflowError):
            # Diagnostics must not change the original test exit status.
            print("issue160 timing unavailable: publication", file=sys.stderr)


def pytest_addoption(parser):
    group = parser.getgroup("issue160 operational timing")
    group.addoption("--issue160-timing-profile", action="store", default=None,
                    help="Optional private per-file phase timing profile outside the checkout.")
    group.addoption("--issue160-timing-source", action="store", default=None,
                    help="Optional full source commit label for the timing profile.")


def pytest_configure(config):
    target = config.getoption("issue160_timing_profile")
    if target is None:
        return
    try:
        # Parallel workers and rerun plugins may produce different
        # denominators. Do not silently interpret distributed reports as
        # serial timing. The planner also checks phase/collection coverage.
        parallel = getattr(config.option, "numprocesses", None)
        gate.require(not hasattr(config, "workerinput") and parallel in (None, 0, "0"),
                     "distributed timing unavailable")
        target = Path(target).absolute()
        events._check_target(target, config.rootpath)
        recorder = TimingRecorder(target, config.getoption("issue160_timing_source"))
        config.pluginmanager.register(recorder, "issue160-file-timing-recorder")
    except (OSError, ValueError, TypeError, RuntimeError):
        print("issue160 timing unavailable: configuration", file=sys.stderr)
