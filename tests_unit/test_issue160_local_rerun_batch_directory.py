"""Private ordered batch input directories reproduce exact prepared response items."""
import copy
from pathlib import Path

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_local_rerun_batch as batch
from tools import issue160_local_rerun_batch_directory as assembly
from tools import issue160_local_rerun_return as returned
from tools import issue160_native_changed_test_evidence as changed
from tools import issue160_private_combined_replay as bundle
from tools import issue160_private_review_directory as directory
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_native_changed_test_evidence import ready
from tests_unit.test_issue160_local_rerun_handoff import bound
from tests_unit.test_issue160_local_rerun_batch import item_for, roster, frozen
from tests_unit.test_issue160_local_rerun_return import prepare_args


@pytest.fixture
def prepared_batch(bound):
    items = [item_for(bound), item_for(bound, reviewer="reviewer-d", text="Second observation.")]
    values = [returned.prepare_item(*prepare_args(bound, item), authorized=True) for item in items]
    pins = [value["sha256"] for value in values]
    return (bound[10], bound[11], bound[8], bound[9], values, pins), items


def test_ordered_prepared_inputs_reuse_canonical_batch_plan(prepared_batch, bound):
    inputs, items = prepared_batch
    manifest, plan, actual = assembly.build(*inputs, authorized=True)
    assert actual == items
    assert plan == frozen(bound, items)[0]
    p = manifest["payload"]
    assert p["batch_plan_sha256"] == plan["sha256"]
    assert p["ordered_prepared_response_sha256"] == inputs[-1]
    assert p["response_count"] == 2
    assert p["batch_plan_member"]["sha256"] == bundle._sha(directory._json(plan))
    for index, (row, item) in enumerate(zip(p["ordered_response_members"], items), 1):
        assert row["name"] == "response-%03d.json" % index
        assert row["item_sha256"] == gate.digest(item)
        assert row["sha256"] == bundle._sha(directory._json(item))
        assert row["roster_entry_sha256"] == gate.digest(roster([item])[0])
    assert p["closed_task_count"] == p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in assembly.FLAGS)
    assert assembly.build(*inputs, authorized=True) == (manifest, plan, items)


def test_published_directory_reads_and_native_batch_replays(prepared_batch, bound, tmp_path):
    inputs, items = prepared_batch
    target = tmp_path / "batch"
    manifest = assembly.publish(target, *inputs, authorized=True)
    actual, plan, retained = assembly.read(target, manifest["sha256"], authorized=True)
    assert actual == manifest
    assert retained == items
    assert sorted(path.name for path in target.iterdir()) == sorted((assembly.MANIFEST, assembly.PLAN, assembly.RESPONSES))
    assert batch._read_items(target / assembly.RESPONSES, 2) == items
    assert assembly.verify(target, manifest["sha256"], *inputs, authorized=True) == manifest
    journal, jp, report, rp, *_ = inputs
    p = batch.capture(plan, plan["sha256"], journal, jp, report, rp, retained,
                      bound[13], bound[14], authorized=True)["payload"]
    assert p["response_count"] == p["proposed_event_count"] == 2
    custody = assembly.inspect_custody(target, manifest["sha256"], authorized=True)["payload"]
    assert custody["exact_retained_bytes_match_manifest"]
    assert custody["canonical_item_roster_commitments_checked"]
    assert not custody["native_batch_replayed"]
    assert not custody["directory_safe_to_disclose"]
    assert not custody["directory_encrypted"]
    assert custody["closed_task_count"] == 0


@pytest.mark.parametrize("kind", ["missing", "extra", "wrong_pin", "reordered", "duplicate", "bad_pin",
                                  "item_budget", "total_budget", "authorization"])
def test_preparation_requires_exact_bounded_independent_roster(prepared_batch, monkeypatch, kind):
    inputs, _ = prepared_batch
    args = list(inputs)
    values, pins = list(args[4]), list(args[5])
    kwargs = {"authorized": True}
    if kind == "missing":
        values.pop()
    elif kind == "extra":
        values.append(values[0])
    elif kind == "wrong_pin":
        pins[1] = "f"*64
    elif kind == "reordered":
        values.reverse()
    elif kind == "duplicate":
        pins[1] = pins[0]
    elif kind == "bad_pin":
        pins[1] = "HEAD"
    elif kind == "item_budget":
        monkeypatch.setattr(batch, "MAX_ITEM_BYTES", 1)
    elif kind == "total_budget":
        monkeypatch.setattr(batch, "MAX_INPUT_BYTES", max(len(gate.canonical(v["payload"]["item"])) for v in values))
    else:
        kwargs["authorized"] = False
    args[4:6] = [values, pins]
    with pytest.raises(ValueError):
        assembly.build(*args, **kwargs)


def test_reordered_prepared_response_roster_changes_plan_and_manifest(prepared_batch):
    inputs, _ = prepared_batch
    old, plan, _ = assembly.build(*inputs, authorized=True)
    new, other, items = assembly.build(*inputs[:4], list(reversed(inputs[4])),
                                       list(reversed(inputs[5])), authorized=True)
    assert new["sha256"] != old["sha256"]
    assert other["sha256"] != plan["sha256"]
    assert items[0]["response"]["payload"]["reviewer_label"] == "reviewer-d"


@pytest.mark.parametrize("kind", ["extra_root", "extra_response", "missing_response", "changed_item",
                                  "changed_plan", "changed_manifest", "symlink_response", "wrong_pin"])
