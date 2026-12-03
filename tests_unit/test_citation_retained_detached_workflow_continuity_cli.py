"""Private dossier continuity CLI regression tests with pinned native artifacts."""
import json
import os

import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_retained_detached_workflow as workflow
from caeval import citation_retained_detached_workflow_cli as dossier_cli
from caeval import citation_retained_detached_workflow_continuity as continuity
from caeval import citation_retained_detached_workflow_continuity_cli as cli
from caeval import citation_retained_study_bundle_cli as native
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_workflow import native_history, reseal
from tests_unit.test_citation_retained_detached_workflow_continuity import sequence, optional_changes


def put(root, name, value):
    path = root / name
    private.write_private_file(path, value)
    return path


def publish(root, side, dossier):
    index, index_pin, frozen, plan_pin, files = dossier
    plan_path = put(root, side + "-plan.json", frozen)
    directory = root / (side + "-dossier")
    private.publish_indexed_directory(directory, files, index, workflow.LIMIT)
    args = [
        "--" + side + "-plan", str(plan_path),
        "--" + side + "-plan-pin", plan_pin,
        "--" + side + "-dossier-dir", str(directory),
        "--" + side + "-index-pin", index_pin,
    ]
    return {"args": args, "directory": directory, "plan_path": plan_path, "dossier": dossier}


@pytest.fixture
def prepared(tmp_path, sequence):
    tmp_path.chmod(0o700)
    a, b = sequence
    return publish(tmp_path, "previous", a), publish(tmp_path, "current", b)


def flags(prepared):
    a, b = prepared
    return [*a["args"], *b["args"]]


def replace(args, flag, value):
    changed = list(args)
    changed[changed.index(flag) + 1] = str(value)
    return changed


def block_native(monkeypatch):
    monkeypatch.setattr(native, "_read_export", lambda *a, **kw: pytest.fail("native transport opened"))
    monkeypatch.setattr(native, "_pre_inputs", lambda *a, **kw: pytest.fail("raw study input opened"))
    monkeypatch.setattr(native, "_reference_inputs", lambda *a, **kw: pytest.fail("raw reference input opened"))


def test_private_continuity_compare_matches_in_memory_pipeline(prepared, tmp_path, monkeypatch, capsys):
    block_native(monkeypatch)
    a, b = prepared
    out = tmp_path / "continuity.json"
    assert cli.main(["compare", *flags(prepared), "--out", str(out)]) == 0
    receipt = private.read_private_file(out)
    assert receipt == continuity.compare(*a["dossier"], *b["dossier"])
    printed = capsys.readouterr()
    assert str(tmp_path) not in printed.out + printed.err
    assert "Synthetic" not in printed.out + printed.err
    assert json.loads(printed.out)["sha256"] == receipt["sha256"]
    verified = tmp_path / "verified.json"
    assert cli.main(["verify", *flags(prepared), "--receipt", str(out),
                     "--receipt-pin", receipt["sha256"], "--out", str(verified)]) == 0
    assert private.read_private_file(verified) == receipt


