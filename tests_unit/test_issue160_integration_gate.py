"""Read-only integration gate exercised against actual disposable Git histories."""
import copy
import itertools
import json
import os
import subprocess
from pathlib import Path

import pytest

from tools import issue160_integration_gate as gate


def git(root, *args, env=None, data=None):
    return subprocess.run(["git", "-C", str(root), *args], input=data, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=True, env=env).stdout.decode("ascii").strip()


def commit(root, name):
    git(root, "add", "-A")
    git(root, "commit", "-m", name)
    return git(root, "rev-parse", "HEAD")


def write(root, path, text):
    p = root / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "config", "user.name", "Synthetic Integration Fixture")
    git(root, "config", "user.email", "fixture@example.invalid")
    git(root, "config", "core.autocrlf", "false")
    git(root, "config", "core.filemode", "true")
    for path in ("base.txt", "keep.txt", "delete-a.txt", "delete-b.txt", "same.txt", "mode.sh"):
        write(root, path, "base\n")
    return root, commit(root, "base")


def branches(repository, *, conflict=False, prefix=False):
    root, base = repository
    git(root, "checkout", "-qb", "integration", base)
    write(root, "native/new.txt", "native\n")
    write(root, "base.txt", "native edit\n")
    write(root, "same.txt", "identical edit\n")
    (root / "delete-a.txt").unlink()
    if prefix:
        write(root, "prefix", "file\n")
    integration = commit(root, "integration")
    git(root, "checkout", "-qb", "protected", base)
    write(root, "research/new.txt", "protected\n")
    write(root, "same.txt", "identical edit\n")
    (root / "delete-b.txt").unlink()
    git(root, "update-index", "--chmod=+x", "mode.sh")
    # The worktree mode must match the index on POSIX. On Windows the
    # explicit Git index mode is authoritative and core.filemode=false.
    if os.name == "posix":
        (root / "mode.sh").chmod(0o755)
    else:
        git(root, "config", "core.filemode", "false")
    if conflict:
        write(root, "base.txt", "protected edit\n")
    if prefix:
        write(root, "prefix/child.txt", "child\n")
    protected = commit(root, "protected")
    return root, base, integration, protected


def candidate(root, tree, parents, name="combined"):
    """Construct an exact fixture commit without resolving the real checkout."""
    index = root.parent / "candidate-index"
    index.unlink(missing_ok=True)
    env = dict(os.environ, GIT_INDEX_FILE=str(index))
    git(root, "read-tree", "--empty", env=env)
    data = b"".join((entry["mode"] + " " + entry["oid"] + "\t" + path).encode("utf-8") + b"\0"
                    for path, entry in sorted(tree.items()))
    git(root, "update-index", "-z", "--index-info", env=env, data=data)
    oid = git(root, "write-tree", env=env)
    args = ["commit-tree", oid]
    for parent in parents:
        args.extend(("-p", parent))
    args.extend(("-m", name))
    return git(root, *args)


def spec(rows=(), history_mode="both_ancestors", history_basis_sha256=None):
    return {"history_mode": history_mode, "history_basis_sha256": history_basis_sha256, "rows": list(rows)}


def resolution(path, expected, basis="a" * 64):
    return {"path": path, "expected": expected, "basis_sha256": basis}


def actual_union(root, base, integration, protected):
    g = gate.Git(root)
    return gate.compare(*(g.tree(x) for x in (base, integration, protected)), g.object_format)["automatic_tree"]


