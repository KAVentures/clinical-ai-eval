"""Synthetic wheel/installed RECORD and launcher consistency tests.

No patient data, actual external model calls or installed candidate execution.
"""
import base64
import csv
import hashlib
import io
import os
from pathlib import Path
import sys

import pytest

from tools import issue160_dependency_payload as dep
from tools import issue160_integration_gate as gate
from tools import issue160_install_record_audit as audit
from tools import issue160_release_payload as app
from tests_unit.test_issue160_dependency_payload import make_wheel

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX venv layout")
SOURCE = "a" * 40
RELEASE = "b" * 64
TARGET = {"implementation": "cpython", "python": list(sys.version_info[:2]), "platform": "linux-test",
          "machine": "fixture", "soabi": "fixture", "system": "Linux", "libc": ["", ""]}
ERRORS = (ValueError, OSError)


def put(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)


def record_entry(path, raw):
    if raw is None:
        return (path, "", "")
    checksum = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
    return (path, "sha256=" + checksum, str(len(raw)))


def dump(rows):
    out = io.StringIO(newline="")
    csv.writer(out).writerows(rows)
    return out.getvalue().encode()


def edit(record, transform):
    rows = list(csv.reader(io.StringIO(record.read_text())))
    record.write_bytes(dump(transform(rows)))


def native(site, dists):
    rows, roots, outside = dep.compare_installed(site, dists)
    return gate.seal(dep.SCHEMA, {"release_id": RELEASE, "source_commit": SOURCE, "target": TARGET,
                                 "distributions": sorted(dists, key=lambda x: x["wheel_filename"]),
                                 "installed_rows": rows, "installed_roots": roots,
                                 "non_site_scheme_members": outside, **dep.summary(rows, roots, outside)})


@pytest.fixture
def prepared(tmp_path):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    destination = tmp_path / "release"
    root = destination / "venv"
    site = root / ("lib/python%d.%d/site-packages" % sys.version_info[:2])
    site.mkdir(parents=True)
    bindir = root / "bin"
    bindir.mkdir()
    (bindir / "python").symlink_to(sys.executable)
    put(bindir / "activate", b"bootstrap content not read")
    a = make_wheel(bundle, "clinical_ai_eval", {
        "caeval/__init__.py": b"raise RuntimeError('never import')\n",
        "caeval/model.py": b"# fixture\n",
        "clinical_ai_eval-1.0.dist-info/entry_points.txt": b"[console_scripts]\nclinical-ai-eval = caeval.model:main\n",
        "shared/one.py": b"# first\n",
    })
    b = make_wheel(bundle, "fixture_dependency", {
        "shared/two.py": b"# second\n", "fixture_dependency/core.so": b"native fixture",
        "fixture_dependency-1.0.data/scripts/fixture-tool": b"#!python\n# original\n",
        "fixture_dependency-1.0.data/data/share/fixture/info.txt": b"fixture data",
        "fixture_dependency-1.0.data/headers/fixture.h": b"fixture header",
    })
    dists = []
    up = "../" * len(site.relative_to(root).parts)
    for wheel, record, files in (a, b):
        dist = dep.inspect_distribution(wheel, record)
        dists.append(dist)
        ledger = []
        for row in dist["files"]:
            path = row["installed_path"]
            if path is None or row["state"] == "installer_rewrites_record":
                continue
            raw = files[row["wheel_path"]]
            put(site / path, raw)
            ledger.append(record_entry(path, raw))
        if dist["distribution"] == "clinical-ai-eval":
            put(bindir / "clinical-ai-eval", b"#!/fixture/python\n# generated")
            ledger.append(record_entry(up + "bin/clinical-ai-eval", (bindir / "clinical-ai-eval").read_bytes()))
            for path in ("caeval/__pycache__/model.cpython-313.pyc", "caeval/__pycache__/model.cpython-313.opt-1.pyc"):
                put(site / path, b"unverified bytecode")
                ledger.append(record_entry(path, None))
        else:
            for path in ("bin/fixture-tool", "share/fixture/info.txt", "include/site/python3.13/fixture_dependency/fixture.h"):
                put(root / path, b"installed non-site fixture")
                ledger.append(record_entry(up + path, (root / path).read_bytes()))
        for name, raw in (("INSTALLER", b"pip\n"), ("direct_url.json", b"private fixture URL")):
            path = dist["dist_info"] + "/" + name
            put(site / path, raw)
            ledger.append(record_entry(path, raw))
        name = dist["dist_info"] + "/RECORD"
        ledger.append(record_entry(name, None))
        put(site / name, dump(ledger))
    return destination, site, dists


