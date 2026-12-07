"""Private exact-attempt GET collection and offline replay; no live credentials."""
import copy
from collections import Counter
import os

import pytest

from tools import issue160_ci_evidence as ci
from tools import issue160_ci_provider_export as exporter
from tools import issue160_integration_gate as gate
from tools import issue160_private_combined_replay as bundle
from tools import issue160_private_provider_collection as collection
from tools import issue160_provider_roster as provider
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_cross_pr_provider_review import provider_inputs
from tests_unit.test_issue160_ci_provider_export import fixture_export


class FakeReader:
    def __init__(self, value):
        self.plan = value[7]["ci_plan"]
        self.pin = ci.pin_plan(self.plan)
        self.roster, self.roster_pin = value[3:5]
        self.identity = self.plan["identity"]
        self.citation_plan = value[7]
        self.citation_pin = value[8]
        self.ci_export = fixture_export(value)[2]
        self.provider_export = provider_inputs(value)[0][2]
        self.raw_archives = {}
        expected = collection._artifact_specs(self.identity)
        for (member, name, _, getter), raw in zip(expected, value[13:16]):
            if raw is not None:
                rows = self.ci_export["after"]["artifact_pages"][0]["response"]
                row = getter(rows, self.identity)
                self.raw_archives[row["artifact_id"]] = raw
        self.calls = []
        self.visits = Counter()
        self.modify = lambda endpoint, data: data

    def inputs(self):
        return self.plan, self.pin, self.roster, self.roster_pin

    def __call__(self, endpoint, maximum):
        self.calls.append(endpoint)
        self.visits[endpoint] += 1
        prefix = "repos/" + self.identity["repository"]
        assert endpoint.startswith(prefix)
        path = endpoint[len(prefix):]
        if path == "":
            data = self.provider_export["repository"]
        elif path == "/git/ref/heads/main":
            side = "before" if self.visits[endpoint] == 1 else "after"
            data = self.provider_export[side]["main_ref"]
        elif path.startswith("/pulls?"):
            n = int(path.rsplit("=", 1)[1])
            side = "before" if self.visits[endpoint] == 1 else "after"
            pages = self.provider_export[side]["pages"]
            assert 1 <= n <= len(pages)
            data = pages[n-1]["items"]
        elif path.startswith("/pulls/"):
            n = int(path.rsplit("/", 1)[1])
            data = next(row for row in self.provider_export["details"] if row["number"] == n)
        elif path.startswith("/git/commits/"):
            assert path.rsplit("/", 1)[1] == self.identity["checkout_sha"]
            data = {"sha": self.identity["checkout_sha"], "tree": {"sha": self.identity["checkout_tree_sha"]},
                    "parents": [{"sha": self.identity[key]} for key in ("base_sha", "head_sha")]}
        elif "/actions/artifacts/" in path:
            n = int(path.split("/")[-2])
            raw = self.raw_archives[n]
            assert len(raw) <= maximum
            return raw
        else:
            assert path.startswith("/actions/runs/%d/" % self.identity["run_id"])
            side = "before" if self.visits[endpoint] == 1 else "after"
            snapshot = self.ci_export[side]
            if "/jobs?" in path:
                assert "/attempts/%d/jobs?" % self.identity["run_attempt"] in path
                n = int(path.rsplit("=", 1)[1])
                data = snapshot["job_pages"][n-1]["response"]
            elif "/artifacts?" in path:
                n = int(path.rsplit("=", 1)[1])
                data = snapshot["artifact_pages"][n-1]["response"]
            else:
                assert path.endswith("/attempts/%d" % self.identity["run_attempt"])
                data = snapshot["run"]
        result = self.modify(endpoint, copy.deepcopy(data))
        raw = gate.canonical(result) + b"\n"
        assert len(raw) <= maximum
        return raw


@pytest.fixture
def reader(prepared):
    return FakeReader(prepared)


