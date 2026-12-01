"""Synthetic citation workflow acceptance against a clean approved wheel.

Run from a trusted development checkout with test dependencies, using the
canonical synthetic native fixtures as the reference implementation. Every
operator command runs in the separate approved installed interpreter, with
isolated Python imports and a disposable working directory. No real study
inputs, model credentials, network model calls or patient data are accepted.

This is source-versus-installed software acceptance, not independent
clinical validation or installed byte authenticity. Only run trusted wheels
and source code on an isolated test host. The process-group cleanup is not a
network sandbox or general untrusted-code sandbox.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

from . import issue160_integration_gate as gate
from . import issue160_installed_acceptance as existing
from . import offline_release

SCHEMA = "issue160-citation-wheel-acceptance/1"
ROOT = Path(__file__).resolve().parents[1]
SCOPES = ("matched", "protected")
MODULE_PREFIX = "caeval.citation_retained_detached_workflow_"
MODULES = {
    "inventory": MODULE_PREFIX + "capabilities_cli",
    "intake": MODULE_PREFIX + "intake_cli",
    "dossier": MODULE_PREFIX + "cli",
    "review": MODULE_PREFIX + "review_cli",
    "continuity": MODULE_PREFIX + "continuity_cli",
}
IMPORT_PROBE = """
import importlib, json, pathlib, sys
modules = ['caeval', *sys.argv[1:]]
print(json.dumps({
    'prefix': str(pathlib.Path(sys.prefix).resolve()),
    'isolated': bool(sys.flags.isolated),
    'origins': {name: str(pathlib.Path(importlib.import_module(name).__file__).resolve())
                for name in modules},
}, sort_keys=True))
"""
MAX_TIMEOUT = 600
MAX_RECEIPT_BYTES = 16 * 1024 * 1024
FLAGS = (
    "clinical_validation", "independent_scientific_validation",
    "installed_file_authenticity_verified", "network_isolation_established",
    "actual_hospital_acceptance", "full_repository_ci_verified",
    "decision_grade", "deployment_authorized",
)
LIMITATIONS = (
    "The source checkout provides synthetic fixtures and expected software calculations; this is not an independent clinical oracle.",
    "Every selected installed operator command runs outside the source checkout under isolated Python imports.",
    "A receipt digest and an approved wheel manifest do not authenticate installed executable bytes.",
    "A passed rehearsal does not establish network isolation, actual provider execution, clinical validation, or deployment authorization.",
)


class Refusal(gate.GateError):
    """Fixed diagnostic identifier, never raw clinical contents or paths."""


def _same(actual, expected, message):
    gate.require(gate.canonical(actual) == gate.canonical(expected), message)


def _timeout(value):
    gate.require(type(value) is int and 1 <= value <= MAX_TIMEOUT, "invalid citation stage timeout")
    return value


def _inside(path, parent):
    return path == parent or parent in path.parents


def _document(path):
    # The canonical private reader rejects links, public files, duplicates,
    # nonfinite JSON and changed descriptors; the extra limit is a small
    # acceptance-fixture bound, not a limit on the general research workflow.
    from caeval import citation_private_directory as private
    value = private.read_private_file(path)
    gate.require(len(gate.canonical(value)) <= MAX_RECEIPT_BYTES, "citation acceptance receipt exceeds limit")
    return value


def _put(path, value):
    from caeval import citation_private_directory as private
    private.write_private_file(path, value)
    return path


def _manifest(path, expected_index, expected_files):
    gate.require(path.is_dir() and not path.is_symlink(), "installed citation directory unavailable")
    expected = {"index.json", *(role + ".json" for role in expected_files)}
    gate.require({item.name for item in path.iterdir()} == expected, "installed citation member roster differs")
    _same(_document(path / "index.json"), expected_index, "installed citation index differs from source")
    for role, value in expected_files.items():
        _same(_document(path / (role + ".json")), value, "installed citation member differs from source")


def _stdout(path):
    raw = existing._read(path)
    gate.require(bool(raw), "installed citation stdout missing")
    return existing._json(raw)


class Runner:
    """Fixed installed interpreter, bounded time, no inherited API keys."""

    def __init__(self, interpreter, installed, root, timeout):
        self.interpreter = Path(interpreter).absolute()
        self.installed = Path(installed).resolve(strict=True)
        self.root = Path(root).resolve(strict=True)
        self.timeout = _timeout(timeout)
        gate.require(os.name == "posix", "POSIX citation acceptance required")
        gate.require(self.interpreter == self.installed / "venv" / "bin" / "python" and
                     self.interpreter.is_file(), "approved installed interpreter required")
        gate.require(not _inside(self.root, ROOT) and not _inside(self.root, self.installed),
                     "disposable execution directory must be outside source and install")
        self.sequence = 0

    def execute(self, args):
        self.sequence += 1
        work = self.root / ("command-%04d" % self.sequence)
        work.mkdir(mode=0o700)
        stdout, stderr = work / "stdout", work / "stderr"
        with stdout.open("xb") as out, stderr.open("xb") as err:
            process = subprocess.Popen(
                [str(self.interpreter), "-I", "-B", *map(str, args)],
                cwd=work, env=existing._environment(work), stdin=subprocess.DEVNULL,
                stdout=out, stderr=err, start_new_session=True,
            )
            try:
                code = process.wait(timeout=self.timeout)
            except subprocess.TimeoutExpired as exc:
                raise Refusal("installed citation command timed out") from exc
            finally:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
        # Output is only used for metadata, never emitted as operator logs.
        # The approved executable is trusted; this does not bound disk writes
        # while it is running or sandbox other filesystem access.
        gate.require(stdout.stat().st_size <= existing.MAX_OUTPUT and
                     stderr.stat().st_size <= existing.MAX_OUTPUT,
                     "installed citation command output exceeds limit")
        return code, stdout, stderr

    def probe(self):
        names = ["caeval", *MODULES.values()]
        code, stdout, stderr = self.execute(["-c", IMPORT_PROBE, *MODULES.values()])
        gate.require(code == 0 and stderr.stat().st_size == 0, "installed citation import probe failed")
        value = _stdout(stdout)
        gate.fields(value, ("prefix", "isolated", "origins"))
        gate.require(value["isolated"] is True and
                     Path(value["prefix"]).resolve(strict=True) == self.installed / "venv",
                     "installed citation interpreter prefix differs")
        gate.require(isinstance(value["origins"], dict) and set(value["origins"]) == set(names),
                     "installed citation module origin roster differs")
        for path in value["origins"].values():
            origin = Path(path).resolve(strict=True)
            gate.require(origin.is_file() and _inside(origin, self.installed / "venv") and
                         not _inside(origin, ROOT), "citation module imported outside approved installation")
        # No local paths in the retained report.
        return tuple(sorted(names))

    def command(self, module, action, args, expected, *, directory=None, files=None):
        gate.require(module in MODULES, "unknown citation acceptance module")
        code, stdout, stderr = self.execute(["-m", MODULES[module], action, *args])
        gate.require(code == 0 and stderr.stat().st_size == 0, "installed citation command failed")
        key = "software_inventory_only" if module == "inventory" else "research_only"
        _same(_stdout(stdout), {"schema": expected["schema"], "sha256": expected["sha256"], key: True},
              "installed citation stdout differs from expected metadata")
        if directory is not None:
            gate.require(files is not None, "expected directory members required")
            _manifest(directory, expected, files)
        else:
            gate.require(files is None, "unexpected file roster for a receipt")
            target = Path(args[args.index("--out") + 1])
            _same(_document(target), expected, "installed citation receipt differs from source")
        return expected["sha256"]

    def refuse(self, module, action, args, target):
        gate.require(module in MODULES, "unknown citation refusal module")
        gate.require(not target.exists() and not target.is_symlink(), "fresh refusal target required")
        code, stdout, stderr = self.execute(["-m", MODULES[module], action, *args])
        gate.require(code == 2 and stdout.stat().st_size == 0 and stderr.stat().st_size > 0,
                     "installed citation command did not refuse as expected")
        gate.require(not target.exists() and not target.is_symlink(), "refused citation command published output")


def _fixture(scope):
    """Reuse the existing synthetic native fixture; never accept input paths."""
    gate.require(scope in SCOPES, "unknown synthetic citation scope")
    from caeval import citation_retained_study_bundle as bundle
    from caeval import citation_retained_study_export as export
    from tests_unit.test_citation_retained_study_bundle import prepare, snapshot

    common, refs, separation_pin, _ = prepare(scope, selected=["group_integrity"])
    old = snapshot(common, dict(refs, evidence=[]), separation_pin)
    new = snapshot(common, refs, separation_pin)
    values = []
    for item in (old, new):
        native = export.export(*common, item["reference_inputs"], item["attachment"],
                               item["attachment_sha256"], item["result"], item["result_sha256"])
        index = native["index"]
        values.append((index, index["sha256"], native["files"]))
    change = bundle.compare_references(*common, old, new)
    return values, change


def _selection(snapshots, change, computation, anchor, *, optional=True):
    # Old -> new and repeated old -> new have exactly the same selected
    # native change. Reverse direction is deliberately not selected.
    changes = {i: change for i in range(len(snapshots) - 1) if optional and i % 2 == 0}
    return {
        "snapshot_index_sha256s": [item[1] for item in snapshots],
        "native_change_sha256s": [changes[i]["sha256"] if i in changes else None
                                  for i in range(len(snapshots) - 1)],
        "joint_spec_sha256": computation["sha256"] if optional else None, "expected_checkpoint": anchor,
    }, changes


PHASE_STAGES = (
    "freeze-source", "derive-intake", "inspect-intake", "replay-source",
    "build-dossier", "verify-dossier", "review", "verify-review",
    "brief-overview", "verify-brief-overview", "brief-complete", "verify-brief-complete",
)
SELECTION_PHASE_STAGES = PHASE_STAGES[:8]
SCOPE_STAGES = (
    *("initial-" + name for name in PHASE_STAGES),
    *("extended-" + name for name in PHASE_STAGES),
    "compare-continuity", "verify-continuity",
    *("unselected-" + name for name in SELECTION_PHASE_STAGES),
    "strict-selection-change-refused", "disclose-selection-change", "verify-selection-change",
    "wrong-index-refused", "wrong-plan-refused", "wrong-review-receipt-refused",
    "wrong-brief-mode-refused", "extra-member-refused", "tampered-member-refused",
)
REFUSALS = (
    "strict-selection-change-refused", "wrong-index-refused", "wrong-plan-refused",
    "wrong-review-receipt-refused", "wrong-brief-mode-refused",
    "extra-member-refused", "tampered-member-refused",
)


def _record(rows, name, pin=None):
    if pin is None:
        gate.require(name in REFUSALS, "unexpected acceptance refusal")
    else:
        gate._digest(pin)
        gate.require(name not in REFUSALS, "refusal cannot carry a passing receipt")
    rows.append({"stage": name, "state": "expected_refusal" if pin is None else "passed",
                 "receipt_sha256": pin})


class Scope:
    def __init__(self, runner, root, scope):
        from caeval import citation_private_directory as private
        from caeval import citation_retained_study_bundle_cli as native
        from caeval import citation_retained_detached_joint_diagnostic as joint
        self.runner, self.root, self.scope = runner, root, scope
        self.rows = []
        self.native, self.change = _fixture(scope)
        self.computation = joint.freeze_spec(0, 0)
        self.exports = []
        for i, (index, _, files) in enumerate(self.native):
            path = root / ("native-%d" % i)
            private.publish_indexed_directory(path, files, index, native.MAX_DIRECTORY_BYTES)
            self.exports.append(path)
        self.change_path = _put(root / "retained-change.json", self.change)
        self.joint_path = _put(root / "retained-joint.json", self.computation)

    def call(self, name, module, action, args, expected, *, directory=None, files=None):
        pin = self.runner.command(module, action, args, expected, directory=directory, files=files)
        _record(self.rows, name, pin)

    def phase(self, phase, positions, anchor, *, optional=True, briefs=True):
        from caeval import citation_retained_detached_workflow_intake as intake
        from caeval import citation_retained_detached_workflow as workflow
        from caeval import citation_retained_detached_workflow_review as review
        from caeval import citation_retained_detached_workflow_review_brief as brief

        work = self.root / phase
        work.mkdir(mode=0o700)
        snapshots = [self.native[i] for i in positions]
        selection, changes = _selection(snapshots, self.change, self.computation, anchor, optional=optional)
        computation = self.computation if optional else None
        source = intake.freeze_spec(selection)
        raw = _put(work / "selection.json", selection)
        source_path = work / "source.json"
        self.call(phase + "-freeze-source", "intake", "freeze-source",
                  ["--spec", str(raw), "--out", str(source_path)], source)
        # Expected pins come from source calculations, not from whatever
        # the installed subprocess claims in its output.
        source_args = ["--source-spec", str(source_path), "--source-spec-pin", source["sha256"]]
        transport = []
        for i in positions:
            transport += ["--snapshot-dir", str(self.exports[i])]
        for i in changes:
            transport += ["--native-change", str(i + 1), str(self.change_path)]
        if optional:
            transport += ["--joint-spec", str(self.joint_path)]
        index, files = intake.derive(source, source["sha256"], snapshots,
                                     joint_spec=computation, native_changes=changes)
        preparation = work / "intake"
        self.call(phase + "-derive-intake", "intake", "derive",
                  [*source_args, *transport, "--out-dir", str(preparation)], index,
                  directory=preparation, files=files)
        retained_index = _put(work / "retained-intake-index.json", index)
        intake_args = [*source_args, "--intake-dir", str(preparation), "--intake-index-pin", index["sha256"]]
        inspected = intake.inspect(index, index["sha256"], source, source["sha256"], files)
        self.call(phase + "-inspect-intake", "intake", "inspect-intake",
                  [*intake_args, "--out", str(work / "intake-inspection.json")], inspected)
        replayed = intake.replay(source, source["sha256"], snapshots, index["sha256"],
                                 joint_spec=computation, native_changes=changes, retained_index=index)
        self.call(phase + "-replay-source", "intake", "replay-source",
                  [*source_args, *transport, "--intake-index-pin", index["sha256"],
                   "--retained-intake-index", str(retained_index), "--out", str(work / "source-replay.json")],
                  replayed)
        dossier, members = intake.build_dossier(index, index["sha256"], source, source["sha256"], files)
        directory = work / "dossier"
        self.call(phase + "-build-dossier", "intake", "build-dossier",
                  [*intake_args, "--out-dir", str(directory)], dossier, directory=directory, files=members)
        frozen = files["plan"]
        plan_path = _put(work / "retained-plan.json", frozen)
        values = (dossier, dossier["sha256"], frozen, frozen["sha256"], members)
        args = ["--plan", str(plan_path), "--plan-pin", frozen["sha256"],
                "--dossier-dir", str(directory), "--index-pin", dossier["sha256"]]
        verified = workflow.verify(*values)
        self.call(phase + "-verify-dossier", "dossier", "verify",
                  [*args, "--out", str(work / "verified.json")], verified)
        reviewed = review.review(*values)
        review_path = work / "review.json"
        self.call(phase + "-review", "review", "review", [*args, "--out", str(review_path)], reviewed)
        self.call(phase + "-verify-review", "review", "verify",
                  [*args, "--receipt", str(review_path), "--receipt-pin", reviewed["sha256"],
                   "--out", str(work / "review-verified.json")], reviewed)
        for mode in brief.MODES if briefs else ():
            expected = brief.brief(*values, mode=mode)
            target = work / ("brief-" + mode + ".json")
            self.call(phase + "-brief-" + mode, "review", "brief",
                      [*args, "--view-mode", mode, "--out", str(target)], expected)
            self.call(phase + "-verify-brief-" + mode, "review", "verify-brief",
                      [*args, "--view-mode", mode, "--receipt", str(target),
                       "--receipt-pin", expected["sha256"],
                       "--out", str(work / ("verified-brief-" + mode + ".json"))], expected)
        return values, args, directory, reviewed

    @staticmethod
    def _prefixed(side, args):
        result = []
        for i in range(0, len(args), 2):
            result += ["--" + side + "-" + args[i][2:], args[i + 1]]
        return result


    def selection_change(self, old, a):
        from caeval import citation_retained_detached_workflow_continuity as continuity

        changed, b, _, reviewed = self.phase("unselected", (0, 1), None, optional=False, briefs=False)
        gate.require(reviewed["payload"]["coverage"]["joint_diagnostic_domain_view_status_counts"]["not_selected"] > 0,
                     "synthetic unselected joint analysis was hidden")
        flags = [*self._prefixed("previous", a), *self._prefixed("current", b)]
        target = self.root / "strict-selection-change.json"
        self.runner.refuse("continuity", "compare", [*flags, "--out", str(target)], target)
        _record(self.rows, "strict-selection-change-refused")
        expected = continuity.compare(*old, *changed, selection_mode="disclose_changes")
        p = expected["payload"]
        gate.require(p["selection_change_requires_operator_review"] is True and
                     p["entire_declared_history_prefix_preserved"] is True and
                     p["joint_specification_selection_status"] == "no_longer_selected" and
                     p["native_exact_selection_status_counts"]["no_longer_selected"] == 1,
                     "synthetic selection change was not disclosed")
        receipt = self.root / "disclosed-selection-change.json"
        args = [*flags, "--selection-mode", "disclose_changes"]
        self.call("disclose-selection-change", "continuity", "compare",
                  [*args, "--out", str(receipt)], expected)
        self.call("verify-selection-change", "continuity", "verify",
                  [*args, "--receipt", str(receipt), "--receipt-pin", expected["sha256"],
                   "--out", str(self.root / "verified-selection-change.json")], expected)

    def run(self):
        from caeval import citation_retained_detached_workflow_continuity as continuity
        old, a, _, first_review = self.phase("initial", (0, 1), None)
        anchor = {"position": 2, "checkpoint_sha256": first_review["payload"]["latest_checkpoint_sha256"]}
        new, b, directory, new_review = self.phase("extended", (0, 1, 0, 1), anchor)
        expected = continuity.compare(*old, *new)
        args = [*self._prefixed("previous", a), *self._prefixed("current", b)]
        receipt = self.root / "continuity.json"
        self.call("compare-continuity", "continuity", "compare",
                  [*args, "--out", str(receipt)], expected)
        self.call("verify-continuity", "continuity", "verify",
                  [*args, "--receipt", str(receipt), "--receipt-pin", expected["sha256"],
                   "--out", str(self.root / "continuity-verified.json")], expected)
        gate.require(expected["payload"]["appended_revisited_index_count"] == 2 and
                     expected["payload"]["new_distinct_index_commitment_count"] == 0,
                     "synthetic history did not preserve repeated index distinction")

        self.selection_change(old, a)
        for option, name in (("--index-pin", "wrong-index-refused"), ("--plan-pin", "wrong-plan-refused")):
            invalid = list(b)
            invalid[invalid.index(option) + 1] = "0" * 64
            target = self.root / (name + ".json")
            self.runner.refuse("review", "review", [*invalid, "--out", str(target)], target)
            _record(self.rows, name)
        target = self.root / "wrong-review-receipt.json"
        review_path = self.root / "extended" / "review.json"
        self.runner.refuse("review", "verify", [
            *b, "--receipt", str(review_path), "--receipt-pin", "0" * 64, "--out", str(target),
        ], target)
        _record(self.rows, "wrong-review-receipt-refused")
        target = self.root / "wrong-brief-mode.json"
        brief_path = self.root / "extended" / "brief-complete.json"
        complete = _document(brief_path)
        self.runner.refuse("review", "verify-brief", [
            *b, "--receipt", str(brief_path), "--receipt-pin", complete["sha256"],
            "--view-mode", "overview", "--out", str(target),
        ], target)
        _record(self.rows, "wrong-brief-mode-refused")
        extra = directory / "unselected.json"
        _put(extra, {"synthetic_unselected": True})
        target = self.root / "extra-member.json"
        self.runner.refuse("review", "review", [*b, "--out", str(target)], target)
        _record(self.rows, "extra-member-refused")
        extra.unlink()
        gate.require(new_review["payload"]["declared_snapshot_count"] == 4,
                     "installed extended review denominator differs")
        # Tamper only with the disposable generated package, not the
        # independently held source expectations or approved installation.
        member = directory / "report.json"
        member.unlink()
        _put(member, {"synthetic_tamper": True})
        target = self.root / "tampered-member.json"
        self.runner.refuse("review", "review", [*b, "--out", str(target)], target)
        _record(self.rows, "tampered-member-refused")
        return {"scope": self.scope, "stages": self.rows}


def validate(receipt, pin):
    p = gate.open_envelope(receipt, SCHEMA, pin)
    gate.fields(p, ("release_id", "source_commit", "version", "stage_timeout_seconds",
                    "installed_module_names", "interface_inventory_sha256",
                    "scopes", "all_synthetic_stages_passed", "approved_bundle_rechecked",
                    "source_checkout_used_as_synthetic_reference", *FLAGS, "limitations"))
    gate._digest(p["release_id"])
    gate._oid(p["source_commit"], "sha1")
    gate.require(isinstance(p["version"], str) and 0 < len(p["version"]) <= 128 and
                 all(c.isascii() and (c.isalnum() or c in ".+-!_") for c in p["version"]),
                 "invalid citation release version")
    _timeout(p["stage_timeout_seconds"])
    _same(p["installed_module_names"], sorted(["caeval", *MODULES.values()]), "installed module roster differs")
    gate._digest(p["interface_inventory_sha256"])
    gate.require(p["approved_bundle_rechecked"] is True and
                 p["source_checkout_used_as_synthetic_reference"] is True and
                 p["all_synthetic_stages_passed"] is True and all(p[k] is False for k in FLAGS),
                 "unsupported citation acceptance claim")
    _same(p["limitations"], list(LIMITATIONS), "citation acceptance limitations differ")
    gate.require(isinstance(p["scopes"], list) and len(p["scopes"]) == len(SCOPES),
                 "citation acceptance scope roster differs")
    for scope, row in zip(SCOPES, p["scopes"]):
        gate.fields(row, ("scope", "stages"))
        gate.require(row["scope"] == scope and isinstance(row["stages"], list) and
                     len(row["stages"]) == len(SCOPE_STAGES), "citation acceptance stage roster differs")
        for name, stage in zip(SCOPE_STAGES, row["stages"]):
            gate.fields(stage, ("stage", "state", "receipt_sha256"))
            gate.require(stage["stage"] == name, "citation acceptance stage order differs")
            if name in REFUSALS:
                gate.require(stage["state"] == "expected_refusal" and stage["receipt_sha256"] is None,
                             "citation expected refusal differs")
            else:
                gate.require(stage["state"] == "passed", "citation acceptance stage not passed")
                gate._digest(stage["receipt_sha256"])
        pins = {stage["stage"]: stage["receipt_sha256"] for stage in row["stages"]}
        for phase in ("initial", "extended", "unselected"):
            gate.require(pins[phase + "-review"] == pins[phase + "-verify-review"],
                         "citation review replay commitment differs")
        for phase in ("initial", "extended"):
            for mode in ("overview", "complete"):
                gate.require(pins[phase + "-brief-" + mode] == pins[phase + "-verify-brief-" + mode],
                             "citation brief replay commitment differs")
        for first, checked in (("compare-continuity", "verify-continuity"),
                               ("disclose-selection-change", "verify-selection-change")):
            gate.require(pins[first] == pins[checked], "citation continuity replay commitment differs")
    return p


def _check_source_checkout(source_commit):
    """Refuse tracked edits to the trusted source fixture/reference code.

    This is a local checkout consistency check, not source authentication.
    Generated ignored build files may exist. Untracked code or compromised
    local executables are outside the assurance of this check.
    """
    gate._oid(source_commit, "sha1")
    gate.require(sys.flags.optimize == 0, "source fixture assertions must remain enabled")
    observed = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                              capture_output=True, text=True, timeout=10).stdout.strip()
    gate.require(observed == source_commit, "synthetic source checkout commit differs")
    changed = subprocess.run(
        ["git", "diff", "--no-ext-diff", "--no-textconv", "--quiet", source_commit,
         "--", "caeval", "tests_unit", "tools"],
        cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, timeout=30,
    )
    gate.require(changed.returncode == 0, "tracked synthetic source checkout differs")


def run(bundle, release_id, installed, source_commit, timeout=120, *, confirmed=False):
    from caeval import citation_retained_detached_workflow_capabilities as inventory
    gate.require(confirmed is True, "explicit trusted synthetic release approval required")
    gate.require(os.name == "posix", "POSIX citation acceptance required")
    gate._digest(release_id)
    gate._oid(source_commit, "sha1")
    _timeout(timeout)
    # Reject an installation/checkout mismatch before executing installed code.
    manifest = offline_release.verify(bundle, release_id)
    gate.require(manifest["source_commit"] == source_commit, "approved citation source commit differs")
    _check_source_checkout(source_commit)
    check = offline_release.check_install(bundle, release_id, installed)
    gate.require(check["source_commit"] == source_commit and check["rechecked"] is True,
                 "approved citation installation differs")
    installed = Path(installed).resolve(strict=True)
    interpreter = installed / "venv" / "bin" / "python"
    with tempfile.TemporaryDirectory(prefix="issue160-citation-wheel-") as temp:
        root = Path(temp).resolve()
        runner = Runner(interpreter, installed, root, timeout)
        modules = runner.probe()
        expected = inventory.inspect()
        inventory_pin = runner.command("inventory", "inspect", ["--out", str(root / "inventory.json")], expected)
        runner.command("inventory", "verify", ["--receipt", str(root / "inventory.json"),
                       "--receipt-pin", inventory_pin, "--out", str(root / "inventory-verified.json")], expected)
        rows = []
        for scope in SCOPES:
            work = root / scope
            work.mkdir(mode=0o700)
            rows.append(Scope(runner, work, scope).run())
    result = gate.seal(SCHEMA, {
        "release_id": release_id, "source_commit": source_commit, "version": manifest["version"],
        "stage_timeout_seconds": timeout, "installed_module_names": list(modules),
        "interface_inventory_sha256": inventory_pin, "scopes": rows,
        "all_synthetic_stages_passed": True, "approved_bundle_rechecked": True,
        "source_checkout_used_as_synthetic_reference": True, **{k: False for k in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    validate(result, result["sha256"])
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle", type=Path, required=True)
    p.add_argument("--approve-release", required=True)
    p.add_argument("--installed", type=Path, required=True)
    p.add_argument("--source-commit", required=True)
    p.add_argument("--stage-timeout", type=int, default=120)
    p.add_argument("--confirm-trusted-wheels", action="store_true", required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args(argv)
    try:
        gate.require(not a.output.exists() and not a.output.is_symlink(), "fresh citation output required")
        target = a.output.resolve()
        for parent in (ROOT, a.bundle.resolve(strict=True), a.installed.resolve(strict=True)):
            gate.require(not _inside(target, parent), "citation output must be outside source and release directories")
        value = run(a.bundle, a.approve_release, a.installed, a.source_commit, a.stage_timeout,
                    confirmed=a.confirm_trusted_wheels)
        gate.write_json(a.output, value)
        print(json.dumps({"schema": value["schema"], "sha256": value["sha256"],
                          "synthetic_acceptance_only": True}, sort_keys=True))
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError,
            ImportError, RecursionError, subprocess.SubprocessError):
        print("Installed citation acceptance refused; no release or clinical conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
