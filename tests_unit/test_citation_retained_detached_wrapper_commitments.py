"""Detached wrapper commitments and metadata-only index rejection.

The native export fixture is the source of truth for the canonical
assembly. No test fabricates a clinical reference label or interprets a
transport commitment as independent scientific validation.
"""
import copy
import os

import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_retained_study_bundle as bundle
from caeval import citation_retained_study_bundle_cli as cli
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_retained_study_export import fixture


@pytest.fixture(scope="module", params=[
    ("matched", []),
    ("matched", ["source_lineage"]),
    ("matched", ["group_routing", "group_integrity"]),
    ("matched", list(bundle.COMPONENTS)),
    ("protected", []),
    ("protected", ["source_lineage"]),
    ("protected", list(bundle.COMPONENTS)),
], ids=["matched-none", "matched-lineage", "matched-reference-dependent",
        "matched-all", "protected-none", "protected-lineage", "protected-all"])
def native(request):
    scope, selected = request.param
    return fixture(scope, selected=selected)


@pytest.fixture(scope="module")
def compact():
    return fixture("matched", selected=[])


def reindex(package, mutate):
    payload = copy.deepcopy(package["index"]["payload"])
    mutate(payload)
    return qual.seal(export.INDEX, payload)


def entry(payload, role):
    return next(row for row in payload["entries"] if row["role"] == role)


def test_native_wrappers_reconstruct_exactly_for_component_selections(native):
    args, package = native
    stage, result = export._reconstruct_wrappers(package["index"], package["files"])
    assert stage == args[3]
    assert result == args[-2]
    assert stage["sha256"] == package["index"]["payload"]["prepared_sha256"]
    assert result["sha256"] == package["index"]["payload"]["study_result_sha256"]
    assert qual.canonical(stage) == qual.canonical(args[3])
    assert qual.canonical(result) == qual.canonical(args[-2])
    assert set(result["payload"]["supplements"]) == set(package["files"]) - set(export.BASE_ROLES)
    assert stage["payload"]["source_lineage"] == package["files"].get("source_lineage")


def test_canonical_reconstruction_does_not_depend_on_file_mapping_order(native):
    _, package = native
    files = dict(reversed(list(package["files"].items())))
    assert export._reconstruct_wrappers(package["index"], files) == export._reconstruct_wrappers(
        package["index"], package["files"])


def test_inspection_still_does_not_claim_independent_scientific_replay(native):
    _, package = native
    result = export.inspect(package["index"], package["index"]["sha256"], package["files"])
    assert result["detached_integrity_verified"] is True
    for field in ("original_bundle_independently_replayed", "author_identity_authenticated",
                  "clinical_validation", "decision_grade", "deployment_authorized"):
        assert result[field] is False


def test_wrong_prepared_commitment_rejected_even_when_attachment_rebound(compact):
    _, package = compact
    files = copy.deepcopy(package["files"])
    attachment = files["reference_attachment"]
    body = copy.deepcopy(attachment["payload"])
    body["prepared_sha256"] = "0"*64
    changed = qual.seal(attachment["schema"], body)
    files["reference_attachment"] = changed

    def mutate(p):
        p["prepared_sha256"] = body["prepared_sha256"]
        p["reference_attachment_sha256"] = changed["sha256"]
        entry(p, "reference_attachment").update(export._native("reference_attachment", changed))
        p["aggregate_canonical_receipt_bytes"] = sum(row["canonical_bytes"] for row in p["entries"])

    index = reindex(package, mutate)
    with pytest.raises(ValueError, match="reconstructed prepared pin differs"):
        export.inspect(index, index["sha256"], files)


