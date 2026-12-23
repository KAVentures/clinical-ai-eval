"""Private reviewer projection filesystem and command acceptance."""
import json
import os

import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_retained_detached_workflow as workflow
from caeval import citation_retained_detached_workflow_cli as dossier_cli
from caeval import citation_retained_detached_workflow_review as review
from caeval import citation_retained_detached_workflow_review_cli as cli
from caeval import citation_retained_study_bundle_cli as native
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_workflow import native_history, reseal
from tests_unit.test_citation_retained_detached_workflow_continuity import sequence


@pytest.fixture
def prepared(tmp_path, sequence):
    tmp_path.chmod(0o700)
    _, current = sequence
    index, index_pin, frozen, plan_pin, files = current
    plan_path = tmp_path / "plan.json"
    private.write_private_file(plan_path, frozen)
    directory = tmp_path / "dossier"
    private.publish_indexed_directory(directory, files, index, workflow.LIMIT)
    args = ["--plan", str(plan_path), "--plan-pin", plan_pin, "--dossier-dir", str(directory),
            "--index-pin", index_pin]
    return current, args, directory, plan_path


def replace(args, flag, value):
    out = list(args)
    out[out.index(flag) + 1] = str(value)
    return out


def test_review_and_verify_cli_match_private_in_memory_projection(prepared, tmp_path, monkeypatch, capsys):
    current, args, _, _ = prepared
    def forbidden(*a, **kw):
        pytest.fail("original native transport or clinical data opened")
    monkeypatch.setattr(native, "_read_export", forbidden)
    monkeypatch.setattr(native, "_pre_inputs", forbidden)
    monkeypatch.setattr(native, "_reference_inputs", forbidden)
    out = tmp_path / "review.json"
    assert cli.main(["review", *args, "--out", str(out)]) == 0
    value = private.read_private_file(out)
    assert value == review.review(*current)
    checked = tmp_path / "checked.json"
    assert cli.main(["verify", *args, "--receipt", str(out), "--receipt-pin", value["sha256"],
                     "--out", str(checked)]) == 0
    assert private.read_private_file(checked) == value
    printed = capsys.readouterr()
    assert str(tmp_path) not in printed.out + printed.err
    for line in printed.out.splitlines():
        p = json.loads(line)
        assert set(p) == {"schema", "sha256", "research_only"}
        assert p["research_only"] is True


@pytest.mark.parametrize("role", ["--plan-pin", "--index-pin"])
def test_bad_pin_syntax_refused_before_private_read(prepared, tmp_path, monkeypatch, role):
    _, args, _, _ = prepared
    monkeypatch.setattr(private, "read_private_file", lambda *a: pytest.fail("unexpected file read"))
    out = tmp_path / "refused.json"
    assert cli.main(["review", *replace(args, role, "bad"), "--out", str(out)]) == 2
    assert not out.exists()


def test_wrong_plan_pin_refused_before_dossier_access(prepared, tmp_path, monkeypatch):
    _, args, _, _ = prepared
    monkeypatch.setattr(dossier_cli, "_read_dossier", lambda *a: pytest.fail("dossier opened"))
    out = tmp_path / "refused.json"
    assert cli.main(["review", *replace(args, "--plan-pin", d("wrong")), "--out", str(out)]) == 2
    assert not out.exists()


def test_wrong_index_pin_refused_before_member_callback(prepared, tmp_path, monkeypatch):
    _, args, _, _ = prepared
    monkeypatch.setattr(workflow, "check_member", lambda *a: pytest.fail("member checked"))
    out = tmp_path / "refused.json"
    assert cli.main(["review", *replace(args, "--index-pin", d("wrong")), "--out", str(out)]) == 2
    assert not out.exists()


def test_extra_member_refused_before_projection(prepared, tmp_path, monkeypatch):
    _, args, directory, _ = prepared
    private.write_private_file(directory / "unselected.json", {"unused": True})
    monkeypatch.setattr(review, "_pairs", lambda *a: pytest.fail("projection ran"))
    out = tmp_path / "refused.json"
    assert cli.main(["review", *args, "--out", str(out)]) == 2
    assert not out.exists()


def test_missing_member_refused_before_projection(prepared, tmp_path, monkeypatch):
    _, args, directory, _ = prepared
    (directory / "sensitivity_03.json").unlink()
    monkeypatch.setattr(review, "_pairs", lambda *a: pytest.fail("projection ran"))
    out = tmp_path / "refused.json"
    assert cli.main(["review", *args, "--out", str(out)]) == 2
    assert not out.exists()


def test_tampered_member_refused_before_projection(prepared, tmp_path, monkeypatch):
    current, args, directory, _ = prepared
    path = directory / "report.json"
    path.unlink()
    private.write_private_file(path, reseal(current[4]["report"], lambda p: p.update(clinical_validation=True)))
    monkeypatch.setattr(review, "_pairs", lambda *a: pytest.fail("projection ran"))
    out = tmp_path / "refused.json"
    assert cli.main(["review", *args, "--out", str(out)]) == 2
    assert not out.exists()


def test_prior_projection_authority_claim_refuses_before_dossier_reads(prepared, tmp_path, monkeypatch):
    current, args, _, _ = prepared
    payload = {"workflow_index_sha256": current[1], "workflow_plan_sha256": current[3],
               **{flag: False for flag in review.FLAGS}}
    payload["clinical_priority_assigned"] = True
    bad = qual.seal(review.SCHEMA, payload)
    path = tmp_path / "forged-review.json"
    private.write_private_file(path, bad)
    original = private.read_private_file
    reads = []
    def track(name):
        reads.append(str(name))
        if str(name) != str(path):
            pytest.fail("dossier or plan opened under forged prior claim")
        return original(name)
    monkeypatch.setattr(private, "read_private_file", track)
    out = tmp_path / "refused.json"
    assert cli.main(["verify", *args, "--receipt", str(path), "--receipt-pin", bad["sha256"],
                     "--out", str(out)]) == 2
    assert reads == [str(path)]
    assert not out.exists()


def test_existing_output_refused_before_plan_read(prepared, tmp_path, monkeypatch):
    _, args, _, _ = prepared
    out = tmp_path / "occupied.json"
    out.write_text("unchanged", encoding="utf-8")
    monkeypatch.setattr(private, "read_private_file", lambda *a: pytest.fail("unexpected plan read"))
    assert cli.main(["review", *args, "--out", str(out)]) == 2
    assert out.read_text(encoding="utf-8") == "unchanged"


@pytest.mark.skipif(os.name != "posix", reason="POSIX symbolic-link semantics")
def test_symlink_dossier_member_is_refused(prepared, tmp_path):
    _, args, directory, _ = prepared
    path = directory / "snapshot_01.json"
    path.unlink()
    path.symlink_to(directory / "snapshot_03.json")
    out = tmp_path / "refused.json"
    assert cli.main(["review", *args, "--out", str(out)]) == 2
    assert not out.exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission semantics")
def test_public_dossier_member_is_refused(prepared, tmp_path):
    _, args, directory, _ = prepared
    (directory / "report.json").chmod(0o644)
    out = tmp_path / "refused.json"
    assert cli.main(["review", *args, "--out", str(out)]) == 2
    assert not out.exists()