def test_exact_tree_union_and_unchanged_refs(repository):
    root, base, integration, protected = branches(repository)
    planned = gate.plan(root, base, integration, protected)
    p = planned["payload"]
    assert p["changed_path_counts"] == {"integration_only": 3, "protected_only": 3,
                                        "identical_change": 1, "divergent_change": 0}
    assert p["exact_automatic_union_available"] and p["unresolved_paths"] == []
    union = actual_union(root, base, integration, protected)
    assert "delete-a.txt" not in union and "delete-b.txt" not in union
    assert union["mode.sh"]["mode"] == "100755"
    merged = candidate(root, union, [integration, protected])
    before = git(root, "show-ref"), git(root, "status", "--porcelain"), git(root, "rev-parse", "HEAD")
    result = gate.check(root, planned, planned["sha256"], merged)["payload"]
    assert result["source_content_gate_passed"] and result["exact_content_matches"]
    assert result["required_ancestry_satisfied"] and all(result["ancestor_checks"].values())
    assert result["candidate_tree_sha256"] == p["automatic_union_tree_sha256"]
    assert result["differences"] == []
    for key in ("candidate_code_executed", "full_integration_tests_verified", "ci_passed", "clinical_validation",
                "security_review_verified", "merge_authorized", "deployment_authorized"):
        assert result[key] is False
    assert before == (git(root, "show-ref"), git(root, "status", "--porcelain"), git(root, "rev-parse", "HEAD"))


@pytest.mark.parametrize("kind", ["lost_integration", "lost_protected", "undo_deletion", "mode", "extra", "content"])
def test_exact_candidate_differences_do_not_pass(repository, kind):
    root, base, integration, protected = branches(repository)
    g = gate.Git(root)
    p = gate.plan(root, base, integration, protected)
    tree = actual_union(root, base, integration, protected)
    if kind == "lost_integration":
        del tree["native/new.txt"]
    elif kind == "lost_protected":
        del tree["research/new.txt"]
    elif kind == "undo_deletion":
        tree["delete-a.txt"] = g.tree(base)["delete-a.txt"]
    elif kind == "mode":
        tree["mode.sh"] = g.tree(base)["mode.sh"]
    elif kind == "extra":
        tree["unexpected.txt"] = tree["keep.txt"]
    else:
        tree["base.txt"] = g.tree(base)["base.txt"]
    merged = candidate(root, tree, [integration, protected])
    out = gate.check(root, p, p["sha256"], merged)["payload"]
    assert not out["source_content_gate_passed"] and not out["exact_content_matches"]
    assert len(out["differences"]) == 1 and out["required_ancestry_satisfied"]
    assert out["differences"][0]["state"] in ("unexpected_candidate_path", "missing_candidate_path",
                                                "candidate_content_or_mode_differs")


def test_conflicts_and_independent_resolution_pins(repository):
    root, base, integration, protected = branches(repository, conflict=True, prefix=True)
    g = gate.Git(root)
    p = gate.plan(root, base, integration, protected)
    assert p["payload"]["unresolved_paths"] == ["base.txt", "prefix", "prefix/child.txt"]
    assert p["payload"]["file_directory_conflicts"] == [{"file": "prefix", "descendant": "prefix/child.txt"}]
    assert not p["payload"]["exact_automatic_union_available"]
    tree = actual_union(root, base, integration, protected)
    del tree["prefix"]
    tree["base.txt"] = g.tree(integration)["base.txt"]
    merged = candidate(root, tree, [integration, protected])
    assert not gate.check(root, p, p["sha256"], merged)["payload"]["source_content_gate_passed"]
    rows = [resolution("base.txt", tree["base.txt"]), resolution("prefix", None),
            resolution("prefix/child.txt", tree["prefix/child.txt"])]
    with pytest.raises(gate.GateError, match="every conflict"):
        gate.freeze_resolutions(root, p, p["sha256"], spec(rows[:-1]))
    with pytest.raises(gate.GateError, match="valid combined Git tree"):
        gate.freeze_resolutions(root, p, p["sha256"], spec([rows[0], resolution("prefix", g.tree(integration)["prefix"]), rows[2]]))
    frozen = gate.freeze_resolutions(root, p, p["sha256"], spec(rows))
    assert all(r["kind"] == "conflict_resolution" for r in frozen["payload"]["rows"])
    result = gate.check(root, p, p["sha256"], merged, frozen, frozen["sha256"])["payload"]
    assert result["source_content_gate_passed"] and result["differences"] == []
    assert not frozen["payload"]["external_review_verified_by_software"]
    with pytest.raises(gate.GateError):
        gate.check(root, p, p["sha256"], merged, frozen, "0" * 64)