def test_wrong_result_commitment_rejected_without_original_inputs(compact, monkeypatch):
    _, package = compact
    index = reindex(package, lambda p: p.update(study_result_sha256="0"*64))
    monkeypatch.setattr(bundle, "report", lambda *a, **k: pytest.fail("unexpected scientific report replay"))
    monkeypatch.setattr(bundle, "prepare", lambda *a, **k: pytest.fail("unexpected preparation replay"))
    with pytest.raises(ValueError, match="reconstructed study result pin differs"):
        export.inspect(index, index["sha256"], package["files"])


def test_reconstruction_cannot_omit_selected_lineage(native):
    _, package = native
    if "source_lineage" not in package["files"]:
        pytest.skip("lineage not selected")
    files = dict(package["files"])
    del files["source_lineage"]
    with pytest.raises(ValueError, match="prepared pin differs"):
        export._reconstruct_wrappers(package["index"], files)


def test_reconstruction_cannot_omit_selected_reference_dependent_supplement(native):
    _, package = native
    roles = set(package["files"]) & {"group_routing", "group_integrity"}
    if not roles:
        pytest.skip("reference-dependent component not selected")
    files = dict(package["files"])
    del files[sorted(roles)[0]]
    with pytest.raises(ValueError, match="study result pin differs"):
        export._reconstruct_wrappers(package["index"], files)


@pytest.mark.parametrize("mutate", [
    lambda p: p.update(scope="invalid"),
    lambda p: p.update(input_manifest_sha256="invalid"),
    lambda p: p.update(prepared_sha256="invalid"),
    lambda p: p.update(reference_attachment_sha256="invalid"),
    lambda p: p.update(study_result_sha256="invalid"),
    lambda p: p.update(handoff_sha256="invalid"),
    lambda p: p.update(input_manifest_sha256="0"*64),
    lambda p: p.update(reference_attachment_sha256="0"*64),
    lambda p: p.update(handoff_sha256="0"*64),
    lambda p: p.update(classification="public"),
    lambda p: p.update(original_bundle_replayed_at_export=False),
    lambda p: p.update(original_bundle_replayed_at_export=1),
    lambda p: p.update(raw_inputs_included=True),
    lambda p: p.update(anonymization_established=True),
    lambda p: p.update(author_identity_authenticated=True),
    lambda p: p.update(actual_provider_execution_verified=True),
    lambda p: p.update(clinical_validation=True),
    lambda p: p.update(decision_grade=True),
    lambda p: p.update(deployment_authorized=True),
    lambda p: p.update(aggregate_canonical_receipt_bytes=True),
    lambda p: p.update(aggregate_canonical_receipt_bytes=0),
    lambda p: p.update(aggregate_canonical_receipt_bytes=p["aggregate_canonical_receipt_bytes"]+1),
    lambda p: p.update(entries=[]),
    lambda p: p["entries"].pop(),
    lambda p: p["entries"].append(copy.deepcopy(p["entries"][0])),
    lambda p: p["entries"].reverse(),
    lambda p: p["entries"][0].update(role="../outside"),
    lambda p: p["entries"][0].update(role="index"),
    lambda p: p["entries"][0].update(role=[]),
    lambda p: p["entries"][0].update(schema="unrelated/1"),
    lambda p: p["entries"][0].update(native_sha256="invalid"),
    lambda p: p["entries"][0].update(role_bound_sha256="invalid"),
    lambda p: p["entries"][0].update(canonical_bytes=True),
    lambda p: p["entries"][0].update(canonical_bytes=0),
    lambda p: p["entries"][0].update(canonical_bytes=qual.MAX_JSON+1),
    lambda p: p["entries"][0].update(unexpected=True),
    lambda p: p.update(missing_required_components=["unknown"]),
    lambda p: p.update(missing_required_components=["source_lineage","source_lineage"]),
    lambda p: p["missing_required_components"].reverse(),
    lambda p: p.update(all_required_components_replayed=True),
    lambda p: p.update(all_required_components_replayed=0),
    lambda p: p.update(limitations=[]),
    lambda p: p.update(limitations=[False]),
    lambda p: p.update(limitations=[""]),
    lambda p: p.update(limitations=["x"*2001]),
    lambda p: p.update(unexpected=True),
])
def test_bad_header_refused_without_other_receipt_access(compact, tmp_path, monkeypatch, mutate):
    _, package = compact
    index = reindex(package, mutate)
    tmp_path.chmod(0o700)
    private.write_private_file(tmp_path/"index.json", index)
    original = private._read_at
    if private.supported():
        visited = []
        def read(fd, name, stamp):
            visited.append(name)
            assert name == "index.json", "member opened before invalid header rejected"
            return original(fd, name, stamp)
        monkeypatch.setattr(private, "_read_at", read)
        monkeypatch.setattr(private, "_read_members", lambda *a, **k: pytest.fail("unexpected member read"))
    else:
        visited = []
        original_read = private.io.read
        def read(path):
            visited.append(path.name)
            assert path.name == "index.json"
            return original_read(path)
        monkeypatch.setattr(private.io, "read", read)
        monkeypatch.setattr(private, "_read_path", lambda *a, **k: pytest.fail("unexpected member read"))
    with pytest.raises(ValueError):
        cli._read_export(tmp_path, index["sha256"])
    assert visited == ["index.json"]