def test_directory_custody_refuses_changed_members(prepared_batch, tmp_path, kind):
    inputs, _ = prepared_batch
    target = tmp_path / "batch"
    manifest = assembly.publish(target, *inputs, authorized=True)
    pin = manifest["sha256"]
    response = target / assembly.RESPONSES / "response-001.json"
    if kind == "extra_root":
        (target / "unrelated.txt").write_text("private")
    elif kind == "extra_response":
        (target / assembly.RESPONSES / "extra.json").write_text("{}")
    elif kind == "missing_response":
        response.unlink()
    elif kind == "changed_item":
        response.write_bytes(response.read_bytes() + b" ")
    elif kind == "changed_plan":
        plan = target / assembly.PLAN
        plan.write_bytes(plan.read_bytes() + b" ")
    elif kind == "changed_manifest":
        path = target / assembly.MANIFEST
        path.write_bytes(path.read_bytes() + b" ")
    elif kind == "symlink_response":
        response.unlink()
        try:
            response.symlink_to(target / assembly.RESPONSES / "response-002.json")
        except (OSError, NotImplementedError):
            pytest.skip("symlink support required")
    else:
        pin = "f"*64
    with pytest.raises(ValueError):
        assembly.read(target, pin, authorized=True)


def test_publication_is_exclusive_and_protects_existing_inputs(prepared_batch, tmp_path):
    inputs, _ = prepared_batch
    source = tmp_path / "prepared"
    source.mkdir()
    existing = tmp_path / "existing"
    existing.mkdir()
    (existing / "untouched").write_text("private")
    with pytest.raises(ValueError):
        assembly.publish(existing, *inputs, authorized=True)
    with pytest.raises(ValueError, match="overlaps protected input"):
        assembly.publish(source / "nested", *inputs, protected=(source,), authorized=True)
    assert (existing / "untouched").read_text() == "private"
    assert not list(source.iterdir())


def test_failed_publication_cleans_only_new_directory(prepared_batch, tmp_path, monkeypatch):
    inputs, _ = prepared_batch
    unrelated = tmp_path / "unrelated"
    unrelated.write_text("preserve")
    target = tmp_path / "batch"
    original = gate.write_json

    def fail_manifest(path, value):
        if Path(path).name == assembly.MANIFEST:
            raise OSError("synthetic write failure")
        return original(path, value)

    monkeypatch.setattr(gate, "write_json", fail_manifest)
    with pytest.raises(OSError):
        assembly.publish(target, *inputs, authorized=True)
    assert not target.exists()
    assert unrelated.read_text() == "preserve"


def test_custody_does_not_run_native_replay(prepared_batch, tmp_path, monkeypatch):
    inputs, _ = prepared_batch
    target = tmp_path / "batch"
    manifest = assembly.publish(target, *inputs, authorized=True)
    monkeypatch.setattr(changed, "verify", lambda *a, **k: pytest.fail("custody ran native replay"))
    monkeypatch.setattr(batch, "capture", lambda *a, **k: pytest.fail("custody proposed notes"))
    p = assembly.inspect_custody(target, manifest["sha256"], authorized=True)["payload"]
    assert p["response_count"] == 2
    assert p["native_batch_replayed"] is False


def test_manifest_cannot_claim_authority(prepared_batch):
    inputs, _ = prepared_batch
    manifest, _, _ = assembly.build(*inputs, authorized=True)
    for field in ("native_batch_replayed", "prepared_response_authors_authenticated", "directory_encrypted"):
        altered = reseal(manifest, lambda p: p.update({field: True}))
        with pytest.raises(ValueError, match="authority"):
            assembly._header(altered, altered["sha256"])


def test_cli_publish_inspect_and_verify(prepared_batch, tmp_path, capsys):
    inputs, items = prepared_batch
    journal, jp, report, rp, values, pins = inputs
    source = tmp_path / "prepared"
    source.mkdir()
    for i, value in enumerate(values, 1):
        gate.write_json(source / ("prepared-%03d.json" % i), value)
    flags = ["--confirm-private-custody", "--prepared", str(source)]
    for name, value, pin in (("journal", journal, jp), ("changed-test-report", report, rp)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        flags += ["--" + name, str(path), "--" + name + "-sha256", pin]
    pin_path = tmp_path / "pins.json"
    gate.write_json(pin_path, pins)
    flags += ["--prepared-pins", str(pin_path)]
    target = tmp_path / "batch"
    flags += ["--directory", str(target)]
    assert assembly.main(["publish", *flags]) == 0
    mp, pp = capsys.readouterr().out.splitlines()
    manifest, plan, retained = assembly.read(target, mp, authorized=True)
    assert pp == plan["sha256"] and retained == items
    custody = tmp_path / "custody.json"
    assert assembly.main(["inspect-custody", "--directory", str(target), "--manifest-sha256", mp,
                          "--confirm-private-custody", "--output", str(custody)]) == 0
    assert gate.read_json(custody) == assembly.inspect_custody(target, mp, authorized=True)
    verified = tmp_path / "verified.json"
    assert assembly.main(["verify", *flags, "--manifest-sha256", mp, "--output", str(verified)]) == 0
    assert gate.read_json(verified) == manifest
    assert assembly.main(["publish", *flags]) == 2
    assert assembly.main(["verify", *flags, "--manifest-sha256", mp,
                          "--output", str(target / "forbidden.json")]) == 2
