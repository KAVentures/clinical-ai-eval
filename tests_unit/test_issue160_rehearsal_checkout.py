"""Strict rehearsal checkout tests using real local Git objects."""
import os
from pathlib import Path
import stat

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_rehearsal_checkout as checkout
from tests_unit.test_issue160_dependency_branch_audit import commit, git, put


@pytest.fixture
def native(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic")
    git(root, "config", "user.email", "synthetic@example.invalid")
    put(root, ".gitignore", "ignored/\n")
    put(root, "tests_unit/test_first.py", "def test_first(): pass\n")
    put(root, "empty", "")
    put(root, "nested/source.py", "VALUE = 1\n")
    head = commit(root, "synthetic source")
    return root, head


def test_exact_checkout_reproduces_native_tree_and_raw_byte_denominators(native):
    root, head = native
    value = checkout.verify(root, head)
    tree = gate.Git(root).tree(head)
    assert value == {
        "source_commit": head, "source_tree_sha256": gate._tree_digest(tree),
        "object_format": "sha1", "tracked_file_count": len(tree),
        "tracked_raw_byte_count": sum((root / path).stat().st_size for path in tree),
    }
    assert checkout.verify(root, head) == value
    assert git(root, "status", "--porcelain") == ""


@pytest.mark.parametrize("kind", ["changed", "staged", "deleted", "untracked", "ignored", "head",
                                  "assume_unchanged", "skip_worktree"])
def test_checkout_refuses_hidden_or_visible_worktree_drift(native, kind):
    root, head = native
    path = "nested/source.py"
    if kind == "changed":
        put(root, path, "VALUE = 2\n")
    elif kind == "staged":
        put(root, path, "VALUE = 2\n")
        git(root, "add", path)
    elif kind == "deleted":
        (root / path).unlink()
    elif kind == "untracked":
        put(root, "untracked.txt", "unexpected")
    elif kind == "ignored":
        put(root, "ignored/data", "unexpected")
        assert git(root, "status", "--porcelain") == ""
    elif kind == "head":
        put(root, path, "VALUE = 2\n")
        commit(root, "new head")
    else:
        git(root, "update-index", "--" + kind.replace("_", "-"), path)
        put(root, path, "VALUE = 2\n")
        assert git(root, "status", "--porcelain") == ""
    with pytest.raises(ValueError):
        checkout.verify(root, head)


def test_git_clean_filter_cannot_hide_raw_source_byte_mismatch(native):
    root, _ = native
    # Git clean conversion normalizes CRLF. Raw tracked bytes must still
    # match the pinned blob rather than relying solely on status.
    put(root, ".gitattributes", "nested/source.py text eol=crlf\n")
    head = commit(root, "normalize source")
    (root / "nested/source.py").write_bytes(b"VALUE = 1\r\n")
    # Refresh the normalized index entry, as a checkout with the declared
    # eol conversion would. The pinned blob remains LF, while the actual
    # working bytes are CRLF; status alone now reports a clean checkout.
    git(root, "add", "--renormalize", "nested/source.py")
    assert git(root, "rev-parse", "HEAD") == head
    assert git(root, "status", "--porcelain") == ""
    with pytest.raises(ValueError, match="raw tracked file differs"):
        checkout.verify(root, head)


def test_checkout_requires_root_and_full_commit(native):
    root, head = native
    with pytest.raises(ValueError, match="repository root"):
        checkout.verify(root / "nested", head)
    with pytest.raises(ValueError):
        checkout.verify(root, "HEAD")


@pytest.mark.skipif(os.name != "posix", reason="POSIX executable mode")
def test_executable_bit_checked_even_if_git_ignores_filemode(native):
    root, head = native
    git(root, "config", "core.filemode", "false")
    path = root / "nested/source.py"
    path.chmod(stat.S_IMODE(path.stat().st_mode) | stat.S_IXUSR)
    assert git(root, "status", "--porcelain") == ""
    with pytest.raises(ValueError, match="executable mode differs"):
        checkout.verify(root, head)


def test_committed_executable_file_is_supported(native):
    root, _ = native
    if os.name != "posix":
        pytest.skip("POSIX executable mode")
    path = root / "nested/source.py"
    path.chmod(0o755)
    git(root, "add", "--chmod=+x", "nested/source.py")
    git(root, "commit", "-m", "executable")
    head = git(root, "rev-parse", "HEAD")
    assert checkout.verify(root, head)["source_commit"] == head


def test_committed_symlink_refused(native):
    root, _ = native
    try:
        (root / "link").symlink_to("empty")
    except (OSError, NotImplementedError):
        pytest.skip("symlink support required")
    head = commit(root, "symlink")
    with pytest.raises(ValueError, match="regular tracked"):
        checkout.verify(root, head)


def test_total_and_single_blob_limits(native, monkeypatch):
    root, head = native
    monkeypatch.setattr(checkout, "MAX_CHECKOUT_BYTES", 1)
    with pytest.raises(ValueError, match="byte budget"):
        checkout.verify(root, head)
    monkeypatch.setattr(checkout, "MAX_CHECKOUT_BYTES", 100000)
    monkeypatch.setattr(checkout, "MAX_BLOB_BYTES", 1)
    with pytest.raises(ValueError, match="byte budget"):
        checkout.verify(root, head)


def test_blob_hash_handles_empty_and_chunk_boundaries(tmp_path, monkeypatch):
    path = tmp_path / "blob"
    monkeypatch.setattr(checkout, "CHUNK", 3)
    import hashlib

    for raw in (b"", b"abc", b"abcd", b"a"*100):
        path.write_bytes(raw)
        for fmt in ("sha1", "sha256"):
            expected = hashlib.new(fmt, ("blob %d" % len(raw)).encode() + b"\0" + raw).hexdigest()
            oid, count, _ = checkout._blob(path, fmt, len(raw))
            assert (oid, count) == (expected, len(raw))