def test_explicit_integration_edits_and_content_only_mode(repository):
    root, base, integration, protected = branches(repository)
    p = gate.plan(root, base, integration, protected)
    tree = actual_union(root, base, integration, protected)
    tree["integration-notes.txt"] = tree["keep.txt"]
    # A squash/rebase need not preserve both original commits as ancestors.
    squashed = candidate(root, tree, [base])
    rows = [resolution("integration-notes.txt", tree["integration-notes.txt"])]
    strict = gate.freeze_resolutions(root, p, p["sha256"], spec(rows))
    out = gate.check(root, p, p["sha256"], squashed, strict, strict["sha256"])["payload"]
    assert out["exact_content_matches"] and not out["required_ancestry_satisfied"]
    assert not out["source_content_gate_passed"]
    with pytest.raises(gate.GateError):
        gate.freeze_resolutions(root, p, p["sha256"], spec(rows, "content_only"))
    reviewed = gate.freeze_resolutions(root, p, p["sha256"], spec(rows, "content_only", "b" * 64))
    out = gate.check(root, p, p["sha256"], squashed, reviewed, reviewed["sha256"])["payload"]
    assert out["source_content_gate_passed"] and not out["ancestor_checks"]["protected"]
    assert out["history_mode"] == "content_only" and not out["merge_authorized"]
    unrelated = candidate(root, tree, [])
    assert not gate.check(root, p, p["sha256"], unrelated, reviewed, reviewed["sha256"])["payload"]["source_content_gate_passed"]


@pytest.mark.parametrize("kind", ["duplicate", "no_change", "delete_absent", "wrong_basis", "bad_mode", "extra_field", "bad_path", "unknown_history"])
def test_bad_resolution_specs(repository, kind):
    root, base, integration, protected = branches(repository)
    p = gate.plan(root, base, integration, protected)
    tree = actual_union(root, base, integration, protected)
    row = resolution("extra.txt", tree["keep.txt"])
    s = spec([row])
    if kind == "duplicate":
        s["rows"].append(dict(row))
    elif kind == "no_change":
        row.update(path="keep.txt")
    elif kind == "delete_absent":
        row.update(expected=None)
    elif kind == "wrong_basis":
        row.update(basis_sha256="unknown")
    elif kind == "bad_mode":
        row["expected"] = dict(row["expected"], mode="040000")
    elif kind == "extra_field":
        row["approval"] = True
    elif kind == "bad_path":
        row["path"] = "../escape"
    else:
        s["history_mode"] = "ignore_everything"
    with pytest.raises(gate.GateError):
        gate.freeze_resolutions(root, p, p["sha256"], s)


@pytest.mark.parametrize("field,value", [("clinical_validation", True), ("ci_passed", True),
    ("exact_automatic_union_available", False), ("tree_path_counts", {}), ("unresolved_paths", ["invented"])])
def test_resealed_plan_is_not_accepted_as_exact_source_evidence(repository, field, value):
    root, base, integration, protected = branches(repository)
    p = gate.plan(root, base, integration, protected)
    forged = gate.seal(gate.PLAN, dict(p["payload"], **{field: value}))
    with pytest.raises(gate.GateError, match="does not reproduce"):
        gate.verify_plan(root, forged, forged["sha256"])


@pytest.mark.parametrize("raw", [b"truncated", b"\0", b"100644 blob x\tfile\0",
    b"040000 tree " + b"a" * 40 + b"\tx\0", b"100644 blob " + b"a" * 40 + b"\t../x\0",
    b"100644 blob " + b"a" * 40 + b"\tbad\xff\0",
    b"100644 blob " + b"a" * 40 + b"\t.git/config\0",
    (b"100644 blob " + b"a" * 40 + b"\tx\0") * 2])
def test_malformed_git_tree_output(raw):
    with pytest.raises(gate.GateError):
        gate.parse_tree(raw, "sha1")