def inspect(prepared):
    destination, site, dists = prepared
    return audit.audit(destination, native(site, dists), SOURCE, RELEASE)["payload"]


def ledger(prepared, name="clinical_ai_eval"):
    return prepared[1] / (name + "-1.0.dist-info/RECORD")


def rows(result):
    return [r for d in result["distributions"] for r in d["rows"]]


def test_approved_roster_and_unverified_boundaries(prepared):
    p = inspect(prepared)
    assert p["selected_record_consistency_observed"] is True
    assert p["blockers"] == []
    assert all(p[k] is False for k in audit.FLAGS)
    observed = rows(p)
    assert sum(r["state"] == "launcher_matches_installer_record" for r in observed) == 2
    assert sum(r["state"] == "unverified_bytecode" for r in observed) == 2
    assert sum(r["state"] == "unverified_non_site_claim" for r in observed) == 2
    assert sum(r["state"] == "record_self_entry_unverified" for r in observed) == 2
    assert "private fixture URL" not in gate.canonical(p).decode()
    assert str(prepared[0]) not in gate.canonical(p).decode()


@pytest.mark.parametrize("path", ["caeval/__init__.py", "caeval/model.py", "shared/one.py",
                                   "clinical_ai_eval-1.0.dist-info/METADATA", "clinical_ai_eval-1.0.dist-info/WHEEL",
                                   "clinical_ai_eval-1.0.dist-info/entry_points.txt"])
@pytest.mark.parametrize("change", ["omit", "blank", "wrong_hash", "wrong_size"])
def test_approved_record_claim_cannot_be_omitted_or_changed(prepared, path, change):
    def mutate(rows):
        if change == "omit":
            return [r for r in rows if r[0] != path]
        for r in rows:
            if r[0] == path:
                if change == "blank":
                    r[1:] = ["", ""]
                elif change == "wrong_hash":
                    r[1] = "sha256=" + "A" * 43
                else:
                    r[2] = str(int(r[2]) + 1)
        return rows
    edit(ledger(prepared), mutate)
    assert inspect(prepared)["selected_record_consistency_observed"] is False


@pytest.mark.parametrize("change", ["changed", "missing", "omitted_record", "blank_record", "foreign_record", "unexpected", "symlink", "hardlink"])
def test_launcher_fail_closed(prepared, change):
    root = prepared[0] / "venv"
    target = root / "bin/clinical-ai-eval"
    up = "../" * len(prepared[1].relative_to(root).parts)
    claim = up + "bin/clinical-ai-eval"
    if change == "changed":
        target.write_bytes(b"new malicious fixture bytes")
    elif change == "missing":
        target.unlink()
    elif change == "omitted_record":
        edit(ledger(prepared), lambda rs: [r for r in rs if r[0] != claim])
    elif change == "blank_record":
        edit(ledger(prepared), lambda rs: [record_entry(claim, None) if r[0] == claim else r for r in rs])
    elif change == "foreign_record":
        edit(ledger(prepared), lambda rs: [r for r in rs if r[0] != claim])
        edit(ledger(prepared, "fixture_dependency"), lambda rs: rs + [record_entry(claim, target.read_bytes())])
    elif change == "unexpected":
        put(root / "bin/undeclared", b"unapproved")
    elif change == "symlink":
        target.unlink()
        target.symlink_to(root / "bin/activate")
    else:
        other = root / "another"
        os.link(target, other)
    assert inspect(prepared)["selected_record_consistency_observed"] is False


def test_rewritten_launcher_and_self_claim_not_independent_approval(prepared):
    root = prepared[0] / "venv"
    target = root / "bin/clinical-ai-eval"
    target.write_bytes(b"changed launcher and self-declared hash")
    claim = "../" * len(prepared[1].relative_to(root).parts) + "bin/clinical-ai-eval"
    edit(ledger(prepared), lambda rs: [record_entry(claim, target.read_bytes()) if r[0] == claim else r for r in rs])
    p = inspect(prepared)
    assert p["selected_record_consistency_observed"] is True
    assert p["launcher_authenticity_verified"] is False
    assert p["installed_runtime_integrity_verified"] is False