def collect(reader, **kwargs):
    return collection.collect(reader, *reader.inputs(), authorized=True, **kwargs)


def test_native_exports_reproduce_against_existing_canonical_assessors(reader):
    manifest, files = collect(reader)
    p = manifest["payload"]
    assert p["identity"] == reader.identity
    assert p["projected_ci_snapshots_identical"] and p["current_required_job_success_observed"]
    assert p["provider_scope_blockers"] == []
    assert p["provider_candidate_exact_identity_observed"]
    assert p["downloaded_archive_count"] == 0
    assert p["request_count"] == len(reader.calls) == len(p["requests"])
    assert [row["endpoint"] for row in p["requests"]] == reader.calls
    assert all(row["method"] == "GET" for row in p["requests"])
    ci_value = bundle._json(files["ci-export-input.json"])
    assert exporter.input_pin(ci_value) == p["ci_export_input_sha256"]
    report = exporter.assess(reader.citation_plan, reader.citation_pin, ci_value, p["ci_export_input_sha256"])
    assert report["payload"]["normalized_inputs_available"]
    assert report["payload"]["required_job_success_observed"]
    plan = bundle._json(files["provider-plan.json"])
    export = bundle._json(files["provider-export.json"])
    observed = bundle._json(files["provider-observation.json"])
    assert provider.verify(observed, p["provider_observation_sha256"], plan, p["provider_plan_sha256"],
                           reader.roster, reader.roster_pin, export, p["provider_export_sha256"]) == observed
    assert b"Untrusted prose" in files["provider-before-001.json"]
    assert b"Untrusted prose" not in files["provider-export.json"]
    assert all(not p[key] for key in collection.FLAGS)
    assert p["closed_requirement_count"] == 0
    assert p["total_member_bytes"] == sum(map(len, files.values()))


def test_download_exact_current_archives_and_reject_digest_mismatch(reader):
    manifest, files = collect(reader, download=True)
    p = manifest["payload"]
    assert p["downloaded_archive_count"] == 3
    assert {row["member"] for row in p["expected_archives"] if row["state"] == "original_archive_bytes_retained"} == {
        "original.zip", "citation.zip", "payload.zip"}
    for row in p["expected_archives"]:
        if row["state"] == "original_archive_bytes_retained":
            assert bundle._sha(files[row["member"]]) == row["archive_sha256"]
        else:
            assert row["member"] not in files
    assert not p["native_archive_contents_verified"]


def test_missing_or_unstable_artifact_not_downloaded(reader):
    name = collection._artifact_specs(reader.identity)[0][1]
    page = reader.ci_export["before"]["artifact_pages"][0]["response"]
    page["artifacts"] = [row for row in page["artifacts"] if row["name"] != name]
    page["total_count"] = len(page["artifacts"])
    p = collect(reader, download=True)[0]["payload"]
    assert not p["projected_ci_snapshots_identical"]
    row = next(row for row in p["expected_archives"] if row["member"] == "original.zip")
    assert row["state"] == "metadata_changed_between_snapshots"
    assert row["archive_sha256"] is None
    assert p["downloaded_archive_count"] == 2


def test_wrong_archive_bytes_refused(reader):
    n = next(iter(reader.raw_archives))
    reader.raw_archives[n] += b"tampered"
    with pytest.raises(gate.GateError, match="downloaded archive differs"):
        collect(reader, download=True)


def test_pending_workflow_retains_incomplete_observation(reader):
    for side in ("before", "after"):
        reader.ci_export[side]["run"].update(status="queued", conclusion=None)
        for key in ("jobs", "artifacts"):
            field = "job_pages" if key == "jobs" else "artifact_pages"
            reader.ci_export[side][field] = [{"page": 1, "per_page": 100,
                                              "response": {"total_count": 0, key: []}}]
    p = collect(reader, download=True)[0]["payload"]
    assert p["projected_ci_snapshots_identical"]
    assert not p["current_required_job_success_observed"]
    assert p["current_run_status"] == "queued"
    assert p["downloaded_archive_count"] == 0
    assert all(row["state"] == "not_observed" for row in p["expected_archives"])


