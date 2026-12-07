"""Receipt consistency tests over actual synthetic wheels and installed bytes."""
import copy
import hashlib
import io
import zipfile

import pytest

from tools import issue160_dependency_payload as dep
from tools import issue160_integration_gate as gate
from tools import issue160_payload_receipts as review
from tools import issue160_release_payload as app
from tests_unit.test_issue160_release_payload import DIST, wheel, tree
from tests_unit.test_issue160_dependency_payload import make_wheel

SOURCE = "a" * 40
RELEASES = {"core": "c" * 64, "signing": "d" * 64}
TARGET = {"implementation": "cpython", "python": [3, 12], "platform": "linux-x86_64",
          "machine": "x86_64", "soabi": "cpython-312-x86_64-linux-gnu", "system": "Linux", "libc": ["glibc", "2.39"]}
ERRORS = (ValueError, TypeError, KeyError, AttributeError)


def make_reports(root, profile, application_path, digest, *, installed=True, change=None):
    root.mkdir()
    record = {"name": "clinical-ai-eval", "version": "0.22.1", "sha256": digest,
              "bytes": application_path.stat().st_size}
    distributions = [dep.inspect_distribution(application_path, record)]
    extras = [make_wheel(root, "fixture_dependency", {"fixture_dependency/core.so": b"native"}, pure=False)]
    if profile == "signing":
        extras.append(make_wheel(root, "cryptography", {"cryptography/__init__.py": b"# fixture only"}))
    distributions.extend(dep.inspect_distribution(path, rec) for path, rec, _ in extras)
    distributions.sort(key=lambda r: r["wheel_filename"])
    site = root / "site-packages"
    site.mkdir()
    for path in [application_path] + [e[0] for e in extras]:
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                file = site / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(archive.read(name))
    (site / DIST / "RECORD").write_bytes(b"rewritten")
    (site / DIST / "INSTALLER").write_bytes(b"pip")
    (site / DIST / "direct_url.json").write_bytes(b"private fixture data")
    cache = site / "caeval/__pycache__"
    cache.mkdir()
    (cache / "analysis.cpython-312.pyc").write_bytes(b"unverified")
    if change:
        change(site)
    members = app.inspect_wheel(application_path, digest, DIST)
    source_rows = app.compare_source(app.expected_sources(tree()), members, DIST)
    application_rows = app.compare_installed(site, members, DIST) if installed else None
    a = gate.seal(app.SCHEMA, {"release_id": RELEASES[profile], "source_commit": SOURCE,
                               "source_tree_sha256": "9" * 64, "wheel_filename": application_path.name,
                               "wheel_sha256": digest, "source_rows": source_rows, "installed_rows": application_rows,
                               **app.summarize(source_rows, application_rows)})
    if installed:
        rows, roots, outside = dep.compare_installed(site, distributions)
    else:
        _, _, outside = dep.combine(distributions)
        rows, roots = None, None
    d = gate.seal(dep.SCHEMA, {"release_id": RELEASES[profile], "source_commit": SOURCE, "target": TARGET,
                              "distributions": distributions, "installed_rows": rows, "installed_roots": roots,
                              "non_site_scheme_members": outside, **dep.summary(rows, roots, outside)})
    return {profile + "-application.json": a, profile + "-dependencies.json": d}


@pytest.fixture
def reports(tmp_path):
    path = tmp_path / "clinical_ai_eval-0.22.1-py3-none-any.whl"
    digest = wheel(path)
    return {**make_reports(tmp_path / "core", "core", path, digest),
            **make_reports(tmp_path / "signing", "signing", path, digest)}


def reseal(reports, name):
    doc = reports[name]
    reports[name] = gate.seal(doc["schema"], doc["payload"])


def assess(reports):
    return review.assess(reports, SOURCE, RELEASES)["payload"]