@pytest.mark.parametrize("path", ["/etc/passwd", "../../../../etc/passwd", "caeval/../x", "./caeval/model.py",
    "caeval//model.py", "C:/secret", "\\\\server\\file", "caeval/model.py\x00extra", "caeval/model.py ",
    "../site-packages/caeval/model.py", "../../../lib/python3.13/site-packages/caeval/model.py"])
def test_unsafe_record_paths_rejected(path):
    with pytest.raises(ERRORS):
        audit.parse_record(dump([record_entry(path, None)]), ("lib", "python3.13", "site-packages"))


@pytest.mark.parametrize("checksum,size", [("", "1"), ("sha256=" + "A" * 43, ""),
    ("sha256=" + "A" * 43, "01"), ("sha256=" + "A" * 43, "-1"),
    ("sha256=" + "A" * 42 + "B", "1"), ("md5=AAAA", "1"), ("sha256=" + "A" * 44, "1"),
    ("sha256=" + "A" * 43, "9999999999999")])
def test_invalid_record_claim_encoding(checksum, size):
    with pytest.raises(ERRORS):
        audit.parse_record(dump([("a.py", checksum, size)]), ("lib", "python3.13", "site-packages"))


@pytest.mark.parametrize("path", ["caeval/model.py", "CAEVAL/MODEL.PY"])
def test_duplicate_or_case_alias_claim_rejected(prepared, path):
    edit(ledger(prepared), lambda rs: rs + [record_entry(path, None)])
    with pytest.raises(ERRORS):
        inspect(prepared)


def test_two_distributions_cannot_claim_same_installed_path(prepared):
    edit(ledger(prepared, "fixture_dependency"), lambda rs: rs + [record_entry("caeval/model.py", None)])
    with pytest.raises(ERRORS):
        inspect(prepared)


def test_foreign_approved_file_ownership(prepared):
    edit(ledger(prepared), lambda rs: [r for r in rs if r[0] != "caeval/model.py"])
    edit(ledger(prepared, "fixture_dependency"), lambda rs: rs + [record_entry("caeval/model.py", None)])
    assert any("foreign_approved_file_claim" in b for b in inspect(prepared)["blockers"])


@pytest.mark.parametrize("path", ["caeval/__pycache__/unknown.cpython-313.pyc", "caeval/unknown.py", "foreign.dist-info/INSTALLER"])
def test_unowned_site_claim_is_not_unverified_exception(prepared, path):
    put(prepared[1] / path, b"unexpected")
    edit(ledger(prepared), lambda rs: rs + [record_entry(path, b"unexpected")])
    p = inspect(prepared)
    assert any("unexpected_site_file_claim" in b for b in p["blockers"])


def test_arbitrary_non_site_claim_rejected(prepared):
    root = prepared[0] / "venv"
    put(root / "pyvenv.cfg", b"not an approved data member")
    claim = "../" * len(prepared[1].relative_to(root).parts) + "pyvenv.cfg"
    edit(ledger(prepared), lambda rs: rs + [record_entry(claim, b"not an approved data member")])
    assert any("unexpected_non_site_claim" in b for b in inspect(prepared)["blockers"])


@pytest.mark.parametrize("raw", [b"[console_scripts]\nx=\nx=module:main\n", b"[console_scripts]\nX=a:b\nx=c:d\n",
    b"[console_scripts]\n../bad=a:b\n", b"[DEFAULT]\nx=a:b\n[console_scripts]\n", b"[console_scripts]\nname=\n", b"\xff"])
def test_entry_point_metadata_rejects_ambiguous_names(raw):
    with pytest.raises(ERRORS):
        audit._commands(raw)


def test_entry_point_other_groups_do_not_claim_command():
    assert audit._commands(b"[plugin]\nplugin=x:y\n[console_scripts]\ncli=x:y\n[gui_scripts]\napp=x:y\n") == {"cli", "app"}


def test_missing_record_and_native_tamper_remain_visible(prepared):
    ledger(prepared).unlink()
    p = inspect(prepared)
    assert "record_missing:clinical-ai-eval" in p["blockers"]
    assert "native_stable_payload_not_verified" in p["blockers"]
    assert not p["selected_record_consistency_observed"]


def test_stable_file_and_rewritten_record_still_fail(prepared):
    path = "caeval/model.py"
    (prepared[1] / path).write_bytes(b"tamper")
    edit(ledger(prepared), lambda rs: [record_entry(path, b"tamper") if r[0] == path else r for r in rs])
    p = inspect(prepared)
    assert "native_stable_payload_not_verified" in p["blockers"]
    assert any("record_claim_differs_from_approved_wheel" in b for b in p["blockers"])


