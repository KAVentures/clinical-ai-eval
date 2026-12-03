"""Private metadata-only operator workflows, pin preflight and output safety."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_retained_detached_history as history
from caeval import citation_retained_detached_joint_diagnostic as joint
from caeval import citation_retained_detached_joint_diagnostic_cli as joint_cli
from caeval import citation_retained_detached_native_revision_comparison as compare
from caeval import citation_retained_detached_native_revision_comparison_cli as compare_cli
from caeval import citation_retained_detached_revision_sensitivity as sensitivity
from caeval import citation_retained_detached_sensitivity_history as sequence
from caeval import citation_retained_detached_sensitivity_history_cli as sequence_cli
from caeval import citation_retained_detached_sensitivity_structure as structure
from caeval import citation_retained_study_bundle as bundle
from caeval import citation_retained_study_bundle_cli as native
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_study_bundle import prepare, snapshot


@pytest.fixture(scope="module")
def prepared():
    common, refs, pin, _ = prepare("matched", selected=["group_integrity"])
    old = snapshot(common, dict(refs, evidence=[]), pin)
    new = snapshot(common, refs, pin)
    manifest, stage = common[1], common[3]
    rows = []
    for item in (old, new):
        files = export._project(manifest, stage, item["attachment"], item["result"])
        index = export._index(manifest, stage, item["attachment"], item["result"], files)
        rows.append((index, index["sha256"], files))
    a, b = rows
    forward = sensitivity.report(*a, *b)
    reverse = sensitivity.report(*b, *a)
    h = history.inspect([a, b, a])
    change = bundle.compare_references(*common, old, new)
    return {"a": a, "b": b, "forward": forward, "reverse": reverse,
            "history": h, "change": change}


def put(root, name, value):
    path = root / name
    private.write_private_file(path, value)
    return str(path)


@pytest.fixture
def paths(tmp_path, prepared):
    tmp_path.chmod(0o700)
    values = {"previous-index": prepared["a"][0], "current-index": prepared["b"][0],
              "sensitivity": prepared["forward"], "native-change": prepared["change"],
              "history": prepared["history"], "reverse": prepared["reverse"]}
    return {name: (put(tmp_path, name + ".json", value), value["sha256"])
            for name, value in values.items()}


def flags(paths, *names):
    result = []
    for name in names:
        path, pin = paths[name]
        result.extend(("--" + name, path, "--" + name + "-pin", pin))
    return result


def sequence_flags(paths):
    result = flags(paths, "history")
    for name in ("sensitivity", "reverse"):
        path, pin = paths[name]
        result.extend(("--sensitivity", path, pin))
    return result


def independent_index_flags(paths):
    return ["--previous-index-pin", paths["previous-index"][1],
            "--current-index-pin", paths["current-index"][1]]


def block_native_reads(monkeypatch):
    monkeypatch.setattr(native, "_read_export", lambda *a, **kw: pytest.fail("native transport read"))
    monkeypatch.setattr(native, "_pre_inputs", lambda *a: pytest.fail("raw study read"))
    monkeypatch.setattr(native, "_reference_inputs", lambda *a: pytest.fail("raw reference read"))


def test_metadata_structure_cli_matches_in_memory_with_independent_indexes(prepared, paths, tmp_path, monkeypatch):
    block_native_reads(monkeypatch)
    args = [*flags(paths, "sensitivity"), *independent_index_flags(paths)]
    out = tmp_path / "structural.json"
    assert joint_cli.main(["inspect-structure", *args, "--out", str(out)]) == 0
    expected = structure.inspect(prepared["forward"], paths["sensitivity"][1], expected_indexes={
        "previous_index_sha256": paths["previous-index"][1],
        "current_index_sha256": paths["current-index"][1],
    })
    assert private.read_private_file(out) == expected
    checked = tmp_path / "structural-checked.json"
    assert joint_cli.main(["verify-structure", *args, "--receipt", str(out),
                           "--receipt-pin", expected["sha256"], "--out", str(checked)]) == 0
    assert private.read_private_file(checked) == expected


def test_spec_freeze_diagnosis_and_verification_work_offline(prepared, paths, tmp_path, monkeypatch):
    block_native_reads(monkeypatch)
    spec = tmp_path / "spec.json"
    assert joint_cli.main(["freeze-spec", "--enumeration-nodes-per-view", "0",
                           "--total-enumeration-nodes", "0", "--out", str(spec)]) == 0
    frozen = private.read_private_file(spec)
    assert frozen == joint.freeze_spec(0, 0)
    args = [*flags(paths, "sensitivity"), "--spec", str(spec), "--spec-pin", frozen["sha256"]]
    out = tmp_path / "joint.json"
    assert joint_cli.main(["diagnose", *args, "--out", str(out)]) == 0
    expected = joint.report(prepared["forward"], paths["sensitivity"][1], frozen, frozen["sha256"])
    assert private.read_private_file(out) == expected
    checked = tmp_path / "joint-checked.json"
    assert joint_cli.main(["verify-diagnostic", *args, "--receipt", str(out),
                           "--receipt-pin", expected["sha256"], "--out", str(checked)]) == 0
    assert private.read_private_file(checked) == expected


def test_history_cli_replays_entire_ordered_sequence(prepared, paths, tmp_path, monkeypatch):
    block_native_reads(monkeypatch)
    args = sequence_flags(paths)
    out = tmp_path / "sequence.json"
    assert sequence_cli.main(["inspect", *args, "--out", str(out)]) == 0
    expected = sequence.inspect(prepared["history"], paths["history"][1],
                                [(prepared["forward"], paths["sensitivity"][1]),
                                 (prepared["reverse"], paths["reverse"][1])])
    assert private.read_private_file(out) == expected
    checked = tmp_path / "sequence-checked.json"
    assert sequence_cli.main(["verify", *args, "--receipt", str(out),
                              "--receipt-pin", expected["sha256"], "--out", str(checked)]) == 0
    assert private.read_private_file(checked) == expected


def test_history_cli_independent_checkpoint_anchor(prepared, paths, tmp_path):
    p = prepared["history"]["payload"]
    out = tmp_path / "anchored.json"
    args = sequence_flags(paths)
    assert sequence_cli.main(["inspect", *args, "--checkpoint-position", "2",
                              "--checkpoint-pin", p["checkpoint_sha256s"][1],
                              "--out", str(out)]) == 0
    assert private.read_private_file(out)["payload"]["independently_supplied_checkpoint_matched"]


def test_native_exact_comparison_cli_does_not_read_raw_inputs(prepared, paths, tmp_path, monkeypatch):
    block_native_reads(monkeypatch)
    args = flags(paths, "previous-index", "current-index", "sensitivity", "native-change")
    out = tmp_path / "exact.json"
    assert compare_cli.main(["inspect", *args, "--out", str(out)]) == 0
    expected = compare.inspect(prepared["forward"], paths["sensitivity"][1],
                               prepared["change"], paths["native-change"][1],
                               prepared["a"][0], paths["previous-index"][1],
                               prepared["b"][0], paths["current-index"][1])
    assert private.read_private_file(out) == expected
    checked = tmp_path / "exact-checked.json"
    assert compare_cli.main(["verify", *args, "--receipt", str(out),
                             "--receipt-pin", expected["sha256"], "--out", str(checked)]) == 0
    assert private.read_private_file(checked) == expected


@pytest.mark.parametrize("kind", ["joint", "sequence", "compare"])
def test_cli_refuses_existing_output_before_opening_inputs(paths, tmp_path, monkeypatch, kind):
    existing = tmp_path / "exists.json"
    existing.write_text("unchanged", encoding="utf-8")
    monkeypatch.setattr(private, "read_private_file", lambda *a: pytest.fail("unexpected read"))
    if kind == "joint":
        code = joint_cli.main(["inspect-structure", *flags(paths, "sensitivity"), "--out", str(existing)])
    elif kind == "sequence":
        code = sequence_cli.main(["inspect", *sequence_flags(paths), "--out", str(existing)])
    else:
        code = compare_cli.main(["inspect", *flags(paths, "previous-index", "current-index",
                                                  "sensitivity", "native-change"), "--out", str(existing)])
    assert code == 2
    assert existing.read_text(encoding="utf-8") == "unchanged"


def test_invalid_joint_index_pin_syntax_rejected_before_receipt_open(paths, tmp_path, monkeypatch):
    monkeypatch.setattr(private, "read_private_file", lambda *a: pytest.fail("unexpected read"))
    out = tmp_path / "refused.json"
    assert joint_cli.main(["inspect-structure", *flags(paths, "sensitivity"),
                           "--previous-index-pin", "bad", "--current-index-pin", paths["current-index"][1],
                           "--out", str(out)]) == 2
    assert not out.exists()


def test_independent_index_pins_must_be_supplied_together(paths, tmp_path, monkeypatch):
    monkeypatch.setattr(private, "read_private_file", lambda *a: pytest.fail("unexpected read"))
    out = tmp_path / "refused.json"
    assert joint_cli.main(["inspect-structure", *flags(paths, "sensitivity"),
                           "--previous-index-pin", paths["previous-index"][1], "--out", str(out)]) == 2
    assert not out.exists()


def test_bad_frozen_computational_spec_refused_before_sensitivity_read(prepared, paths, tmp_path, monkeypatch):
    spec = joint.freeze_spec(1, 1)
    bad = qual.seal(joint.SPEC, dict(spec["payload"], research_only=False))
    path = put(tmp_path, "bad-spec.json", bad)
    original = private.read_private_file
    reads = []
    def track(filename):
        reads.append(filename)
        if filename != path:
            pytest.fail("unexpected sensitivity read")
        return original(filename)
    monkeypatch.setattr(private, "read_private_file", track)
    out = tmp_path / "refused.json"
    assert joint_cli.main(["diagnose", *flags(paths, "sensitivity"), "--spec", path,
                           "--spec-pin", bad["sha256"], "--out", str(out)]) == 2
    assert reads == [path]
    assert not out.exists()


def test_wrong_sensitivity_sequence_order_refused_before_second_receipt_read(paths, tmp_path, monkeypatch):
    original = private.read_private_file
    reads = []
    def track(path):
        reads.append(path)
        if path == paths["sensitivity"][0]:
            pytest.fail("unexpected second receipt read")
        return original(path)
    monkeypatch.setattr(private, "read_private_file", track)
    args = flags(paths, "history")
    for name in ("reverse", "sensitivity"):
        args.extend(("--sensitivity", *paths[name]))
    out = tmp_path / "refused.json"
    assert sequence_cli.main(["inspect", *args, "--out", str(out)]) == 2
    assert reads == [paths["history"][0], paths["reverse"][0]]
    assert not out.exists()


def test_history_wrong_anchor_refused_before_adjacent_receipt_read(paths, tmp_path, monkeypatch):
    original = private.read_private_file
    reads = []
    def track(path):
        reads.append(path)
        if path != paths["history"][0]:
            pytest.fail("unexpected sensitivity read")
        return original(path)
    monkeypatch.setattr(private, "read_private_file", track)
    out = tmp_path / "refused.json"
    assert sequence_cli.main(["inspect", *sequence_flags(paths), "--checkpoint-position", "1",
                              "--checkpoint-pin", d("wrong"), "--out", str(out)]) == 2
    assert reads == [paths["history"][0]]
    assert not out.exists()


def test_native_compare_bad_index_refused_before_native_change_read(paths, tmp_path, monkeypatch):
    original = private.read_private_file
    reads = []
    def track(path):
        reads.append(path)
        if path == paths["native-change"][0]:
            pytest.fail("unexpected native change read")
        return original(path)
    monkeypatch.setattr(private, "read_private_file", track)
    changed = dict(paths, **{"current-index": (paths["current-index"][0], d("bad independent pin"))})
    out = tmp_path / "refused.json"
    assert compare_cli.main(["inspect", *flags(changed, "previous-index", "current-index",
                                              "sensitivity", "native-change"), "--out", str(out)]) == 2
    assert reads == [paths["previous-index"][0], paths["current-index"][0]]
    assert not out.exists()


def test_native_comparison_receipt_authority_claim_refused_before_other_inputs(prepared, paths, tmp_path, monkeypatch):
    original = compare.inspect(prepared["forward"], paths["sensitivity"][1],
                               prepared["change"], paths["native-change"][1],
                               prepared["a"][0], paths["previous-index"][1],
                               prepared["b"][0], paths["current-index"][1])
    altered = qual.seal(compare.SCHEMA, dict(original["payload"], clinical_validation=True))
    path = put(tmp_path, "bad-comparison.json", altered)
    read = private.read_private_file
    def track(filename):
        if filename != path:
            pytest.fail("unexpected input read")
        return read(filename)
    monkeypatch.setattr(private, "read_private_file", track)
    out = tmp_path / "refused.json"
    assert compare_cli.main(["verify", *flags(paths, "previous-index", "current-index", "sensitivity", "native-change"),
                             "--receipt", path, "--receipt-pin", altered["sha256"],
                             "--out", str(out)]) == 2
    assert not out.exists()


def test_stdout_is_metadata_only_and_does_not_disclose_path(paths, tmp_path, capsys):
    out = tmp_path / "structure.json"
    assert joint_cli.main(["inspect-structure", *flags(paths, "sensitivity"), "--out", str(out)]) == 0
    printed = capsys.readouterr()
    assert str(tmp_path) not in printed.out + printed.err
    assert "Synthetic" not in printed.out + printed.err
    assert "research_only" in printed.out
