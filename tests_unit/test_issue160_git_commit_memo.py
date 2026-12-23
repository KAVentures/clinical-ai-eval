"""A verified commit ID is not re-verified, and only success is remembered."""
import subprocess

import pytest

from tools import issue160_integration_gate as gate


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


@pytest.fixture
def repository(tmp_path):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.name", "Synthetic")
    git(tmp_path, "config", "user.email", "synthetic@example.invalid")
    (tmp_path / "a").write_text("a")
    git(tmp_path, "add", "a")
    git(tmp_path, "commit", "-q", "-m", "one")
    return tmp_path


def test_commit_type_is_read_once_but_trees_every_time(repository, monkeypatch):
    head = git(repository, "rev-parse", "HEAD")
    reader = gate.Git(repository)
    calls, original = [], reader._run
    monkeypatch.setattr(reader, "_run", lambda *a, **k: calls.append(a[0]) or original(*a, **k))
    assert reader.tree(head) == reader.tree(head)
    assert reader.ancestor(head, head) is True
    assert calls == ["cat-file", "ls-tree", "ls-tree", "merge-base"]


def test_refusals_are_not_remembered(repository):
    reader = gate.Git(repository)
    tree = git(repository, "rev-parse", "HEAD^{tree}")
    for oid, message in ((tree, "exact commit object"), ("0" * 40, "unavailable")):
        for _ in range(2):
            with pytest.raises(gate.GateError, match=message):
                reader.commit(oid)


def test_missing_object_still_fails_after_verification(repository):
    head = git(repository, "rev-parse", "HEAD")
    reader = gate.Git(repository)
    reader.commit(head)
    (repository / ".git" / "objects" / head[:2] / head[2:]).unlink()
    with pytest.raises(gate.GateError, match="unavailable"):
        reader.tree(head)