def test_tree_parser_preserves_modes_and_object_formats():
    for fmt, oid in (("sha1", "a" * 40), ("sha256", "b" * 64)):
        raw = b"".join((mode + " " + kind + " " + oid + "\t" + path).encode("utf-8") + b"\0"
                       for mode, kind, path in (("100644", "blob", "ordinary"), ("100755", "blob", "executable"),
                                                 ("120000", "blob", "link"), ("160000", "commit", "submodule")))
        tree = gate.parse_tree(raw, fmt)
        assert len(tree) == 4 and tree["link"]["mode"] == "120000" and tree["submodule"]["type"] == "commit"
        assert gate._tree_digest(tree) == gate._tree_digest(dict(reversed(list(tree.items()))))


def test_all_single_path_three_way_classifications():
    options = (None, {"mode": "100644", "type": "blob", "oid": "a" * 40},
               {"mode": "100755", "type": "blob", "oid": "a" * 40},
               {"mode": "100644", "type": "blob", "oid": "b" * 40})
    for b, i, p in itertools.product(options, repeat=3):
        result = gate.compare(*({} if x is None else {"x": x} for x in (b, i, p)), "sha1")
        if i == b and p == b:
            assert not result["changes"] and result["automatic_tree"].get("x") == b
        elif i == p:
            assert result["changes"][0]["state"] == "identical_change"
            assert result["automatic_tree"].get("x") == i
        elif i == b:
            assert result["changes"][0]["state"] == "protected_only"
            assert result["automatic_tree"].get("x") == p
        elif p == b:
            assert result["changes"][0]["state"] == "integration_only"
            assert result["automatic_tree"].get("x") == i
        else:
            assert result["unresolved_paths"] == ["x"] and result["changes"][0]["state"] == "divergent_change"


def test_cli_exclusive_report_and_gate_failure(repository, tmp_path):
    root, base, integration, protected = branches(repository)
    prefix = ["--repository", str(root)]
    out = tmp_path / "plan.json"
    assert gate.main([*prefix, "plan", "--base", base, "--integration", integration,
                      "--protected", protected, "--output", str(out)]) == 0
    planned = gate.read_json(out)
    assert gate.main([*prefix, "plan", "--base", base, "--integration", integration,
                      "--protected", protected, "--output", str(out)]) == 2
    assert gate.read_json(out) == planned
    receipt = tmp_path / "fail.json"
    args = [*prefix, "check", "--plan", str(out), "--plan-sha256", planned["sha256"]]
    assert gate.main([*args, "--candidate", protected, "--output", str(receipt)]) == 3
    assert not gate.read_json(receipt)["payload"]["source_content_gate_passed"]
    assert gate.main([*args, "--candidate", "HEAD", "--output", str(tmp_path / "bad.json")]) == 2
    merged = candidate(root, actual_union(root, base, integration, protected), [integration, protected])
    passed = tmp_path / "passed.json"
    assert gate.main([*args, "--candidate", merged, "--output", str(passed)]) == 0
    assert gate.read_json(passed)["payload"]["source_content_gate_passed"]


def test_json_rejects_duplicate_and_nonfinite_and_nonexclusive_write(tmp_path):
    p = tmp_path / "input.json"
    for raw in ('{"a":1,"a":2}', '{"x":NaN}', '{"x":Infinity}'):
        p.write_text(raw, encoding="utf-8")
        with pytest.raises(gate.GateError):
            gate.read_json(p)
    with pytest.raises(gate.GateError):
        gate.write_json(p, {})
    assert p.read_text() == '{"x":Infinity}'


@pytest.mark.parametrize("kind", ["replace", "rewrite", "unlink"])
def test_read_json_refuses_observed_change_during_read(tmp_path, monkeypatch, kind):
    import os
    target = tmp_path / "record.json"
    target.write_bytes(b'{"a":1}')
    replacement = tmp_path / "replacement.json"
    replacement.write_bytes(b'{"a":1}')
    original = os.fstat
    initial = target.stat()
    visits = []

    def interrupted(fd):
        observed = original(fd)
        if (observed.st_dev, observed.st_ino) == (initial.st_dev, initial.st_ino):
            visits.append(True)
            if len(visits) == 2:
                if kind == "replace":
                    replacement.replace(target)
                elif kind == "rewrite":
                    target.write_bytes(b'{"a":2}')
                    os.utime(target, ns=(initial.st_atime_ns, initial.st_mtime_ns + 2_000_000_000))
                else:
                    target.unlink()
                return original(fd)
        return observed

    with monkeypatch.context() as m:
        m.setattr(os, "fstat", interrupted)
        with pytest.raises(gate.GateError):
            gate.read_json(target)
    assert len(visits) == 2


