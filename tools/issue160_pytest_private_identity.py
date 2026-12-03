"""Opt-in private pytest identity/outcome observation for controlled rehearsals.

Identifiers are HMACs of exact pytest node IDs under an operator-held
32-byte secret. They are pseudonyms, not anonymized data or attestations.
No key, node ID, parameter value, exception, captured output or subtest
description is retained. The same key and exact source label are required
for comparisons. Subtest reports are counted by outcome within their
parent item; their individual identities and ordering are not established.
The plugin does not change collection, execution, or exit status.
"""
from __future__ import annotations

import copy
import hashlib
import hmac
import os
import stat
from pathlib import Path
import sys

from . import issue160_integration_gate as gate
from . import issue160_pytest_event_junit as events
from . import issue160_pytest_timing as timing

SCHEMA = "issue160-private-pytest-identities/1"
MAX_ITEMS = 50_000
MAX_SUBTESTS = 100_000
MAX_NODE_BYTES = 16_384
KEY_BYTES = 32
PHASES = timing.PHASES
OUTCOMES = ("passed", "failed", "skipped")
FLAGS = (
    "all_repository_tests_selected", "execution_attested",
    "individual_subtest_identities_established", "clinical_qualification_established",
)
LIMITATIONS = (
    "Keyed identifiers are private linkable pseudonyms and are not anonymous.",
    "The source commit is a supplied label, not an execution attestation.",
    "Ordinary setup, call and teardown report outcomes are retained, including whether pytest marked them xfail.",
    "Subtests are counted by outcome within their parent item; individual subtest identities and ordering are not retained.",
    "Repeated or unassociated ordinary phase reports refuse the diagnostic; distributed execution is unsupported.",
    "Matching identity and report observations do not establish clinical validity, equivalent environments or exhaustive repository selection.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _key(value):
    gate.require(type(value) is bytes and len(value) == KEY_BYTES, "exact private identity key required")
    return value


def read_private_key(path):
    """Read an existing owner-only random key, not a password or public salt."""
    path = Path(path)
    gate.require(not path.is_symlink() and path.is_file(), "regular private key file required")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) |
                 getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        gate.require(stat.S_ISREG(info.st_mode) and info.st_size == KEY_BYTES,
                     "exact regular private key file required")
        if os.name == "posix":
            gate.require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) & 0o077 == 0,
                         "private key must be owner-only")
        return _key(handle.read(KEY_BYTES + 1))


def key_commitment(key):
    return hmac.new(_key(key), b"issue160-key-commitment-v1", hashlib.sha256).hexdigest()


def identity(key, nodeid):
    gate.require(isinstance(nodeid, str) and nodeid, "invalid pytest identity")
    gate.require(len(nodeid) <= MAX_NODE_BYTES, "pytest identity exceeds budget")
    raw = nodeid.encode("utf-8")
    gate.require(len(raw) <= MAX_NODE_BYTES, "pytest identity exceeds budget")
    return hmac.new(_key(key), b"issue160-nodeid-v1\0" + raw, hashlib.sha256).hexdigest()


def _file(report):
    path = events._path(report)
    gate.require(path is not None, "unlocated private test identity")
    return path


def _outcome(report):
    outcome = getattr(report, "outcome", None)
    gate.require(outcome in OUTCOMES, "unsupported private report outcome")
    # Retain presence of the marker only, never its explanatory text.
    return {"outcome": outcome, "xfail_marker_present": hasattr(report, "wasxfail")}


def _subtest_counts():
    return {outcome: {"ordinary": 0, "xfail_marked": 0} for outcome in OUTCOMES}


def _row(path, token):
    return {"path": path, "identity_hmac_sha256": token,
            "phases": dict.fromkeys(PHASES), "subtest_counts": _subtest_counts()}


def _phase(value):
    if value is not None:
        gate.fields(value, ("outcome", "xfail_marker_present"))
        gate.require(value["outcome"] in OUTCOMES and type(value["xfail_marker_present"]) is bool,
                     "invalid retained phase observation")


