"""Offline end-to-end integration of the detached citation operator workflow.

These are synthetic software fixtures, not a clinical trial or a
hospital acceptance. The actual native receipts, private filesystem
readers, CLI parsers and existing analysis services are used throughout.
The independently retained pins are held by the test operator outside
the newly generated directories. No live model or external credential
is required.
"""
import json

import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_retained_detached_workflow as workflow
from caeval import citation_retained_detached_workflow_cli as dossier_cli
from caeval import citation_retained_detached_workflow_capabilities_cli as capabilities_cli
from caeval import citation_retained_detached_workflow_intake_cli as intake_cli
from caeval import citation_retained_detached_workflow_continuity_cli as continuity_cli
from caeval import citation_retained_detached_workflow_review_cli as review_cli
from caeval import citation_retained_detached_history as history
from caeval import citation_retained_detached_joint_diagnostic as joint
from caeval import citation_retained_study_bundle_cli as native
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_workflow import native_history, reseal


class Operator:
    """Explicit local operator; keep source, pins and derivatives separate."""
    def __init__(self, path, source):
        self.path = path
        self.path.chmod(0o700)
        self.source = source
        self.exports = {}
        self.selected = {}
        for key in ("a", "b"):
            index, _, files = source[key]
            directory = path / ("native-" + key)
            private.publish_indexed_directory(directory, files, index, native.MAX_DIRECTORY_BYTES)
            self.exports[key] = str(directory)
        self.change = self.put("retained-native-change.json", source["change"])
        self.joint = joint.freeze_spec(0, 0)
        self.computation = self.put("retained-joint-spec.json", self.joint)

    def put(self, name, value):
        target = self.path / name
        private.write_private_file(target, value)
        return str(target)

    def read(self, path):
        return private.read_private_file(path)

    def run(self, module, action, args, name, *, directory=False):
        target = self.path / name
        assert module.main([action, *map(str, args),
                            "--out-dir" if directory else "--out", str(target)]) == 0
        marker = target / "index.json" if directory else target
        return str(target), self.read(marker)

    def freeze(self, name, keys, *, anchor=None, exact=True, computation=True):
        changes = [self.source["change"]["sha256"] if exact and (a, b) == ("a", "b") else None
                   for a, b in zip(keys, keys[1:])]
        selection = {
            "snapshot_index_sha256s": [self.source[k][1] for k in keys],
            "native_change_sha256s": changes,
            "joint_spec_sha256": self.joint["sha256"] if computation else None,
            "expected_checkpoint": anchor,
        }
        raw = self.put(name + "-selection.json", selection)
        source_file, frozen = self.run(intake_cli, "freeze-source", ["--spec", raw],
                                       name + "-retained-source.json")
        source_args = ["--source-spec", source_file, "--source-spec-pin", frozen["sha256"]]
        transports = []
        for key in keys:
            transports.extend(("--snapshot-dir", self.exports[key]))
        for i, pin in enumerate(changes, 1):
            if pin is not None:
                transports.extend(("--native-change", str(i), self.change))
        if computation:
            transports.extend(("--joint-spec", self.computation))
        return {"source_args": source_args, "transport_args": transports, "source": frozen}

    def prepare(self, name, selection):
        source_args = selection["source_args"]
        transport_args = selection["transport_args"]
        intake_path, index = self.run(intake_cli, "derive", [*source_args, *transport_args],
                                      name + "-intake", directory=True)
        index_pin = index["sha256"]
        args = [*source_args, "--intake-dir", intake_path, "--intake-index-pin", index_pin]
        _, inspected = self.run(intake_cli, "inspect-intake", args, name + "-intake-inspection.json")
        assert inspected["payload"]["metadata_preflight_and_history_reconciled"]
        assert not inspected["payload"]["source_transports_independently_inspected_in_this_operation"]
        retained_index = self.put(name + "-retained-intake-index.json", index)
        _, replay = self.run(intake_cli, "replay-source",
                             [*source_args, *transport_args, "--retained-intake-index", retained_index,
                              "--intake-index-pin", index_pin], name + "-source-replay.json")
        assert replay["payload"]["source_transports_independently_inspected_in_this_operation"]
        assert replay["payload"]["intake_derivation_reproduced"]
        assert replay["payload"]["workflow_plan_sha256"] == index["payload"]["workflow_plan_sha256"]
        return {"args": args, "index": index, "index_pin": index_pin, "directory": intake_path,
                "selection": selection, "replay": replay}

    def build(self, name, preparation):
        from pathlib import Path
        frozen = self.read(Path(preparation["directory"]) / "plan.json")
        plan_path = self.put(name + "-retained-plan.json", frozen)
        plan_pin = frozen["sha256"]
        assert plan_pin == preparation["index"]["payload"]["workflow_plan_sha256"]
        dossier_path, index = self.run(intake_cli, "build-dossier", preparation["args"],
                                       name + "-dossier", directory=True)
        pin = index["sha256"]
        args = ["--plan", plan_path, "--plan-pin", plan_pin, "--dossier-dir", dossier_path,
                "--index-pin", pin]
        _, checked = self.run(dossier_cli, "verify", args, name + "-verified.json")
        assert checked["payload"]["all_selected_metadata_calculations_independently_replayed"]
        assert not checked["payload"]["original_scientific_replay_established"]
        review_path, reviewed = self.run(review_cli, "review", args, name + "-review.json")
        _, reproduced = self.run(review_cli, "verify",
                                 [*args, "--receipt", review_path, "--receipt-pin", reviewed["sha256"]],
                                 name + "-review-reproduced.json")
        assert reviewed == reproduced
        return {"args": args, "index": index, "plan": frozen, "checked": checked,
                "reviewed": reviewed, "directory": dossier_path}

    @staticmethod
    def prefixed(side, args):
        result = []
        for i in range(0, len(args), 2):
            option, value = args[i:i+2]
            result.extend(("--" + side + "-" + option[2:], value))
        return result

    def compare(self, name, old, new, *, mode="preserve"):
        args = [*self.prefixed("previous", old["args"]), *self.prefixed("current", new["args"]),
                "--selection-mode", mode]
        receipt_path, receipt = self.run(continuity_cli, "compare", args, name + "-continuity.json")
        _, checked = self.run(continuity_cli, "verify",
                              [*args, "--receipt", receipt_path, "--receipt-pin", receipt["sha256"]],
                              name + "-continuity-reproduced.json")
        assert checked == receipt
        return receipt


