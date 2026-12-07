"""Private refresh directory publication, exact receipts and bounded custody."""
import csv
import io
import os
from pathlib import Path
import stat

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_dependency_roster_transition as transition
from tools import issue160_integration_gate as gate
from tools import issue160_private_combined_replay as bundle
from tools import issue160_private_review_directory as directory
from tools import issue160_provider_refresh_directory as workspace
from tools import issue160_provider_refresh_review as refresh
from tools import issue160_provider_roster as provider
from tests_unit.test_issue160_citation_traceability import reseal
from tests_unit.test_issue160_dependency_roster_transition import refreshed
from tests_unit.test_issue160_provider_refresh_review import ready_refresh


def rows(raw):
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))


def publish(tmp_path, args):
    root = tmp_path / "workspace"
    value = workspace.publish(root, *args, authorized=True)
    return root, value


def test_native_workspace_contains_exact_canonical_components_and_navigation(ready_refresh, tmp_path):
    root, manifest = publish(tmp_path, ready_refresh)
    p = manifest["payload"]
    observed, files = workspace.read(root, manifest["sha256"], authorized=True)
    assert observed == manifest
    assert set(files) == set(workspace.MEMBERS)
    assert {path.name for path in root.iterdir()} == {workspace.MANIFEST, *workspace.MEMBERS}
    components = refresh.capture_components(*ready_refresh, authorized=True)
    assert p["refresh_review_sha256"] == components[0]["sha256"]
    assert p["provider_report_sha256"] == ready_refresh[6]
    assert p["previous_roster_sha256"] == ready_refresh[2]
    assert p["proposed_roster_sha256"] == ready_refresh[10]
    assert p["distinct_branch_count"] == 4
    for (name, schema), value in zip(workspace.DOCUMENTS, components):
        assert files[name] == directory._json(value)
        assert value["schema"] == schema
    assert [row["name"] for row in p["members"]] == sorted(workspace.MEMBERS)
    for row in p["members"]:
        raw = files[row["name"]]
        assert row["size_bytes"] == len(raw)
        assert row["sha256"] == bundle._sha(raw)
        if row["name"] in dict(workspace.DOCUMENTS):
            assert row["canonical_document_sha256"] == bundle._json(raw)["sha256"]
        else:
            assert row["canonical_document_sha256"] is None
    assert p["linked_path_reference_count"] == len(rows(files["paths.csv"]))
    assert all(p[key] is False for key in workspace.FLAGS)
    assert p["closed_dependency_count"] == p["closed_requirement_count"] == 0
    assert workspace.build(*ready_refresh, authorized=True) == (manifest, files)
    assert workspace.verify(root, manifest["sha256"], *ready_refresh, authorized=True) == manifest
    if os.name == "posix":
        assert stat.S_IMODE(root.stat().st_mode) == 0o700
        assert all(stat.S_IMODE(path.stat().st_mode) == 0o600 for path in root.iterdir())


def test_workspace_uses_one_native_source_observation_pass(ready_refresh, monkeypatch):
    original = transition.capture_components
    seen = []
    def counted(*args, **kwargs):
        seen.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(transition, "capture_components", counted)
    monkeypatch.setattr(audit, "capture", lambda *a, **k: pytest.fail("duplicate native audit"))
    manifest, files = workspace.build(*ready_refresh, authorized=True)
    assert seen == [1]
    assert manifest["payload"]["refresh_review_sha256"] == bundle._json(files["refresh.json"])["sha256"]