def test_exact_receipt_pairs(reports):
    result = assess(reports)
    assert result["required_payload_receipts_consistent"] is True
    assert result["blockers"] == []
    assert result["distribution_differences"] == ["cryptography"]
    assert all(result[k] is False for k in review.FLAGS)
    assert result["pairs"]["core"]["unverified_bytecode_count"] == 1
    assert "private fixture data" not in gate.canonical(result).decode()


@pytest.mark.parametrize("mask", range(16))
def test_complete_and_partial_rosters(reports, mask):
    selected = {name: reports[name] for i, name in enumerate(review.REPORT_NAMES) if mask & (1 << i)}
    result = assess(selected)
    assert result["required_payload_receipts_consistent"] is (mask == 15)
    assert sum(x.startswith("missing_receipt:") for x in result["blockers"]) == 4 - len(selected)


@pytest.mark.parametrize("name", review.REPORT_NAMES)
@pytest.mark.parametrize("field,value", [("clinical_validation", True), ("merge_authorized", True),
    ("deployment_authorized", True), ("source_commit", "e" * 40), ("release_id", "f" * 64)])
def test_resealed_scope_and_authority_tampering(reports, name, field, value):
    reports[name]["payload"][field] = value
    reseal(reports, name)
    with pytest.raises(ERRORS):
        assess(reports)


@pytest.mark.parametrize("change", ["missing", "changed", "unexpected"])
def test_adverse_native_receipts_remain_visible(tmp_path, change):
    path = tmp_path / "clinical_ai_eval-0.22.1-py3-none-any.whl"
    digest = wheel(path)
    def mutate(site):
        target = site / "caeval/analysis.py"
        if change == "missing":
            target.unlink()
        elif change == "changed":
            target.write_bytes(b"different")
        else:
            (site / "caeval/extra.py").write_bytes(b"unexpected")
    reports = {**make_reports(tmp_path / "core", "core", path, digest, change=mutate),
               **make_reports(tmp_path / "signing", "signing", path, digest)}
    result = assess(reports)
    assert not result["required_payload_receipts_consistent"]
    assert "core:installed_application_matches:not_established" in result["blockers"]
    assert "core:installed_dependency_matches:not_established" in result["blockers"]


def test_bundle_only_does_not_pass(tmp_path):
    path = tmp_path / "clinical_ai_eval-0.22.1-py3-none-any.whl"
    digest = wheel(path)
    reports = {**make_reports(tmp_path / "core", "core", path, digest, installed=False),
               **make_reports(tmp_path / "signing", "signing", path, digest)}
    result = assess(reports)
    assert not result["required_payload_receipts_consistent"]
    assert result["pairs"]["core"]["installed_application_matches"] is None


@pytest.mark.parametrize("mutation", ["source_row_removed", "source_state", "source_map", "installed_row_removed",
    "installed_state", "metadata_bytes", "summary", "bool_count", "wheel_digest", "tree_digest", "source_wheel_bytes"])
def test_application_resealed_inconsistency(reports, mutation):
    name = "core-application.json"
    p = reports[name]["payload"]
    if mutation == "source_row_removed":
        p["source_rows"].pop()
    elif mutation == "source_state":
        p["source_rows"][0]["state"] = "changed_wheel_file"
    elif mutation == "source_map":
        p["source_rows"][0]["source"]["source_path"] = "caeval/wrong.py"
    elif mutation == "installed_row_removed":
        p["installed_rows"].pop()
    elif mutation == "installed_state":
        p["installed_rows"][0]["state"] = "missing_installed_file"
    elif mutation == "metadata_bytes":
        row = next(r for r in p["installed_rows"] if r["state"] == "unverified_installer_metadata")
        row["installed"] = {"bytes": 1, "sha256": "a" * 64, "git_blob_sha1": "b" * 40}
    elif mutation == "summary":
        p["source_payload_matches"] = False
    elif mutation == "bool_count":
        p["unverified_bytecode_count"] = True
    elif mutation == "wheel_digest":
        p["wheel_sha256"] = "2" * 64
    elif mutation == "tree_digest":
        p["source_tree_sha256"] = "3" * 64
    else:
        p["source_rows"][0]["wheel"]["sha256"] = "5" * 64
    reseal(reports, name)
    with pytest.raises(ERRORS):
        assess(reports)