def test_header_claimed_budget_checked_before_reading_any_member(compact, monkeypatch):
    _, package = compact
    p = package["index"]["payload"]
    monkeypatch.setattr(export, "MAX_EXPORT_BYTES", p["aggregate_canonical_receipt_bytes"]-1)
    with pytest.raises(ValueError, match="aggregate detached evidence budget"):
        export._index_header(package["index"], package["index"]["sha256"])


def test_header_exact_budget_is_accepted(compact, monkeypatch):
    _, package = compact
    p = package["index"]["payload"]
    monkeypatch.setattr(export, "MAX_EXPORT_BYTES", p["aggregate_canonical_receipt_bytes"])
    actual, entries = export._index_header(package["index"], package["index"]["sha256"])
    assert actual == p
    assert list(entries) == sorted(package["files"])


def test_header_supplied_component_cannot_be_missing(native):
    _, package = native
    supplied = sorted(set(package["files"]) & set(bundle.COMPONENTS))
    if not supplied:
        pytest.skip("no components selected")
    def mutate(p):
        p["missing_required_components"] = sorted(set(p["missing_required_components"]) | {supplied[0]})
        p["all_required_components_replayed"] = False
    index = reindex(package, mutate)
    with pytest.raises(ValueError, match="supplied component declared missing"):
        export._index_header(index, index["sha256"])


def test_header_valid_role_roster_is_fixed_not_derived_from_file_names(native):
    _, package = native
    assert cli._index_roles(package["index"], package["index"]["sha256"]) == sorted(package["files"])


def test_header_and_in_memory_inspection_share_error_boundary(compact, monkeypatch):
    _, package = compact
    index = reindex(package, lambda p: p.update(study_result_sha256="bad"))
    monkeypatch.setattr(export, "_native", lambda *a: pytest.fail("member inspected before header"))
    with pytest.raises(ValueError):
        export.inspect(index, index["sha256"], package["files"])


def test_valid_header_does_not_substitute_for_member_checks(compact):
    _, package = compact
    files = dict(package["files"])
    files["original_report"] = files["handoff"]
    export._index_header(package["index"], package["index"]["sha256"])
    with pytest.raises(ValueError, match="differs from index"):
        export.inspect(package["index"], package["index"]["sha256"], files)


def test_full_verification_still_calls_original_bundle_replay(compact, monkeypatch):
    args, package = compact
    called = []
    original = bundle.verify
    def track(*args, **kwargs):
        called.append(True)
        return original(*args, **kwargs)
    monkeypatch.setattr(bundle, "verify", track)
    assert export.verify(*args, package["index"], package["index"]["sha256"],
                         package["files"]) == package["index"]
    assert called == [True]