def test_explicit_disclosure_mode_is_required_to_change_optional_selection(optional_changes, tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    prepared = (publish(tmp_path, "previous", optional_changes["both"]),
                publish(tmp_path, "current", optional_changes["none"]))
    out = tmp_path / "disclosed.json"
    original = dossier_cli._read_dossier
    def forbidden(*args, **kwargs):
        pytest.fail("dossier opened under strict incompatible selection")
    monkeypatch.setattr(dossier_cli, "_read_dossier", forbidden)
    assert cli.main(["compare", *flags(prepared), "--out", str(out)]) == 2
    assert not out.exists()
    monkeypatch.setattr(dossier_cli, "_read_dossier", original)
    assert cli.main(["compare", *flags(prepared), "--selection-mode", "disclose_changes",
                     "--out", str(out)]) == 0
    result = private.read_private_file(out)["payload"]
    assert result["selection_change_requires_operator_review"]
    assert not result["all_prior_optional_selections_preserved"]
    assert not result["prior_clinical_claims_transferred"]


@pytest.mark.parametrize("role", ["previous-plan-pin", "current-plan-pin", "previous-index-pin", "current-index-pin"])
def test_bad_pin_syntax_refused_before_any_file_read(prepared, tmp_path, monkeypatch, role):
    args = replace(flags(prepared), "--" + role, "bad")
    monkeypatch.setattr(private, "read_private_file", lambda *a: pytest.fail("file read"))
    out = tmp_path / "refused.json"
    assert cli.main(["compare", *args, "--out", str(out)]) == 2
    assert not out.exists()


def test_plan_prefix_mismatch_refused_before_index_headers(prepared, tmp_path, monkeypatch):
    a, b = prepared
    args = flags(prepared)
    args = replace(args, "--current-plan", a["plan_path"])
    args = replace(args, "--current-plan-pin", a["dossier"][3])
    args = replace(args, "--previous-plan", b["plan_path"])
    args = replace(args, "--previous-plan-pin", b["dossier"][3])
    original = private.read_private_file
    reads = []
    def track(path):
        reads.append(str(path))
        if str(path).endswith("index.json"):
            pytest.fail("index read before prefix plan check")
        return original(path)
    monkeypatch.setattr(private, "read_private_file", track)
    out = tmp_path / "refused.json"
    assert cli.main(["compare", *args, "--out", str(out)]) == 2
    assert reads == [str(b["plan_path"]), str(a["plan_path"])]


@pytest.mark.parametrize("side", ["previous", "current"])
def test_bad_independent_index_pin_refused_before_complete_member_reads(prepared, tmp_path, monkeypatch, side):
    args = replace(flags(prepared), "--" + side + "-index-pin", d("wrong"))
    monkeypatch.setattr(dossier_cli, "_read_dossier", lambda *a: pytest.fail("dossier member read"))
    out = tmp_path / "refused.json"
    assert cli.main(["compare", *args, "--out", str(out)]) == 2
    assert not out.exists()


def test_index_preflight_rejects_resealed_prefix_commitment_before_member_reads(prepared, tmp_path, monkeypatch):
    _, b = prepared
    def edit(p):
        row = next(r for r in p["entries"] if r["role"] == "sensitivity_structure_01")
        row["role_bound_sha256"] = d("different")
    forged = reseal(b["dossier"][0], edit)
    (b["directory"] / "index.json").unlink()
    put(b["directory"], "index.json", forged)
    args = replace(flags(prepared), "--current-index-pin", forged["sha256"])
    monkeypatch.setattr(dossier_cli, "_read_dossier", lambda *a: pytest.fail("dossier member read"))
    out = tmp_path / "refused.json"
    assert cli.main(["compare", *args, "--out", str(out)]) == 2


def test_missing_current_member_refuses_without_comparison_receipt(prepared, tmp_path):
    _, b = prepared
    (b["directory"] / "sensitivity_03.json").unlink()
    out = tmp_path / "refused.json"
    assert cli.main(["compare", *flags(prepared), "--out", str(out)]) == 2
    assert not out.exists()


def test_tampered_prior_member_refuses_before_current_full_read(prepared, tmp_path, monkeypatch):
    a, b = prepared
    path = a["directory"] / "report.json"
    path.unlink()
    put(a["directory"], "report.json", reseal(a["dossier"][4]["report"], lambda p: p.update(clinical_validation=True)))
    original = dossier_cli._read_dossier
    calls = []
    def track(path, *args):
        calls.append(str(path))
        return original(path, *args)
    monkeypatch.setattr(dossier_cli, "_read_dossier", track)
    out = tmp_path / "refused.json"
    assert cli.main(["compare", *flags(prepared), "--out", str(out)]) == 2
    assert calls == [str(a["directory"])]
    assert not out.exists()


def test_existing_output_refused_before_any_dossier_read(prepared, tmp_path, monkeypatch):
    out = tmp_path / "occupied.json"
    out.write_text("unchanged", encoding="utf-8")
    monkeypatch.setattr(private, "read_private_file", lambda *a: pytest.fail("unexpected read"))
    assert cli.main(["compare", *flags(prepared), "--out", str(out)]) == 2
    assert out.read_text(encoding="utf-8") == "unchanged"


@pytest.mark.skipif(os.name != "posix", reason="POSIX symbolic-link semantics")
def test_current_dossier_index_symlink_refused(prepared, tmp_path):
    _, b = prepared
    other = put(tmp_path, "substitute-index.json", b["dossier"][0])
    path = b["directory"] / "index.json"
    path.unlink()
    path.symlink_to(other)
    out = tmp_path / "refused.json"
    assert cli.main(["compare", *flags(prepared), "--out", str(out)]) == 2
    assert not out.exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission semantics")
def test_public_prior_dossier_member_refused(prepared, tmp_path):
    a, _ = prepared
    (a["directory"] / "history.json").chmod(0o644)
    out = tmp_path / "refused.json"
    assert cli.main(["compare", *flags(prepared), "--out", str(out)]) == 2
    assert not out.exists()


def test_forged_prior_verification_claim_refused_before_plan_or_index_reads(prepared, tmp_path, monkeypatch):
    a, b = prepared
    p = {
        "previous_workflow_index_sha256": a["dossier"][1],
        "current_workflow_index_sha256": b["dossier"][1],
        "previous_plan_sha256": a["dossier"][3],
        "current_plan_sha256": b["dossier"][3],
        "selection_mode": "preserve",
        **{flag: False for flag in continuity.FLAGS},
    }
    p["prior_clinical_claims_transferred"] = True
    bad = qual.seal(continuity.SCHEMA, p)
    path = put(tmp_path, "forged-comparison.json", bad)
    original = private.read_private_file
    reads = []
    def track(name):
        reads.append(str(name))
        if str(name) != str(path):
            pytest.fail("plan or index read under forged prior claim")
        return original(name)
    monkeypatch.setattr(private, "read_private_file", track)
    out = tmp_path / "refused.json"
    assert cli.main(["verify", *flags(prepared), "--receipt", str(path),
                     "--receipt-pin", bad["sha256"], "--out", str(out)]) == 2
    assert reads == [str(path)]


def test_prior_comparison_receipt_cannot_be_reused_for_other_index_pair(prepared, tmp_path, monkeypatch):
    a, b = prepared
    p = {
        "previous_workflow_index_sha256": d("other index"),
        "current_workflow_index_sha256": b["dossier"][1],
        "previous_plan_sha256": a["dossier"][3],
        "current_plan_sha256": b["dossier"][3],
        "selection_mode": "preserve",
        **{flag: False for flag in continuity.FLAGS},
    }
    bad = qual.seal(continuity.SCHEMA, p)
    path = put(tmp_path, "wrong-receipt.json", bad)
    original = private.read_private_file
    def track(name):
        if str(name) != str(path):
            pytest.fail("plan or index read under wrong comparison association")
        return original(name)
    monkeypatch.setattr(private, "read_private_file", track)
    out = tmp_path / "refused.json"
    assert cli.main(["verify", *flags(prepared), "--receipt", str(path),
                     "--receipt-pin", bad["sha256"], "--out", str(out)]) == 2
    assert not out.exists()