@pytest.mark.parametrize("mutation", ["distribution_removed", "file_removed", "file_order", "bad_relocation",
    "bad_scheme", "bad_expansion", "root_removed", "root_class", "hook", "missing_row", "wheel_owner", "bytes",
    "summary", "non_site", "target", "authority"])
def test_dependency_resealed_inconsistency(reports, mutation):
    name = "signing-dependencies.json"
    p = reports[name]["payload"]
    dist = next(r for r in p["distributions"] if r["distribution"] == "clinical-ai-eval")
    if mutation == "distribution_removed":
        p["distributions"].remove(dist)
    elif mutation == "file_removed":
        dist["files"].pop()
    elif mutation == "file_order":
        dist["files"].reverse()
    elif mutation == "bad_relocation":
        dist["files"][0]["installed_path"] = "unrelated.py"
    elif mutation == "bad_scheme":
        dist["files"][0]["scheme"] = "data"
    elif mutation == "bad_expansion":
        dist["expanded_bytes"] += 1
    elif mutation == "root_removed":
        p["installed_roots"].pop()
    elif mutation == "root_class":
        p["installed_roots"][0]["state"] = "unexpected_unowned_root"
    elif mutation == "hook":
        p["installed_roots"][0]["startup_hook_name"] = not p["installed_roots"][0]["startup_hook_name"]
    elif mutation == "missing_row":
        p["installed_rows"].pop()
    elif mutation == "wheel_owner":
        p["installed_rows"][0]["wheel"]["distribution"] = "foreign"
    elif mutation == "bytes":
        p["installed_rows"][0]["installed"]["sha256"] = "b" * 64
    elif mutation == "summary":
        p["approved_stable_site_payload_matches"] = False
    elif mutation == "non_site":
        p["non_site_scheme_members"] = [{}]
    elif mutation == "target":
        p["target"] = dict(p["target"], machine="arm64")
    else:
        p["installed_runtime_integrity_verified"] = True
    reseal(reports, name)
    with pytest.raises(ERRORS):
        assess(reports)


def pack(items):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
        for name, value in items:
            z.writestr(name, value if isinstance(value, bytes) else gate.canonical(value))
    return output.getvalue()


def test_original_archive(reports):
    raw = pack(reports.items())
    observed = review.read_archive(raw, hashlib.sha256(raw).hexdigest())
    assert observed == reports
    assert assess(observed)["required_payload_receipts_consistent"]
    with pytest.raises(ValueError):
        review.read_archive(raw, "f" * 64)


@pytest.mark.parametrize("mode", ["traversal", "duplicate", "unexpected", "nul", "bad_json", "symlink"])
def test_archive_adversaries(reports, mode):
    name = review.REPORT_NAMES[0]
    other = [(k, v) for k, v in reports.items() if k != name]
    if mode == "traversal":
        raw = pack(other + [("../" + name, reports[name])])
    elif mode == "duplicate":
        with pytest.warns(UserWarning):
            raw = pack(other + [(name, reports[name]), (name, reports[name])])
    elif mode == "unexpected":
        raw = pack(other + [("foreign.json", reports[name])])
    elif mode == "nul":
        raw = pack(other + [(name + "Xhidden", reports[name])]).replace((name + "Xhidden").encode(), (name + "\x00hidden").encode())
    elif mode == "bad_json":
        raw = pack(other + [(name, b'{"schema":1,"schema":2}')])
    else:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o120777 << 16
            z.writestr(info, gate.canonical(reports[name]))
        raw = buf.getvalue()
    with pytest.raises(ERRORS):
        review.read_archive(raw, hashlib.sha256(raw).hexdigest())


def test_archive_size_bound(reports, monkeypatch):
    raw = pack(reports.items())
    monkeypatch.setattr(review, "MAX_ENTRY", 4)
    with pytest.raises(ValueError):
        review.read_archive(raw, hashlib.sha256(raw).hexdigest())