def test_csv_navigation_preserves_historical_only_and_tip_delta_distinctions(ready_refresh):
    _, files = workspace.build(*ready_refresh, authorized=True)
    branches = {row["dependency_pr"]: row for row in rows(files["branches.csv"])}
    paths = {(row["dependency_pr"], row["path"]): row for row in rows(files["paths.csv"])}
    assert branches["1"]["all_nonempty_tip_delta_paths_match_current_candidate"] == "yes"
    assert branches["1"]["all_nonempty_current_proposed_paths_match_candidate"] == "no"
    assert branches["2"]["historical_scope_only"] == "yes"
    assert branches["2"]["current_branch_review_task_id"] == "Not observed"
    assert branches["2"]["tip_delta_path_count"] == "Not observed"
    assert branches["4"]["tip_delta_path_count"] == "0"
    assert branches["4"]["all_nonempty_tip_delta_paths_match_current_candidate"] == "no"
    assert all(row["dependency_closed"] == "no" for row in branches.values())
    link = paths[("2", "omitted.py")]
    assert link["current_link_state"] == "branch_not_in_roster"
    assert link["current_source_task_id"] == "Not observed"
    assert link["previous_link_state"] == "specific_path_task"
    assert link["previous_path_proposed"] == "yes"
    assert link["current_path_proposed"] == "no"
    assert link["prior_review_carried_forward"] == "no"
    assert link["independent_review_required"] == "yes"
    changed = paths[("1", "base.py")]
    assert changed["source_transition_path_sha256"] == "Not observed"
    assert changed["specific_task_transition"] == "changed_context"
    assert changed["previous_source_task_id"] != changed["current_source_task_id"]


def test_csv_formula_guard_is_reused(ready_refresh):
    value = refresh.capture(*ready_refresh, authorized=True)
    malicious = "\u200b=HYPERLINK(\"https://invalid.example\")"
    value["payload"]["branch_review_links"][0]["path_review_links"][0]["path"] = malicious
    first = rows(workspace._path_csv(value))[0]
    assert first["path"].startswith("'\u200b=")


def test_recipient_custody_replays_only_retained_relationships(ready_refresh, tmp_path, monkeypatch):
    root, manifest = publish(tmp_path, ready_refresh)
    def unexpected(*args, **kwargs):
        pytest.fail("recipient custody accessed native source/provider")
    monkeypatch.setattr(gate, "Git", unexpected)
    monkeypatch.setattr(provider, "verify", unexpected)
    monkeypatch.setattr(refresh, "capture_components", unexpected)
    p = workspace.inspect_custody(root, manifest["sha256"], authorized=True)["payload"]
    assert p["exact_retained_bytes_match_manifest"]
    assert p["retained_packet_projections_reproduced"]
    assert p["retained_refresh_links_reproduced"]
    assert p["refresh_review_sha256"] == manifest["payload"]["refresh_review_sha256"]
    assert not p["recipient_native_replay_performed"]
    assert not p["provider_export_verified_by_recipient"]
    assert not p["directory_safe_to_disclose"]
    assert not p["directory_encrypted"]
    assert p["closed_dependency_count"] == 0


@pytest.mark.parametrize("kind", ["extra", "missing", "member_bytes", "manifest_bytes", "wrong_pin", "symlink",
                                  "directory", "root_symlink"])
def test_custody_rejects_noncanonical_or_unsafe_member_roster(ready_refresh, tmp_path, kind):
    root, manifest = publish(tmp_path, ready_refresh)
    pin = manifest["sha256"]
    target = root / "paths.csv"
    if kind == "extra":
        (root / "unexpected.json").write_text("{}")
    elif kind == "missing":
        target.unlink()
    elif kind == "member_bytes":
        target.write_bytes(target.read_bytes() + b"\n")
    elif kind == "manifest_bytes":
        path = root / workspace.MANIFEST
        path.write_bytes(path.read_bytes() + b" ")
    elif kind == "wrong_pin":
        pin = "f"*64
    elif kind == "symlink":
        target.unlink()
        try:
            target.symlink_to(root / "branches.csv")
        except (OSError, NotImplementedError):
            pytest.skip("symlink support required")
    elif kind == "directory":
        target.unlink()
        target.mkdir()
    else:
        alias = tmp_path / "alias"
        try:
            alias.symlink_to(root, target_is_directory=True)
        except (OSError, NotImplementedError):
            pytest.skip("symlink support required")
        root = alias
    with pytest.raises(ValueError):
        workspace.read(root, pin, authorized=True)


def recommit(root, components, files):
    manifest = workspace._manifest(components, files)
    for name, raw in files.items():
        (root / name).write_bytes(raw)
    (root / workspace.MANIFEST).write_bytes(directory._json(manifest))
    return manifest


