"""Native transition tests use real synthetic Git and actual archive bytes."""
import copy
import hashlib

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_native_historical_receipt_review as historical
from tools import issue160_native_partial_receipt_review as partial
from tools import issue160_partial_full_receipt_transition as review
from tools import issue160_private_provider_collection as collection
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_checkout_tree_receipts import reader_with_tests


def inputs(value, tmp_path, *, failure=None):
    reader = reader_with_tests(value, failure=failure)
    roster = dict(reader.roster, candidate_commit=reader.identity["checkout_sha"])
    rp = audit.pin_roster(roster)
    observed = audit.capture(value[0], roster, rp)
    archive_pins = {}
    for member, _, _, getter in collection._artifact_specs(reader.identity):
        meta = getter(reader.ci_export["after"]["artifact_pages"][0]["response"], reader.identity)
        archive_pins[member] = {"artifact_id": meta["artifact_id"],
                                "archive_sha256": hashlib.sha256(reader.raw_archives[meta["artifact_id"]]).hexdigest()}
    old = copy.deepcopy(reader)
    omitted = archive_pins["pytest-3.9.zip"]["artifact_id"]
    for side in ("before", "after"):
        page = old.ci_export[side]["artifact_pages"][0]["response"]
        page["artifacts"] = [row for row in page["artifacts"] if row["id"] != omitted]
        page["total_count"] = len(page["artifacts"])
    old.raw_archives.pop(omitted)
    previous_dir, directory = tmp_path / "previous", tmp_path / "current"
    manifests = [collection.prepare(path, reader.plan, reader.pin, roster, rp,
                                    reader=source, download=True, authorized=True, network_authorized=True)
                 for path, source in ((previous_dir, old), (directory, reader))]
    selection = {k: v for k, v in archive_pins.items() if k != "pytest-3.9.zip"}
    p = partial.freeze(manifests[0]["sha256"], reader.pin, rp, observed["sha256"], selection)
    prior = partial.capture(value[0], previous_dir, p, p["sha256"], reader.plan, roster, authorized=True)
    spec = {"ci_plan": reader.plan, "ci_plan_sha256": reader.pin, "source_roster_sha256": rp,
            "native_audit_sha256": observed["sha256"], "selected_archives": archive_pins}
    full_plan = historical.freeze(manifests[1]["sha256"], reader.pin, rp, observed["sha256"],
                                  {key: v["archive_sha256"] for key, v in archive_pins.items()})
    full_report = historical.capture(value[0], directory, full_plan, full_plan["sha256"],
                                     reader.plan, roster, authorized=True)
    plan = review.freeze(prior, prior["sha256"], spec, gate.digest(spec))
    return (value[0], directory, plan, plan["sha256"], prior, full_plan, full_report,
            full_report["sha256"], reader.plan, roster)


@pytest.fixture
def ready(prepared, tmp_path):
    return inputs(prepared, tmp_path)


def capture(args):
    return review.capture(*args, authorized=True)


def test_native_transition_replays_complete_scope_and_preserves_partial(ready):
    value = capture(ready)
    p = value["payload"]
    assert p["complete_selected_native_transition_observed"]
    assert p["transition_blockers"] == []
    assert p["prior_selected_archive_count"] == p["preserved_archive_count"] == 5
    assert p["current_selected_archive_count"] == 6 and p["newly_selected_archive_count"] == 1
    assert p["all_earlier_selected_archive_commitments_preserved"]
    assert p["all_complete_archive_ids_and_byte_pins_matched"]
    assert all(row["exact_earlier_receipt_preserved"] for row in p["application_receipts"])
    first, *rest = p["pytest_receipts"]
    assert first["python_version"] == "3.9"
    assert first["state"] == "newly_selected_receipt_reconciled"
    assert first["previous_reported_case_count"] is None
    assert first["current_reported_case_count"] == 3
    assert all(row["state"] == "earlier_selected_receipt_preserved" for row in rest)
    assert p["provider_scope_count_delta_not_resolution"]
    assert p["closed_requirement_count"] == 0
    assert all(not p[key] for key in review.FLAGS)
    assert review.verify(value, value["sha256"], *ready, authorized=True) == value


def test_newly_selected_failed_execution_preserved_as_adverse(prepared, tmp_path):
    p = capture(inputs(prepared, tmp_path, failure="3.9"))["payload"]
    assert p["all_complete_archive_ids_and_byte_pins_matched"]
    assert p["pytest_receipts"][0]["state"] == "newly_selected_receipt_reconciled"
    assert not p["pytest_receipts"][0]["current_job_success_observed"]
    assert not p["current_reported_all_required_job_success"]
    assert not p["complete_selected_native_transition_observed"]
    assert "current_full_ci_success_not_observed" in p["transition_blockers"]


@pytest.mark.parametrize("kind", ["prior_pin", "spec_pin", "prior_id", "prior_digest", "new_missing", "duplicate_id",
                                 "wrong_source", "prior_authority", "prior_selected_adverse"])