def test_missing_or_unexpected_identity(reports):
    for releases in ({"core": RELEASES["core"]}, {"core": RELEASES["core"], "signing": RELEASES["core"]}):
        with pytest.raises(ValueError):
            review.assess(reports, SOURCE, releases)
    reports["unexpected.json"] = reports[review.REPORT_NAMES[0]]
    with pytest.raises(ValueError):
        assess(reports)


@pytest.mark.parametrize("kind", ["app", "dep"])
@pytest.mark.parametrize("conflict", ["case", "prefix", "directory_alias"])
def test_partial_receipt_refuses_impossible_observed_namespace(reports, kind, conflict):
    name = "core-application.json" if kind == "app" else "core-dependencies.json"
    p = reports[name]["payload"]
    paths = {r["path"] for r in p["installed_rows"]}
    target = next(path for path in paths if path == "caeval/analysis.py")
    extra = {"case": "caeval/ANALYSIS.py", "prefix": target + "/child",
             "directory_alias": "caeval/_DATA/extra.py"}[conflict]
    assert extra not in paths
    p["installed_rows"].append({"path": extra, "wheel": None, "installed": None,
                                "state": "unexpected_installed_file"})
    p["installed_rows"].sort(key=lambda row: row["path"])
    if kind == "app":
        p.update(app.summarize(p["source_rows"], p["installed_rows"]))
    else:
        p.update(dep.summary(p["installed_rows"], p["installed_roots"], p["non_site_scheme_members"]))
    reseal(reports, name)
    # A missing counterpart must not hide an impossible native roster.
    with pytest.raises(ERRORS, match="colliding wheel namespace"):
        assess({name: reports[name]})


def test_application_rewritten_record_cannot_claim_stable_bytes_in_partial_receipt(reports):
    name = "core-application.json"
    p = reports[name]["payload"]
    row = next(r for r in p["installed_rows"] if r["path"] == DIST + "/RECORD")
    row["wheel"] = row["installed"] = app._hashes(b"synthetic")
    row["state"] = "exact_wheel_bytes"
    p.update(app.summarize(p["source_rows"], p["installed_rows"]))
    reseal(reports, name)
    with pytest.raises(ERRORS, match="installer-rewritten RECORD"):
        assess({name: reports[name]})


@pytest.mark.parametrize("kind", ["app", "dep"])
def test_installed_hash_denominator_is_bounded_even_for_resealed_changed_rows(reports, monkeypatch, kind):
    name = "core-application.json" if kind == "app" else "core-dependencies.json"
    p = reports[name]["payload"]
    rows = p["installed_rows"]
    limit = (sum(r["wheel"]["bytes"] for r in rows if r["wheel"] is not None)
             if kind == "app" else sum(d["expanded_bytes"] for d in p["distributions"]))
    # Keep approved wheel sizes within budget; only installed bytes exceed it.
    row = next(r for r in rows if r["path"] == "caeval/analysis.py")
    row["installed"]["bytes"] = limit
    row["state"] = "changed_installed_file"
    if kind == "app":
        monkeypatch.setattr(app, "MAX_TOTAL_BYTES", limit)
        p.update(app.summarize(p["source_rows"], rows))
    else:
        monkeypatch.setattr(dep, "MAX_TOTAL_BYTES", limit)
        p.update(dep.summary(rows, p["installed_roots"], p["non_site_scheme_members"]))
    reseal(reports, name)
    with pytest.raises(ERRORS, match="observed installed aggregate byte budget"):
        assess({name: reports[name]})


@pytest.mark.parametrize("dimension", ["bytes", "files"])
def test_dependency_declared_bundle_budget_precedes_individual_validation(reports, monkeypatch, dimension):
    name = "core-dependencies.json"
    p = reports[name]["payload"]
    if dimension == "bytes":
        monkeypatch.setattr(dep, "MAX_TOTAL_BYTES", sum(d["expanded_bytes"] for d in p["distributions"]) - 1)
    else:
        monkeypatch.setattr(dep, "MAX_FILES", sum(len(d["files"]) for d in p["distributions"]) - 1)
    monkeypatch.setattr(review, "_distribution",
                        lambda *a: pytest.fail("over-budget wheel details validated"))
    with pytest.raises(ERRORS, match="aggregate declared dependency wheel budget"):
        assess({name: reports[name]})


