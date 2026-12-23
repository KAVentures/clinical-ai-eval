"""Protected workbench acceptance using actual native research analyzers."""
import copy
import inspect
import json
import os
from importlib import import_module

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_replay_registry as registry
from caeval import oversight_replay_batch as batch
from caeval import oversight_replay_package as package
from caeval import oversight_replay_rehearsal as rehearsal
from caeval import oversight_replay_io as io
from caeval import oversight_replay_cli as cli


def test_registry_contract_matches_actual_analyzers():
    for method in registry.REGISTRY.values():
        native = import_module("caeval." + method.module)
        assert tuple(inspect.signature(native.analyze).parameters) == method.arguments
        assert method.schema in [getattr(native, name, None) for name in ("SCHEMA", "REPORT_SCHEMA")]
        assert not method.descriptor()["private_key_argument_supported"]
    assert registry.inventory()["payload"]["dynamic_execution_supported"] is False
    for value in ("paired_target", "os.system", "../module", "native_institution", None):
        with pytest.raises(audit.AuditError):
            registry.get(value)


def test_real_synthetic_replay_and_package_comparison():
    report = rehearsal.run()
    p = report["payload"]
    assert len(p["checks"]) == 9
    assert all(r["passed"] for r in p["checks"])
    assert rehearsal.verify(report, report["sha256"])
    assert not p["clinical_validation"]
    current = p["current_package"]
    verified = package.verify(current, current["sha256"])
    by_id = {r["job_id"]: r for r in verified["report"]["payload"]["job_results"]}
    assert by_id["fixed"]["result"]["schema"] == audit.REPORT_SCHEMA
    assert by_id["sensitivity"]["result"]["schema"] == "protected-reference-error-report/1"
    assert by_id["challenge-pending"]["result"] is None
    assert by_id["dependent-pending"]["blocked_by"] == ["challenge-pending"]
    assert not verified["publication_safe"]


def test_fixture_deduplicates_shared_objects_and_exact_binding():
    plan, inputs = rehearsal.fixture(complete=True)
    p = inputs["payload"]
    bindings = {r["job_id"]: r for r in p["bindings"]}
    assert bindings["fixed"]["arguments"]["plan"] == bindings["sensitivity"]["arguments"]["plan"]
    assert bindings["fixed"]["arguments"]["receipt"] == bindings["sensitivity"]["arguments"]["draw"]
    assert bindings["fixed"]["arguments"]["reviews"] == bindings["sensitivity"]["arguments"]["reviews"]
    assert p["object_count"] < sum(len(r["arguments"]) for r in p["bindings"]
                                    if r["arguments"] is not None)
    assert batch.verify_inputs(plan, plan["sha256"], inputs, inputs["sha256"]) == p


def test_order_independent_of_binding_and_object_input_order():
    plan, inputs = rehearsal.fixture(complete=True)
    p = inputs["payload"]
    rebuilt = batch.freeze_inputs(plan, plan["sha256"], list(reversed(p["bindings"])),
                                  list(reversed(p["objects"])))
    assert rebuilt == inputs


def test_plan_dependency_validation():
    base = rehearsal._plan()
    p = base["payload"]
    raw = {k: copy.deepcopy(p[k]) for k in ("batch_id", "programme_protocol_sha256",
          "runtime_basis_sha256", "source_custody_basis_sha256", "jobs", "research_only")}
    raw["jobs"][0]["depends_on"] = ["does-not-exist"]
    with pytest.raises(audit.AuditError, match="unknown replay dependency"):
        batch.freeze(raw)
    raw["jobs"][0]["depends_on"] = [raw["jobs"][0]["job_id"]]
    with pytest.raises(audit.AuditError, match="self"):
        batch.freeze(raw)
    one, two = raw["jobs"][:2]
    one["depends_on"] = [two["job_id"]]
    two["depends_on"] = [one["job_id"]]
    with pytest.raises(audit.AuditError, match="cyclic"):
        batch.freeze(raw)


@pytest.mark.parametrize("value", [
    {"api_key": "synthetic"},
    {"nested": [{"PRIVATE_KEY_HEX": "synthetic"}]},
    {"bad field": "x"},
    {"not_exact": 1.5},
    {"too_large": 10**4001},
    {"text": "x" * (batch.MAX_STRING+1)},
])
def test_direct_secret_and_noncanonical_objects_rejected(value):
    with pytest.raises(audit.AuditError):
        batch.object_digest(value)