def _counts(rows):
    phases = {phase: {outcome: 0 for outcome in OUTCOMES} for phase in PHASES}
    subtests = _subtest_counts()
    for row in rows:
        for phase in PHASES:
            value = row["phases"][phase]
            if value is not None:
                phases[phase][value["outcome"]] += 1
        for outcome in OUTCOMES:
            for marker in ("ordinary", "xfail_marked"):
                subtests[outcome][marker] += row["subtest_counts"][outcome][marker]
    gate.require(sum(sum(row.values()) for row in subtests.values()) <= MAX_SUBTESTS,
                 "private subtest budget exceeded")
    return phases, subtests


def _payload(source, version, commitment, finished, deselected, errors, status, rows):
    phases, subtests = _counts(rows)
    return {
        "source_commit_label": source, "python_version": version, "key_commitment": commitment,
        "collection_finished": finished, "deselected_item_count": deselected,
        "collection_error_report_count": errors, "pytest_exit_status": status,
        "collected_item_count": len(rows),
        "phase_outcome_counts": phases, "subtest_outcome_counts": subtests,
        "items": rows, "private_custody_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    }


def validate(value, pin):
    p = gate.open_envelope(value, SCHEMA, pin)
    gate.fields(p, ("source_commit_label", "python_version", "key_commitment", "collection_finished",
                    "deselected_item_count", "collection_error_report_count", "pytest_exit_status",
                    "collected_item_count", "phase_outcome_counts", "subtest_outcome_counts", "items",
                    "private_custody_required", *FLAGS, "limitations"))
    source = timing._source(p["source_commit_label"])
    gate.require(source is not None, "exact source label required")
    version = timing._version(p["python_version"])
    commitment = gate._digest(p["key_commitment"])
    gate.require(type(p["collection_finished"]) is bool, "invalid collection flag")
    deselected = timing._integer(p["deselected_item_count"], MAX_ITEMS, "deselected count")
    errors = timing._integer(p["collection_error_report_count"], MAX_ITEMS, "collection error count")
    status = timing._integer(p["pytest_exit_status"], 255, "pytest exit status")
    rows = p["items"]
    gate.require(isinstance(rows, list) and len(rows) <= MAX_ITEMS, "private item roster exceeds limit")
    tokens = []
    for row in rows:
        gate.fields(row, ("path", "identity_hmac_sha256", "phases", "subtest_counts"))
        path = gate._path(row["path"])
        gate.require(path.startswith("tests_unit/") and path.endswith(".py"), "unsupported identity path")
        tokens.append(gate._digest(row["identity_hmac_sha256"]))
        gate.fields(row["phases"], PHASES)
        for phase in PHASES:
            _phase(row["phases"][phase])
        gate.fields(row["subtest_counts"], OUTCOMES)
        for count in row["subtest_counts"].values():
            gate.fields(count, ("ordinary", "xfail_marked"))
            for n in count.values():
                timing._integer(n, MAX_SUBTESTS, "subtest count")
        phases = row["phases"]
        gate.require(phases["call"] is None or
                     (phases["setup"] is not None and phases["setup"]["outcome"] == "passed"),
                     "call report without successful setup")
    same(tokens, sorted(set(tokens)), "private identity roster duplicated or not sorted")
    same(p, _payload(source, version, commitment, p["collection_finished"], deselected, errors, status, rows),
         "private identity accounting or authority differs")
    return p


class Recorder:
    def __init__(self, target, key, source):
        self.target = Path(target)
        self.key = _key(key)
        self.source = timing._source(source)
        gate.require(self.source is not None, "exact source label required")
        self.version = "%d.%d" % sys.version_info[:2]
        self.max_items = MAX_ITEMS
        self.max_subtests = MAX_SUBTESTS
        self.items = {}
        self.finished = False
        self.deselected = self.errors = self.subtests = 0
        self.invalid = None

    def _invalidate(self, reason):
        self.invalid = reason
        self.items.clear()

    def pytest_collection_finish(self, session):
        if self.invalid:
            return
        try:
            gate.require(not self.finished and len(session.items) <= self.max_items,
                         "private identity collection refused")
            for item in session.items:
                token = identity(self.key, item.nodeid)
                gate.require(token not in self.items, "duplicate collected identity")
                self.items[token] = _row(_file(item), token)
            self.finished = True
        except (ValueError, TypeError, AttributeError, UnicodeError, OverflowError):
            self._invalidate("collection")

    def pytest_deselected(self, items):
        if self.invalid:
            return
        try:
            self.deselected = timing._integer(self.deselected + len(items), self.max_items, "deselected count")
        except (ValueError, TypeError, AttributeError):
            self._invalidate("collection")

    def pytest_collectreport(self, report):
        if self.invalid:
            return
        try:
            outcome = getattr(report, "outcome", None)
            gate.require(outcome in OUTCOMES, "invalid collection report")
            if outcome == "failed":
                self.errors = timing._integer(self.errors + 1, self.max_items, "collection errors")
        except (ValueError, TypeError, AttributeError):
            self._invalidate("collection")

    def pytest_runtest_logreport(self, report):
        if self.invalid:
            return
        try:
            token = identity(self.key, report.nodeid)
            gate.require(self.finished and token in self.items, "unassociated private test report")
            row = self.items[token]
            same(_file(report), row["path"], "private test report path differs")
            state = _outcome(report)
            if events._is_subtest(report):
                gate.require(self.subtests < self.max_subtests, "private subtest budget exceeded")
                marker = "xfail_marked" if state["xfail_marker_present"] else "ordinary"
                row["subtest_counts"][state["outcome"]][marker] += 1
                self.subtests += 1
                return
            phase = getattr(report, "when", None)
            gate.require(phase in PHASES and row["phases"][phase] is None,
                         "repeated or invalid private phase report")
            row["phases"][phase] = state
        except (ValueError, TypeError, AttributeError, UnicodeError, OverflowError):
            self._invalidate("phase")

    def profile(self, exitstatus):
        gate.require(self.invalid is None, "private identity recorder unavailable")
        value = gate.seal(SCHEMA, _payload(
            self.source, self.version, key_commitment(self.key), self.finished,
            self.deselected, self.errors, int(exitstatus), [copy.deepcopy(self.items[k]) for k in sorted(self.items)]))
        validate(value, value["sha256"])
        return value

    def pytest_sessionfinish(self, session, exitstatus):
        if self.invalid:
            print("issue160 private identity unavailable: " + self.invalid, file=sys.stderr)
            return
        try:
            events._check_target(self.target, session.config.rootpath)
            gate.write_json(self.target, self.profile(exitstatus))
        except (OSError, ValueError, TypeError, RuntimeError, OverflowError):
            print("issue160 private identity unavailable: publication", file=sys.stderr)


def pytest_addoption(parser):
    group = parser.getgroup("issue160 private identity rehearsal")
    group.addoption("--issue160-identity-profile", action="store", default=None)
    group.addoption("--issue160-identity-key-file", action="store", default=None)
    group.addoption("--issue160-identity-source", action="store", default=None)


def pytest_configure(config):
    target = config.getoption("issue160_identity_profile")
    if target is None:
        return
    try:
        parallel = getattr(config.option, "numprocesses", None)
        gate.require(not hasattr(config, "workerinput") and parallel in (None, 0, "0"),
                     "distributed identity observation refused")
        target = Path(target).absolute()
        events._check_target(target, config.rootpath)
        key_path = Path(config.getoption("issue160_identity_key_file")).absolute()
        root = Path(config.rootpath).resolve(strict=True)
        resolved = key_path.resolve(strict=True)
        gate.require(resolved != root and root not in resolved.parents,
                     "identity key must remain outside source repository")
        key = read_private_key(key_path)
        recorder = Recorder(target, key, config.getoption("issue160_identity_source"))
        config.pluginmanager.register(recorder, "issue160-private-identity-recorder")
    except (OSError, ValueError, TypeError, RuntimeError):
        print("issue160 private identity unavailable: configuration", file=sys.stderr)