def test_missing_expected_path_not_counted_as_observed_prefix_conflict():
    rows = {"foo/bar": {"state": "missing_installed_file", "installed": None},
            "foo/bar/extra": {"state": "unexpected_installed_file", "installed": None}}
    review._observed_file_budget(rows, 2, 0)
    with pytest.raises(ERRORS, match="file roster"):
        review._observed_file_budget(rows, 0, 0)


@pytest.mark.parametrize("kind", ["app", "dep"])
def test_missing_expected_file_with_observed_child_is_valid_adverse_receipt(reports, kind):
    name = "core-application.json" if kind == "app" else "core-dependencies.json"
    p = reports[name]["payload"]
    row = next(r for r in p["installed_rows"] if r["path"] == "caeval/analysis.py")
    row["installed"] = None
    row["state"] = "missing_installed_file"
    p["installed_rows"].append({"path": "caeval/analysis.py/child", "wheel": None,
                                "installed": None, "state": "unexpected_installed_file"})
    p["installed_rows"].sort(key=lambda row: row["path"])
    if kind == "app":
        p.update(app.summarize(p["source_rows"], p["installed_rows"]))
        validator = review.validate_application
    else:
        p.update(dep.summary(p["installed_rows"], p["installed_roots"], p["non_site_scheme_members"]))
        validator = review.validate_dependencies
    reseal(reports, name)
    # A physically possible adverse report is still evidence, not success.
    assert validator(reports[name], SOURCE, RELEASES["core"]) == p
    assert assess({name: reports[name]})["required_payload_receipts_consistent"] is False


def test_dependency_retained_metadata_limit_matches_native_inspector(reports, monkeypatch):
    name = "core-dependencies.json"
    p = reports[name]["payload"]
    metadata = next(r for r in p["distributions"][0]["files"] if r["wheel_path"].endswith("/RECORD"))
    monkeypatch.setattr(dep, "MAX_METADATA_BYTES", metadata["bytes"] - 1)
    with pytest.raises(ERRORS, match="bounded nonnegative integer"):
        review.validate_dependencies(reports[name], SOURCE, RELEASES["core"])


def test_observed_namespace_counts_shared_prefixes_and_additional_roots():
    row = {"state": "unexpected_installed_file", "installed": None}
    rows = {"one/shared/a": row, "one/shared/b": row}
    # Four implied entries: one, one/shared, and the two files.
    review._observed_file_budget(rows, 2, 0, roots=["one"])
    with pytest.raises(ERRORS, match="implied installed namespace"):
        review._observed_file_budget(rows, 2, 0, roots=["one", "unowned"])
    review._observed_file_budget(rows, 3, 0, roots=["one", "unowned", "empty"])
    with pytest.raises(ERRORS, match="implied installed namespace"):
        review._observed_file_budget(rows, 3, 0, roots=["one", "unowned", "empty", "third"])


def test_namespace_budget_refuses_deep_implicit_paths_before_later_entries():
    def paths():
        yield "root/a/b/c/d/file"
        pytest.fail("over-budget namespace reached another entry")
    with pytest.raises(app.PayloadError, match="implied installed namespace"):
        app._check_namespace(paths(), maximum_entries=5)


def test_missing_rows_do_not_spend_namespace_or_hash_budget():
    rows = {"absent/very/deep/file": {"state": "missing_installed_file", "installed": None},
            "present": {"state": "unexpected_installed_file", "installed": None}}
    review._observed_file_budget(rows, 1, 0, roots=["present", "empty"])
    with pytest.raises(ERRORS, match="implied installed namespace"):
        review._observed_file_budget(rows, 1, 0, roots=["present", "empty", "extra"])