def test_replay_object_depth_limit():
    value = []
    for _ in range(batch.MAX_DEPTH+1):
        value = [value]
    with pytest.raises(audit.AuditError, match="structural"):
        batch.object_digest(value)


def test_tampered_and_unreferenced_objects_rejected():
    plan, inputs = rehearsal.fixture(complete=True)
    p = copy.deepcopy(inputs["payload"])
    p["objects"][0]["value"] = "modified"
    with pytest.raises(audit.AuditError, match="digest mismatch"):
        batch.freeze_inputs(plan, plan["sha256"], p["bindings"], p["objects"])
    p = copy.deepcopy(inputs["payload"])
    orphan = {"orphan": "not used"}
    p["objects"].append({"sha256": batch.object_digest(orphan), "value": orphan})
    with pytest.raises(audit.AuditError, match="unreferenced"):
        batch.freeze_inputs(plan, plan["sha256"], p["bindings"], p["objects"])
    p = copy.deepcopy(inputs["payload"])
    p["objects"].append(copy.deepcopy(p["objects"][0]))
    with pytest.raises(audit.AuditError, match="duplicate"):
        batch.freeze_inputs(plan, plan["sha256"], p["bindings"], p["objects"])


def test_no_missing_or_extra_job_binding():
    plan, inputs = rehearsal.fixture(complete=True)
    p = copy.deepcopy(inputs["payload"])
    with pytest.raises(audit.AuditError):
        batch.freeze_inputs(plan, plan["sha256"], p["bindings"][:-1], p["objects"])
    ready = next(r for r in p["bindings"] if r["arguments"] is not None)
    ready["arguments"]["unexpected"] = next(iter(ready["arguments"].values()))
    with pytest.raises(audit.AuditError, match="roster"):
        batch.freeze_inputs(plan, plan["sha256"], p["bindings"], p["objects"])


def arguments_from(inputs):
    values = {r["sha256"]: r["value"] for r in inputs["payload"]["objects"]}
    return [
        {"job_id": r["job_id"],
         "arguments": ({k: values[v] for k,v in r["arguments"].items()}
                       if r["arguments"] is not None else None),
         "pending_reason_sha256": r["pending_reason_sha256"]}
        for r in inputs["payload"]["bindings"]
    ]


def test_native_rejection_propagates_only_as_incomplete_administrative_state():
    plan, inputs = rehearsal.fixture(complete=True)
    rows = arguments_from(inputs)
    fixed = next(r for r in rows if r["job_id"] == "fixed")
    fixed["arguments"]["expected_draw"] = "0"*64
    updated = batch.prepare_inputs(plan, plan["sha256"], rows)
    out = batch.run(plan, plan["sha256"], updated, updated["sha256"])["payload"]
    by_id = {r["job_id"]: r for r in out["job_results"]}
    assert by_id["fixed"]["status"] == "input_or_computation_rejected"
    assert by_id["fixed"]["result"] is None
    assert by_id["sensitivity"]["status"] == "dependency_not_recomputed"
    assert by_id["sensitivity"]["blocked_by"] == ["fixed"]
    assert not out["all_jobs_recomputed"]
    assert not out["computational_success_is_scientific_success"]


def test_runtime_exception_is_not_silently_reported_as_success(monkeypatch):
    plan, inputs = rehearsal.fixture(complete=True)
    def broken(*args):
        raise RuntimeError("test-only implementation error")
    monkeypatch.setattr(registry, "analyze", broken)
    with pytest.raises(RuntimeError):
        batch.run(plan, plan["sha256"], inputs, inputs["sha256"])


def test_result_limit_does_not_truncate_native_report(monkeypatch):
    plan, inputs = rehearsal.fixture(complete=True)
    monkeypatch.setattr(batch, "MAX_RESULT_BYTES", 1)
    p = batch.run(plan, plan["sha256"], inputs, inputs["sha256"])["payload"]
    by_id = {r["job_id"]: r for r in p["job_results"]}
    assert by_id["fixed"]["status"] == "result_size_limit"
    assert by_id["fixed"]["result"] is None
    assert by_id["sensitivity"]["status"] == "dependency_not_recomputed"