def test_directory_preflight_observes_exact_and_aggregate_limits(tmp_path):
    (tmp_path / "a").write_bytes(b"abc")
    (tmp_path / "b").write_bytes(b"de")
    _, snapshot = gate._capture_directory(tmp_path, ["a", "b"], label="synthetic")
    assert gate._preflight_directory_bytes(snapshot, {"a": 3, "b": 2}, 5) == 5
    assert gate._preflight_directory_bytes(snapshot, {"a": 5, "b": 5}, 5,
                                           exact_sizes={"a": 3, "b": 2}) == 5
    for limits, total, exact in [
        ({"a": 2, "b": 2}, 5, None),
        ({"a": 3, "b": 2}, 4, None),
        ({"a": 3}, 5, None),
        ({"a": 3, "b": 2}, 5, {"a": 2, "b": 2}),
        ({"a": 3, "b": 2}, 5, {"a": 3}),
        ({"a": True, "b": 2}, 5, None),
        ({"a": 3, "b": 2}, True, None),
    ]:
        with pytest.raises(gate.GateError):
            gate._preflight_directory_bytes(snapshot, limits, total, exact_sizes=exact)


def test_empty_directory_preflight_and_regular_read_policies(tmp_path):
    import os
    _, snapshot = gate._capture_directory(tmp_path, [], label="synthetic")
    assert gate._preflight_directory_bytes(snapshot, {}, 0) == 0
    path = tmp_path / "empty"
    path.touch()
    assert gate._read_regular(path, 0, allow_empty=True) == b""
    with pytest.raises(gate.GateError):
        gate._read_regular(path, 1)
    path.write_bytes(b"a")
    os.link(path, tmp_path / "alias")
    assert gate._read_regular(path, 1) == b"a"
    with pytest.raises(gate.GateError):
        gate._read_regular(path, 1, single_link=True)


@pytest.mark.parametrize("size", [0, 1, 65535, 65536, 65537, 131072])
def test_local_command_accepts_exact_output_budget(size):
    import sys
    command = [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'x' * %d)" % size]
    assert gate._bounded_command(command, env=os.environ.copy(), maximum=size, timeout=10) == (
        0, b"x" * size)


@pytest.mark.parametrize("maximum", [0, 1, 65536, 100000])
def test_local_command_refuses_overflow_without_waiting_for_natural_exit(maximum):
    import sys
    import time
    command = [sys.executable, "-c",
               "import sys,time; sys.stdout.buffer.write(b'x' * %d); sys.stdout.flush(); time.sleep(20)"
               % (maximum + 1)]
    start = time.monotonic()
    with pytest.raises(gate.GateError, match="output exceeds limit"):
        gate._bounded_command(command, env=os.environ.copy(), maximum=maximum, timeout=10)
    assert time.monotonic() - start < 10


@pytest.mark.parametrize("script", [
    "import time; time.sleep(20)",
    "import os,time; os.close(1); time.sleep(20)",
    "import sys,time; sys.stdout.write('partial'); sys.stdout.flush(); time.sleep(20)",
])
def test_local_command_deadline_covers_read_and_exit(script):
    import sys
    import time
    start = time.monotonic()
    with pytest.raises(gate.GateError, match="timed out"):
        gate._bounded_command([sys.executable, "-c", script],
                              env=os.environ.copy(), maximum=100, timeout=0.25)
    assert time.monotonic() - start < 10


def test_local_command_reports_exit_without_retaining_stderr():
    import sys
    script = "import sys; sys.stderr.write('private marker' * 100000); sys.exit(7)"
    assert gate._bounded_command([sys.executable, "-c", script], env=os.environ.copy(),
                                 maximum=0, timeout=10) == (7, b"")