def test_same_run_other_attempt_or_merge_tree_refused(reader):
    reader.ci_export["before"]["run"]["run_attempt"] += 1
    with pytest.raises(gate.GateError, match="workflow run identity differs"):
        collect(reader)


def test_wrong_provider_checkout_order_refused(reader):
    def reverse(endpoint, data):
        if "/git/commits/" in endpoint:
            data["parents"].reverse()
        return data
    reader.modify = reverse
    with pytest.raises(gate.GateError, match="provider checkout parents differ"):
        collect(reader)


def test_invalid_scope_refused_before_any_get(reader):
    args = list(reader.inputs())
    args[1] = "f"*64
    with pytest.raises(gate.GateError):
        collection.collect(reader, *args, authorized=True)
    assert reader.calls == []


def test_explicit_custody_and_network_consent_required_before_get(reader, tmp_path):
    root = tmp_path / "out"
    for private, network in ((False, True), (True, False), (1, True), (True, 1)):
        with pytest.raises(gate.GateError):
            collection.prepare(root, *reader.inputs(), reader=reader,
                               authorized=private, network_authorized=network)
    assert not root.exists() and reader.calls == []


@pytest.fixture
def retained(reader, tmp_path):
    root = tmp_path / "retained"
    manifest = collection.prepare(root, *reader.inputs(), reader=reader, download=True,
                                  authorized=True, network_authorized=True)
    return root, manifest, reader.inputs()


def test_offline_inspection_reproduces_exact_bytes_without_cli(retained, monkeypatch):
    root, manifest, args = retained
    monkeypatch.setattr(collection, "GhReader", lambda *a: pytest.fail("offline inspection used live CLI"))
    assert collection.inspect(root, manifest["sha256"], *args, authorized=True) == manifest
    if os.name == "posix":
        assert root.stat().st_mode & 0o077 == 0
        assert all(path.stat().st_mode & 0o077 == 0 for path in root.iterdir())


@pytest.mark.parametrize("kind", ["changed_bytes", "extra", "missing", "symlink", "wrong_pin", "unauthorized"])
def test_corrupt_custody_refused(retained, tmp_path, kind):
    root, manifest, args = retained
    path = root / "provider-export.json"
    pin, allowed = manifest["sha256"], True
    if kind == "changed_bytes":
        path.write_bytes(path.read_bytes()+b" ")
    elif kind == "extra":
        (root / "unexpected.json").write_text("{}")
    elif kind == "missing":
        path.unlink()
    elif kind == "symlink":
        outside = tmp_path / "outside.json"
        outside.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(outside)
    elif kind == "wrong_pin":
        pin = "f"*64
    else:
        allowed = 1
    with pytest.raises(gate.GateError):
        collection.inspect(root, pin, *args, authorized=allowed)


@pytest.mark.parametrize("kind", ["endpoint", "method", "response", "omitted", "authority"])
def test_resealed_manifest_cannot_replace_deterministic_request_sequence(retained, kind):
    root, manifest, args = retained
    p = copy.deepcopy(manifest["payload"])
    if kind == "endpoint":
        p["requests"][0]["endpoint"] += "?page=2"
    elif kind == "method":
        p["requests"][0]["method"] = "POST"
    elif kind == "response":
        p["requests"][0]["member"] = p["requests"][1]["member"]
    elif kind == "omitted":
        p["requests"].pop()
    else:
        p["merge_authorized"] = True
    forged = gate.seal(collection.SCHEMA, p)
    (root / collection.MANIFEST).write_bytes(collection._canonical(forged))
    with pytest.raises(gate.GateError):
        collection.inspect(root, forged["sha256"], *args, authorized=True)