def test_resealed_nested_native_result_cannot_change_claim_authority():
    plan, inputs = rehearsal.fixture(complete=True)
    original = package.build(plan, plan["sha256"], inputs, inputs["sha256"])
    payload = copy.deepcopy(original["payload"])
    report = payload["report"]["payload"]
    fixed = next(r for r in report["job_results"] if r["job_id"] == "fixed")
    result = fixed["result"]
    result["payload"]["deployment_authorized"] = True
    result = audit._seal(result["schema"], result["payload"])
    fixed.update(result=result, result_sha256=result["sha256"])
    payload["report"] = audit._seal(batch.REPORT_SCHEMA, report)
    payload["pins"]["batch_report_sha256"] = payload["report"]["sha256"]
    forged = audit._seal(package.SCHEMA, payload)
    with pytest.raises(audit.AuditError):
        package.verify(forged, forged["sha256"])
    with pytest.raises(audit.AuditError):
        package.verify(original, "0"*64)


def test_checkpoint_compare_reports_loss_and_rejects_changed_plan():
    a, ia = rehearsal.fixture(complete=True)
    b, ib = rehearsal.fixture(complete=False)
    pa = package.build(a, a["sha256"], ia, ia["sha256"])
    pb = package.build(b, b["sha256"], ib, ib["sha256"])
    out = package.compare(pa, pa["sha256"], pb, pb["sha256"])
    states = {r["job_id"]: r for r in out["payload"]["job_transitions"]}
    assert states["sensitivity"]["transition"] == "previous_computation_no_longer_available"
    assert not out["payload"]["clinical_progress_inferred"]
    assert package.verify_progress(pa, pa["sha256"], pb, pb["sha256"], out, out["sha256"])
    fields = ("batch_id", "programme_protocol_sha256", "runtime_basis_sha256",
              "source_custody_basis_sha256", "jobs", "research_only")
    spec = {k: a["payload"][k] for k in fields}
    spec["batch_id"] = "different"
    changed = batch.freeze(spec)
    bound = batch.prepare_inputs(changed, changed["sha256"], arguments_from(ia))
    pc = package.build(changed, changed["sha256"], bound, bound["sha256"])
    with pytest.raises(audit.AuditError, match="same frozen plan"):
        package.compare(pa, pa["sha256"], pc, pc["sha256"])


def test_package_index_omits_raw_native_objects():
    plan, inputs = rehearsal.fixture(complete=True)
    p = package.build(plan, plan["sha256"], inputs, inputs["sha256"])
    out = package.index(p, p["sha256"])
    body = json.dumps(out)
    assert "reference_reviews" not in body
    assert "source_sha256" not in body
    assert "duration_seconds" not in body
    assert not out["payload"]["publication_safe"]


def test_private_io_and_cli_replay(tmp_path, capsys):
    if os.name == "posix":
        os.chmod(tmp_path, 0o700)
    plan, inputs = rehearsal.fixture(complete=True)
    plan_path, input_path = tmp_path / "plan.json", tmp_path / "inputs.json"
    io.write(plan_path, plan)
    io.write(input_path, inputs)
    assert io.read(plan_path) == plan
    with pytest.raises(FileExistsError):
        io.write(plan_path, {"different": True})
    assert io.read(plan_path) == plan
    out = tmp_path / "package.json"
    assert cli.main(["package", "--plan", str(plan_path), "--plan-sha256", plan["sha256"],
                     "--inputs", str(input_path), "--inputs-sha256", inputs["sha256"],
                     "--output", str(out)]) == 0
    produced = io.read(out)
    assert produced["sha256"] in capsys.readouterr().out
    assert cli.main(["verify-package", "--package", str(out),
                     "--package-sha256", produced["sha256"]]) == 0
    assert cli.main(["verify-package", "--package", str(out),
                     "--package-sha256", "0"*64]) == 2


def test_restricted_io_duplicate_keys_symlinks_and_insecure_files(tmp_path):
    if os.name == "posix":
        os.chmod(tmp_path, 0o700)
    raw = tmp_path / "duplicate.json"
    raw.write_text('{"value":1,"value":2}', encoding="ascii")
    if os.name == "posix":
        os.chmod(raw, 0o600)
    with pytest.raises(audit.AuditError, match="duplicate JSON"):
        io.read(raw)
    target = tmp_path / "valid.json"
    io.write(target, {"value": 1})
    link = tmp_path / "alias.json"
    try:
        link.symlink_to(target)
    except OSError:
        pass
    else:
        with pytest.raises(audit.AuditError):
            io.read(link)
        with pytest.raises(FileExistsError):
            io.write(link, {"different": 1})
    if os.name == "posix":
        os.chmod(target, 0o644)
        with pytest.raises(audit.AuditError, match="owner-only"):
            io.read(target)
        os.chmod(tmp_path, 0o755)
        with pytest.raises(audit.AuditError, match="owner-only"):
            io.write(tmp_path / "new.json", {"value": 1})
        os.chmod(tmp_path, 0o700)