@pytest.mark.parametrize("name", ["branches.csv", "paths.csv", "previous-audit.json"])
def test_resealed_member_byte_pins_do_not_replace_canonical_navigation(ready_refresh, tmp_path, name):
    root, manifest = publish(tmp_path, ready_refresh)
    _, files = workspace.read(root, manifest["sha256"], authorized=True)
    components = tuple(bundle._json(files[name]) for name, _ in workspace.DOCUMENTS)
    files[name] += b" "
    forged = recommit(root, components, files)
    with pytest.raises(ValueError, match="bytes do not reproduce"):
        workspace.read(root, forged["sha256"], authorized=True)


def test_resealed_packet_must_match_canonical_source_audit(ready_refresh, tmp_path):
    root, manifest = publish(tmp_path, ready_refresh)
    _, files = workspace.read(root, manifest["sha256"], authorized=True)
    components = [bundle._json(files[name]) for name, _ in workspace.DOCUMENTS]
    components[4] = reseal(components[4], lambda p: p.update(path_review_task_count=999))
    files["previous-packets.json"] = directory._json(components[4])
    forged = recommit(root, components, files)
    with pytest.raises(ValueError, match="packet projection differs"):
        workspace.read(root, forged["sha256"], authorized=True)


def test_resealed_refresh_cannot_assign_different_task_link(ready_refresh, tmp_path):
    root, manifest = publish(tmp_path, ready_refresh)
    _, files = workspace.read(root, manifest["sha256"], authorized=True)
    components = [bundle._json(files[name]) for name, _ in workspace.DOCUMENTS]
    def edit(p):
        p["branch_review_links"][0]["path_review_links"][0]["current_review_link"]["source_task_id"] = "f"*64
    components[0] = reseal(components[0], edit)
    files = workspace._files(components)
    forged = recommit(root, components, files)
    with pytest.raises(ValueError, match="refresh projection differs"):
        workspace.read(root, forged["sha256"], authorized=True)


@pytest.mark.parametrize("kind", ["authority", "size", "member", "count", "view_pin"])
def test_manifest_shape_and_authority(ready_refresh, kind):
    manifest, _ = workspace.build(*ready_refresh, authorized=True)
    def edit(p):
        if kind == "authority":
            p["directory_encrypted"] = True
        elif kind == "size":
            p["members"][0]["size_bytes"] = 0
        elif kind == "member":
            p["members"][0]["name"] = "../outside"
        elif kind == "count":
            p["distinct_branch_count"] = True
        else:
            next(row for row in p["members"] if row["name"] == "paths.csv")["canonical_document_sha256"] = "a"*64
    altered = reseal(manifest, edit)
    with pytest.raises(ValueError):
        workspace._header(altered, altered["sha256"])


def test_publication_requires_new_private_directory_outside_repository(ready_refresh, tmp_path, monkeypatch):
    existing = tmp_path / "existing"
    existing.mkdir()
    (existing / "untouched").write_text("private")
    monkeypatch.setattr(refresh, "capture_components", lambda *a, **k: pytest.fail("invalid output replayed"))
    with pytest.raises(ValueError):
        workspace.publish(existing, *ready_refresh, authorized=True)
    with pytest.raises(ValueError, match="overlaps protected input"):
        workspace.publish(ready_refresh[0] / "forbidden", *ready_refresh, authorized=True)
    with pytest.raises(ValueError, match="authorization"):
        workspace.publish(tmp_path / "unapproved", *ready_refresh)
    assert (existing / "untouched").read_text() == "private"