def test_unverified_metadata_not_read_for_content(prepared):
    p = inspect(prepared)
    (prepared[1] / "clinical_ai_eval-1.0.dist-info/direct_url.json").write_bytes(b"new private value")
    assert inspect(prepared) == p


def test_bounded_roster_and_bad_csv(monkeypatch):
    site = ("lib", "python3.13", "site-packages")
    with pytest.raises(ERRORS):
        audit.parse_record(dump([record_entry("one.py", None), record_entry("two.py", None)]), site, 1)
    for raw in (b"", b"a,b\n", b'"unterminated', b"\xff"):
        with pytest.raises(ERRORS):
            audit.parse_record(raw, site)
    monkeypatch.setattr(audit, "MAX_RECORD_BYTES", 4)
    with pytest.raises(ERRORS):
        audit.parse_record(b"a.py,,\n", site)


@pytest.mark.parametrize("kind", ["record", "launcher", "late_launcher", "stable_site", "non_site"])
def test_audit_refuses_observed_mutation_after_read(prepared, monkeypatch, kind):
    destination, site, dists = prepared
    receipt = native(site, dists)
    original = audit._read
    seen = []
    root = destination / "venv"

    def interrupted(path, limit):
        raw = original(path, limit)
        # Wait until the specific evidence has already been consumed.
        if kind == "launcher":
            trigger = path == root / "bin/clinical-ai-eval"
        elif kind == "record":
            trigger = path == ledger(prepared)
        elif kind == "non_site":
            trigger = path == root / "bin/fixture-tool"
        else:
            trigger = path == ledger(prepared)
        if trigger and not seen:
            seen.append(path)
            if kind in ("record", "launcher"):
                path.write_bytes(raw + b"changed")
            elif kind == "late_launcher":
                (root / "bin/late-command").write_bytes(b"synthetic")
            elif kind == "stable_site":
                (site / "caeval/model.py").write_bytes(b"changed")
            else:
                (root / "share/fixture/info.txt").write_bytes(b"changed")
        return raw

    monkeypatch.setattr(audit, "_read", interrupted)
    # For non-site observations, mutate after all claim paths have been seen,
    # rather than depending on lexical ordering of launcher and data claims.
    if kind == "non_site":
        monkeypatch.setattr(audit, "_read", original)
        confirm = audit._confirm_paths

        def late(root_arg, observations):
            seen.append(root_arg)
            (root / "share/fixture/info.txt").write_bytes(b"changed")
            return confirm(root_arg, observations)

        monkeypatch.setattr(audit, "_confirm_paths", late)
    with pytest.raises(ERRORS):
        audit.audit(destination, receipt, SOURCE, RELEASE)
    assert seen


def test_audit_record_budget_precedes_any_ledger_read(prepared, monkeypatch):
    destination, site, dists = prepared
    receipt = native(site, dists)
    size = sum(ledger(prepared, name).stat().st_size
               for name in ("clinical_ai_eval", "fixture_dependency"))
    monkeypatch.setattr(audit, "MAX_TOTAL_RECORD_BYTES", size - 1)
    monkeypatch.setattr(audit, "_read", lambda *a, **k: pytest.fail("over-budget audit read"))
    with pytest.raises(audit.RecordError, match="aggregate byte budget"):
        audit.audit(destination, receipt, SOURCE, RELEASE)


def test_native_custody_observation_refuses_change_between_capture_and_audit(prepared):
    destination, site, dists = prepared
    custody = {}
    dep.compare_installed(site, dists, _custody=custody)
    receipt = native(site, dists)
    target = site / "caeval/model.py"
    raw = target.read_bytes()
    target.write_bytes(b"x" * len(raw))
    with pytest.raises(audit.RecordError, match="since native dependency comparison"):
        audit.audit(destination, receipt, SOURCE, RELEASE,
                    _expected_site_snapshot=custody["site"])


def test_audit_custody_not_serialized(prepared):
    destination, site, dists = prepared
    custody = {}
    dep.compare_installed(site, dists, _custody=custody)
    receipt = native(site, dists)
    bound = audit.audit(destination, receipt, SOURCE, RELEASE,
                        _expected_site_snapshot=custody["site"])
    assert bound == audit.audit(destination, receipt, SOURCE, RELEASE)