@pytest.fixture
def operator(tmp_path, native_history):
    return Operator(tmp_path, native_history)


def test_native_exports_to_verified_review_and_extended_dossier(operator, monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("original clinical inputs unexpectedly opened")
    monkeypatch.setattr(native, "_pre_inputs", forbidden)
    monkeypatch.setattr(native, "_reference_inputs", forbidden)
    _, installed = operator.run(capabilities_cli, "inspect", [], "installed-interfaces.json")
    assert installed["payload"]["installed_interface_contracts_checked"]
    assert not installed["payload"]["clinical_validation"]
    previous = operator.prepare("old", operator.freeze("old", ("a", "b")))
    old = operator.build("old", previous)
    checkpoint = old["reviewed"]["payload"]["latest_checkpoint_sha256"]
    anchor = {"position": 2, "checkpoint_sha256": checkpoint}
    current = operator.prepare("new", operator.freeze("new", ("a", "b", "a", "b"), anchor=anchor))
    new = operator.build("new", current)
    comparison = operator.compare("extension", old, new)["payload"]
    assert comparison["entire_declared_history_prefix_preserved"]
    assert comparison["all_prior_optional_selections_preserved"]
    assert comparison["retained_checkpoint_sha256"] == checkpoint
    assert comparison["appended_declared_snapshot_count"] == 2
    assert comparison["new_distinct_index_commitment_count"] == 0
    assert comparison["appended_revisited_index_count"] == 2
    p = new["reviewed"]["payload"]
    assert p["independent_checkpoint_anchor"] == anchor
    assert p["declared_snapshot_count"] == 4
    assert p["distinct_ordered_pair_count"] == 2
    assert p["coverage"]["joint_diagnostic_domain_view_status_counts"]["completed"] == 0
    assert p["coverage"]["joint_diagnostic_domain_view_status_counts"]["not_requested"] > 0
    assert not p["clinical_risk_estimated"]
    assert not comparison["prior_clinical_claims_transferred"]
    assert not comparison["actual_new_clinical_encounters_established"]
    assert not comparison["clinical_validation"]
    if p["scope"] == "protected":
        assert {r["partition"] for r in p["historical_views"]} == {"external", "qualification"}
    else:
        assert {r["partition"] for r in p["historical_views"]} == {None}
    captured = capsys.readouterr()
    assert str(operator.path) not in captured.out + captured.err
    assert "Synthetic" not in captured.out + captured.err
    for line in captured.out.splitlines():
        obj = json.loads(line)
        assert set(obj) in ({"schema", "sha256", "research_only"}, {"schema", "sha256", "software_inventory_only"})
        qual.digest(obj["sha256"])


def test_optional_analysis_change_is_refused_by_default_and_explicitly_disclosed(operator):
    first = operator.prepare("old", operator.freeze("old", ("a", "b"), exact=True, computation=True))
    old = operator.build("old", first)
    second = operator.prepare("new", operator.freeze("new", ("a", "b"), exact=False, computation=False))
    new = operator.build("new", second)
    args = [*operator.prefixed("previous", old["args"]), *operator.prefixed("current", new["args"])]
    rejected = operator.path / "refused.json"
    assert continuity_cli.main(["compare", *args, "--out", str(rejected)]) == 2
    assert not rejected.exists()
    p = operator.compare("disclosed", old, new, mode="disclose_changes")["payload"]
    assert p["selection_change_requires_operator_review"]
    assert p["entire_declared_history_prefix_preserved"]
    assert p["native_exact_selection_status_counts"]["no_longer_selected"] == 1
    assert p["joint_specification_selection_status"] == "no_longer_selected"
    assert not p["clinical_requalification_completed"]
    assert new["reviewed"]["payload"]["coverage"]["joint_diagnostic_domain_view_status_counts"]["not_selected"] > 0


def test_wrong_external_anchor_refuses_intake_and_never_opens_optional_change(operator, monkeypatch):
    selection = operator.freeze("bad", ("a", "b"), anchor={"position": 2, "checkpoint_sha256": d("wrong anchor")})
    original = private.read_private_file
    def read(path):
        if str(path) == operator.change:
            pytest.fail("optional change opened under wrong retained checkpoint")
        return original(path)
    monkeypatch.setattr(private, "read_private_file", read)
    target = operator.path / "refused"
    assert intake_cli.main(["derive", *selection["source_args"], *selection["transport_args"],
                            "--out-dir", str(target)]) == 2
    assert not target.exists()


def test_tampered_preparation_cannot_publish_new_dossier(operator):
    from pathlib import Path
    p = operator.prepare("old", operator.freeze("old", ("a", "b")))
    path = Path(p["directory"]) / "report.json"
    value = operator.read(path)
    path.unlink()
    private.write_private_file(path, reseal(value, lambda row: row.update(clinical_validation=True)))
    destination = operator.path / "refused"
    assert intake_cli.main(["build-dossier", *p["args"], "--out-dir", str(destination)]) == 2
    assert not destination.exists()