@pytest.mark.skipif(os.name != "posix", reason="POSIX process group cleanup")
def test_local_command_deadline_releases_descendant_stdout():
    import sys
    import time
    script = ("import subprocess,sys; subprocess.Popen([sys.executable,'-c',"
              "'import time;time.sleep(20)']); sys.exit(0)")
    start = time.monotonic()
    with pytest.raises(gate.GateError, match="timed out"):
        gate._bounded_command([sys.executable, "-c", script],
                              env=os.environ.copy(), maximum=10, timeout=0.25)
    assert time.monotonic() - start < 10


@pytest.mark.parametrize("maximum,timeout", [(-1, 1), (True, 1), (1, 0), (1, float("inf")),
                                             (1, float("nan")), (1, True)])
def test_local_command_validates_budget_before_launch(monkeypatch, maximum, timeout):
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("invalid command launched"))
    with pytest.raises(gate.GateError, match="resource budget"):
        gate._bounded_command(["unused"], env={}, maximum=maximum, timeout=timeout)


def test_git_read_rejects_live_budget_and_preserves_original_refs(repository, monkeypatch):
    root, base = repository
    reader = gate.Git(root)
    before = git(root, "show-ref")
    monkeypatch.setattr(gate, "MAX_TREE_BYTES", 100)
    with pytest.raises(gate.GateError, match="output exceeds limit"):
        reader.tree(base)
    assert git(root, "show-ref") == before
    assert git(root, "status", "--porcelain") == ""


def test_tree_path_count_checked_before_parsing(monkeypatch):
    raw = b"invalid\0" * 1000
    monkeypatch.setattr(gate, "MAX_PATHS", 999)
    monkeypatch.setattr(gate, "_entry", lambda *a: pytest.fail("excess path roster parsed"))
    with pytest.raises(gate.GateError, match="path limit"):
        gate.parse_tree(raw, "sha1")


@pytest.mark.parametrize("kind", ["oversized_row", "oversized_path", "oversized_header", "prefix"])
def test_tree_parser_bounds_and_prefix_conflicts(kind, monkeypatch):
    monkeypatch.setattr(gate, "MAX_PATH_BYTES", 16)
    row = b"100644 blob " + b"a" * 40 + b"\t"
    if kind == "oversized_row":
        raw = row + b"x" * 10000 + b"\0"
    elif kind == "oversized_path":
        raw = row + b"x" * 17 + b"\0"
    elif kind == "oversized_header":
        raw = b"x" * 80 + b"\tx\0"
    else:
        raw = row + b"x\0" + row + b"x/child\0"
    with pytest.raises(gate.GateError):
        gate.parse_tree(raw, "sha1")


def test_tree_parser_exact_multibyte_path_limit(monkeypatch):
    monkeypatch.setattr(gate, "MAX_PATH_BYTES", 16)
    name = "å" * 8
    raw = b"100644 blob " + b"a" * 40 + b"\t" + name.encode("utf-8") + b"\0"
    assert list(gate.parse_tree(raw, "sha1")) == [name]
    with pytest.raises(gate.GateError):
        gate.parse_tree(raw[:-1] + "å".encode("utf-8") + b"\0", "sha1")


def test_bounded_command_supports_explicit_working_directory(tmp_path):
    import sys
    command = [sys.executable, "-c", "import pathlib; print(pathlib.Path.cwd())"]
    code, raw = gate._bounded_command(command, env=os.environ.copy(), maximum=4096,
                                      timeout=10, cwd=tmp_path)
    assert code == 0
    assert Path(os.fsdecode(raw).strip()).resolve() == tmp_path.resolve()


def test_bounded_command_distinguishes_timeout_and_overflow():
    import sys
    with pytest.raises(gate.CommandTimeout):
        gate._bounded_command([sys.executable, "-c", "import time; time.sleep(20)"],
                              env=os.environ.copy(), maximum=100, timeout=0.25)
    with pytest.raises(gate.CommandOutputLimit):
        gate._bounded_command([sys.executable, "-c", "print('overflow')"],
                              env=os.environ.copy(), maximum=1, timeout=10)