def test_request_count_budget_fails_without_manifest(reader, tmp_path, monkeypatch):
    monkeypatch.setattr(collection, "MAX_REQUESTS", 1)
    root = tmp_path / "out"
    with pytest.raises(gate.GateError, match="request budget"):
        collection.prepare(root, *reader.inputs(), reader=reader, authorized=True, network_authorized=True)
    assert not root.exists()


def test_manifest_last_publication_refuses_partial_directory(reader, tmp_path, monkeypatch):
    root = tmp_path / "interrupted"
    original = bundle._write_private
    def fail(path, raw):
        if path.name == "provider-observation.json":
            raise OSError("synthetic write interruption")
        return original(path, raw)
    monkeypatch.setattr(bundle, "_write_private", fail)
    with pytest.raises(OSError):
        collection.prepare(root, *reader.inputs(), reader=reader, authorized=True, network_authorized=True)
    assert root.is_dir()
    assert not (root / collection.MANIFEST).exists()
    with pytest.raises((gate.GateError, OSError)):
        collection.inspect(root, "f"*64, *reader.inputs(), authorized=True)


def test_cli_collect_and_inspect_explicit_network_boundary(reader, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(collection, "GhReader", lambda timeout: reader)
    plan, cp, roster, rp = reader.inputs()
    plan_path, roster_path = tmp_path / "plan.json", tmp_path / "roster.json"
    gate.write_json(plan_path, plan)
    gate.write_json(roster_path, roster)
    root = tmp_path / "collection"
    common = ["--ci-plan", str(plan_path), "--ci-plan-sha256", cp,
              "--roster", str(roster_path), "--roster-sha256", rp,
              "--directory", str(root), "--confirm-private-custody"]
    assert collection.main(["collect", *common]) == 2
    assert reader.calls == []
    assert collection.main(["collect", *common, "--confirm-network-get"]) == 0
    pin = capsys.readouterr().out.strip()
    output = tmp_path / "inspection.json"
    flags = ["inspect", *common, "--manifest-sha256", pin, "--output", str(output)]
    assert collection.main([*flags, "--confirm-network-get"]) == 2
    assert collection.main(flags) == 0
    assert capsys.readouterr().out.strip() == pin
    assert gate.read_json(output)["sha256"] == pin
    assert collection.main(flags) == 2


@pytest.mark.parametrize("kind", ["extra", "removed", "identical_replacement"])
def test_collection_refuses_mutation_after_last_member(retained, tmp_path, monkeypatch, kind):
    root, manifest, args = retained
    original = bundle._read_regular
    reads = []
    expected = 1 + len(manifest["payload"]["members"])

    def mutate(path, maximum):
        raw = original(path, maximum)
        reads.append(path)
        if len(reads) == expected:
            victim = root / collection.MANIFEST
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
        collection.inspect(root, manifest["sha256"], *args, authorized=True)
    assert len(reads) == expected


@pytest.mark.parametrize("kind", ["changed_member_size", "aggregate"])
def test_manifest_directory_preflight_refuses_before_payload_reads(retained, monkeypatch, kind):
    root, value, _ = retained
    files = {path.name: path.read_bytes() for path in root.iterdir()}
    manifest_name = collection.MANIFEST
    if kind == "changed_member_size":
        victim = root / next(name for name in sorted(files) if name != manifest_name)
        victim.write_bytes(victim.read_bytes() + b"x")
    else:
        monkeypatch.setattr(collection, "MAX_MANIFEST", len(files[manifest_name]))
        monkeypatch.setattr(collection, "MAX_TOTAL", sum(map(len, files.values())) - len(files[manifest_name]) - 1)
    original = collection.bundle._read_regular
    reads = []

    def spy(path, maximum):
        reads.append(path.name)
        assert path.name == manifest_name, "payload read before full size preflight"
        return original(path, maximum)

    monkeypatch.setattr(collection.bundle, "_read_regular", spy)
    with pytest.raises(gate.GateError):
        collection._read(root, value["sha256"])
    assert reads == ([manifest_name] if kind == "changed_member_size" else [])