def test_invalid_scope_refused_before_complete_replay(ready, monkeypatch, kind):
    p = copy.deepcopy(ready[2]["payload"])
    prior = copy.deepcopy(ready[4]["payload"])
    spec = p["complete_spec"]
    if kind == "prior_id":
        spec["selected_archives"]["citation.zip"]["artifact_id"] += 123
    elif kind == "prior_digest":
        spec["selected_archives"]["citation.zip"]["archive_sha256"] = "f"*64
    elif kind == "new_missing":
        del spec["selected_archives"]["pytest-3.9.zip"]
    elif kind == "duplicate_id":
        spec["selected_archives"]["pytest-3.9.zip"]["artifact_id"] = spec["selected_archives"]["citation.zip"]["artifact_id"]
    elif kind == "wrong_source":
        spec["native_audit_sha256"] = "f"*64
    elif kind == "prior_authority":
        prior["merge_authorized"] = True
    elif kind == "prior_selected_adverse":
        prior["selected_partial_receipts_reconciled"] = False
        prior["selected_receipt_review_blockers"] = ["selected_test_failed"]
    value = gate.seal(partial.REPORT, prior)
    monkeypatch.setattr(review.historical, "verify", lambda *a, **k: pytest.fail("invalid scope reached native replay"))
    with pytest.raises(ValueError):
        review.freeze(value, "f"*64 if kind == "prior_pin" else value["sha256"],
                      spec, "f"*64 if kind == "spec_pin" else gate.digest(spec))


def test_new_artifact_id_must_match_native_provider_metadata(ready):
    args = list(ready)
    spec = copy.deepcopy(args[2]["payload"]["complete_spec"])
    spec["selected_archives"]["pytest-3.9.zip"]["artifact_id"] += 123
    args[2] = review.freeze(args[4], args[4]["sha256"], spec, gate.digest(spec))
    args[3] = args[2]["sha256"]
    with pytest.raises(ValueError, match="selected artifact identity differs"):
        capture(args)


@pytest.mark.parametrize("kind", ["application", "test_receipt", "test_outcomes", "native_tree", "collection"])
def test_resealed_prior_summary_cannot_replace_observed_native_association(ready, kind):
    args = list(ready)
    prior = copy.deepcopy(args[4]["payload"])
    if kind == "application":
        prior["application_receipts"][0]["receipt_sha256"] = "f"*64
    elif kind == "test_receipt":
        prior["pytest_receipts"][1]["receipt_sha256"] = "f"*64
    elif kind == "test_outcomes":
        prior["pytest_receipts"][1]["reported_case_count"] += 1
    elif kind == "native_tree":
        prior["checkout_complete_tree_sha256"] = "f"*64
    else:
        prior["collection_sha256"] = args[6]["payload"]["collection_sha256"]
    args[4] = gate.seal(partial.REPORT, prior)
    spec = args[2]["payload"]["complete_spec"]
    args[2] = review.freeze(args[4], args[4]["sha256"], spec, gate.digest(spec))
    args[3] = args[2]["sha256"]
    with pytest.raises(ValueError):
        capture(args)


def test_native_current_report_forgery_refused(ready):
    args = list(ready)
    args[6] = gate.seal(historical.REPORT, dict(args[6]["payload"], provider_scope_blocker_count=123))
    args[7] = args[6]["sha256"]
    with pytest.raises(ValueError, match="does not reproduce"):
        capture(args)


def test_transition_report_overclaim_refused(ready):
    report = capture(ready)
    forged = gate.seal(review.REPORT, dict(report["payload"], provider_scope_resolution_established=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        review.verify(forged, forged["sha256"], *ready, authorized=True)


def test_cli_exclusive_and_exact_native_replay(ready, tmp_path, capsys):
    root, directory, plan, pin, prior, full_plan, full_report, full_pin, ci_plan, roster = ready
    docs = {}
    for name, value in (("prior", prior), ("spec", plan["payload"]["complete_spec"]),
                        ("full-plan", full_plan), ("full-report", full_report),
                        ("ci-plan", ci_plan), ("roster", roster)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        docs[name] = str(path)
    frozen, report, replay = (tmp_path / name for name in ("plan.json", "report.json", "replay.json"))
    common = ["--confirm-private-custody", "--prior", docs["prior"]]
    assert review.main(["freeze", *common, "--spec", docs["spec"], "--spec-sha256",
                        plan["payload"]["complete_spec_sha256"], "--prior-sha256", prior["sha256"],
                        "--output", str(frozen)]) == 0
    assert capsys.readouterr().out.strip() == pin
    flags = [*common, "--plan", str(frozen), "--plan-sha256", pin, "--repository", str(root),
             "--collection", str(directory), "--full-report-sha256", full_pin]
    for name in ("full-plan", "full-report", "ci-plan", "roster"):
        flags.extend(("--" + name, docs[name]))
    assert review.main(["capture", *flags, "--output", str(report)]) == 0
    rp = capsys.readouterr().out.strip()
    assert review.main(["verify", *flags, "--report", str(report), "--report-sha256", rp,
                        "--output", str(replay)]) == 0
    assert report.read_bytes() == replay.read_bytes()
    assert review.main(["capture", *flags, "--output", str(report)]) == 2