def test_publication_failure_cleans_only_new_directory(ready_refresh, tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    unrelated = tmp_path / "unrelated"
    unrelated.write_text("preserve")
    original = bundle._write_private
    def fail_manifest(path, raw):
        if Path(path).name == workspace.MANIFEST:
            raise OSError("synthetic write failure")
        return original(path, raw)
    monkeypatch.setattr(bundle, "_write_private", fail_manifest)
    with pytest.raises(OSError):
        workspace.publish(root, *ready_refresh, authorized=True)
    assert not root.exists()
    assert unrelated.read_text() == "preserve"


def test_aggregate_budget_refuses_publication_without_partial_directory(ready_refresh, tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    monkeypatch.setattr(workspace, "MAX_DIRECTORY_BYTES", 1)
    with pytest.raises(ValueError, match="aggregate"):
        workspace.publish(root, *ready_refresh, authorized=True)
    assert not root.exists()


def test_native_verify_requires_original_provider_export_even_if_custody_passes(ready_refresh, tmp_path):
    root, manifest = publish(tmp_path, ready_refresh)
    assert workspace.inspect_custody(root, manifest["sha256"], authorized=True)["payload"]["exact_retained_bytes_match_manifest"]
    changed = list(ready_refresh)
    changed[8] = "f"*64
    with pytest.raises(ValueError):
        workspace.verify(root, manifest["sha256"], *changed, authorized=True)


def test_cli_publish_inspect_and_native_verify(ready_refresh, tmp_path, capsys):
    root, old, op, plan, pp, report, rp, export, ep, proposed, np = ready_refresh
    args = ["--repository", str(root), "--confirm-private-custody"]
    for name, value, pin in (("previous-roster", old, op), ("provider-plan", plan, pp),
                             ("provider-report", report, rp), ("provider-export", export, ep),
                             ("proposed-roster", proposed, np)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        args += ["--" + name, str(path), "--" + name + "-sha256", pin]
    target = tmp_path / "workspace"
    args += ["--directory", str(target)]
    assert workspace.main(["publish", *args]) == 0
    pin = capsys.readouterr().out.strip()
    manifest, _ = workspace.read(target, pin, authorized=True)
    custody = tmp_path / "custody.json"
    assert workspace.main(["inspect-custody", "--directory", str(target), "--manifest-sha256", pin,
                           "--confirm-private-custody", "--output", str(custody)]) == 0
    assert gate.read_json(custody) == workspace.inspect_custody(target, pin, authorized=True)
    verified = tmp_path / "verified.json"
    assert workspace.main(["verify", *args, "--manifest-sha256", pin, "--output", str(verified)]) == 0
    assert gate.read_json(verified) == manifest
    assert workspace.main(["publish", *args]) == 2
    assert workspace.main(["verify", *args, "--manifest-sha256", pin,
                           "--output", str(target / "forbidden.json")]) == 2


@pytest.mark.parametrize("kind", ["extra", "removed", "identical_replacement"])
def test_refresh_custody_refuses_mutation_after_last_read(ready_refresh, tmp_path, monkeypatch, kind):
    root, manifest = publish(tmp_path, ready_refresh)
    original = bundle._read_regular
    reads = []
    expected = 1 + len(workspace.MEMBERS)

    def mutate(path, maximum):
        raw = original(path, maximum)
        reads.append(path)
        if len(reads) == expected:
            victim = root / workspace.MANIFEST
            if kind == "extra":
                (root / "unexpected.json").write_bytes(b"{}")
            elif kind == "removed":
                victim.unlink()
            else:
                replacement = tmp_path / "replacement"
                replacement.write_bytes(victim.read_bytes())
                replacement.replace(victim)
        return raw

    monkeypatch.setattr(bundle, "_read_regular", mutate)
    with pytest.raises(gate.GateError):
        workspace.read(root, manifest["sha256"], authorized=True)
    assert len(reads) == expected


@pytest.mark.parametrize("kind", ["changed_member_size", "aggregate"])
def test_manifest_directory_preflight_refuses_before_payload_reads(ready_refresh, tmp_path, monkeypatch, kind):
    root, value = publish(tmp_path, ready_refresh)
    files = {path.name: path.read_bytes() for path in root.iterdir()}
    manifest_name = workspace.MANIFEST
    if kind == "changed_member_size":
        victim = root / next(name for name in sorted(files) if name != manifest_name)
        victim.write_bytes(victim.read_bytes() + b"x")
    else:
        monkeypatch.setattr(workspace, "MAX_DIRECTORY_BYTES", sum(map(len, files.values())) - 1)
    original = workspace.bundle._read_regular
    reads = []

    def spy(path, maximum):
        reads.append(path.name)
        assert path.name == manifest_name, "payload read before full size preflight"
        return original(path, maximum)

    monkeypatch.setattr(workspace.bundle, "_read_regular", spy)
    with pytest.raises(gate.GateError):
        workspace.read(root, value["sha256"], authorized=True)
    assert reads == ([manifest_name] if kind == "changed_member_size" else [])