@pytest.mark.parametrize("line_end", [b"\n", b"\r\n", b"\r"])
def test_installed_record_preserves_quoted_path(line_end):
    raw = b'"a,""quoted"".py",,' + line_end + b"b.py,,"
    rows = audit.parse_record(raw, ("lib", "python3.13", "site-packages"))
    assert [r["site_path"] for r in rows.values()] == ['a,"quoted".py', "b.py"]


def test_installed_record_rejects_wide_row_before_csv_decoding(monkeypatch):
    monkeypatch.setattr(app.csv, "reader", lambda *a, **k: pytest.fail("wide RECORD reached decoder"))
    with pytest.raises(audit.RecordError, match="malformed installed RECORD"):
        audit.parse_record(b"," * (2 * app.MAX_PATH + 257), ("lib", "site-packages"))


@pytest.mark.parametrize("kind", ["malformed", "duplicate_owner"])
def test_complete_ownership_roster_checked_before_any_launcher_read(prepared, monkeypatch, kind):
    destination, site, dists = prepared
    second = ledger(prepared, "fixture_dependency")
    if kind == "malformed":
        second.write_bytes(b'"unterminated')
    else:
        edit(second, lambda rs: rs + [record_entry("caeval/model.py", None)])
    receipt = native(site, dists)
    original = audit._read

    def guarded(path, limit):
        assert path.parent.name != "bin", "launcher read before complete RECORD validation"
        return original(path, limit)

    monkeypatch.setattr(audit, "_read", guarded)
    with pytest.raises(ERRORS):
        audit.audit(destination, receipt, SOURCE, RELEASE)


def test_launcher_aggregate_budget_precedes_all_launcher_reads(prepared, monkeypatch):
    destination, site, dists = prepared
    root = destination / "venv/bin"
    size = sum((root / name).stat().st_size for name in ("clinical-ai-eval", "fixture-tool"))
    receipt = native(site, dists)
    monkeypatch.setattr(audit, "MAX_TOTAL_LAUNCHER_BYTES", size - 1)
    original = audit._read

    def guarded(path, limit):
        assert path.parent != root, "over-budget launcher read"
        return original(path, limit)

    monkeypatch.setattr(audit, "_read", guarded)
    with pytest.raises(audit.RecordError, match="launcher aggregate byte budget"):
        audit.audit(destination, receipt, SOURCE, RELEASE)


def test_launcher_exact_aggregate_budget_preserves_report(prepared, monkeypatch):
    baseline = inspect(prepared)
    root = prepared[0] / "venv/bin"
    size = sum((root / name).stat().st_size for name in ("clinical-ai-eval", "fixture-tool"))
    monkeypatch.setattr(audit, "MAX_TOTAL_LAUNCHER_BYTES", size)
    assert inspect(prepared) == baseline


def test_indexed_non_site_matching_preserves_exact_owner_and_header_suffix():
    outside = [
        {"distribution": owner, "scheme": scheme,
         "wheel_path": "fixture.data/" + scheme + "/" + suffix}
        for owner in ("one", "two") for scheme in ("data", "headers", "scripts")
        for suffix in ("x", "nested/x", "share/a", "include/x")
    ]
    index = audit._index_non_site(outside)
    for owner in ("one", "two", "other"):
        for path in ("x", "nested/x", "share/a", "include/x", "include/a/nested/x",
                     "include/a/include/x", "else/x", "include/xx", "include/a/xx"):
            previous = any(member["distribution"] == owner and (
                member["scheme"] == "data" and path == member["wheel_path"].split("/", 2)[2]
                or member["scheme"] == "headers" and path.startswith("include/") and
                path.endswith("/" + member["wheel_path"].split("/", 2)[2]))
                for member in outside)
            assert audit._matches_non_site(index, owner, path) is previous


def test_indexed_non_site_matching_handles_large_roster_without_rescanning():
    outside = [{"distribution": "fixture", "scheme": "headers",
                "wheel_path": "fixture.data/headers/dir-%05d/file.h" % n}
               for n in range(10000)]
    index = audit._index_non_site(iter(outside))
    assert audit._matches_non_site(index, "fixture", "include/python/dir-09999/file.h")
    assert not audit._matches_non_site(index, "fixture", "include/python/dir-10000/file.h")
    assert not audit._matches_non_site(index, "other", "include/python/dir-09999/file.h")
