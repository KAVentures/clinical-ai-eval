"""Strict native checkout checks for an explicitly authorized local rehearsal.

These checks reduce accidental scope drift; they are not a sandbox and
cannot attest that trusted test code did not temporarily change a file.
A dedicated checkout must use exact raw tracked bytes, no symlinks,
gitlinks, ignored/untracked files, or skip-worktree/assume-unchanged flags.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat

from . import issue160_integration_gate as gate

MAX_CHECKOUT_BYTES = 2 * 1024 * 1024 * 1024
MAX_BLOB_BYTES = 256 * 1024 * 1024
CHUNK = 1024 * 1024


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _path(root, name):
    parts = gate._path(name).split("/")
    current = root
    for part in parts[:-1]:
        current = current / part
        gate.require(current.is_dir() and not current.is_symlink(),
                     "rehearsal tracked parent is not a regular directory")
    result = current / parts[-1]
    gate.require(result.is_file() and not result.is_symlink(),
                 "rehearsal tracked path is not a regular file")
    return result


def _blob(path, fmt, maximum):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) |
                 getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        gate.require(stat.S_ISREG(before.st_mode) and 0 <= before.st_size <= maximum,
                     "rehearsal tracked file exceeds byte budget or is not regular")
        hash_value = hashlib.new(fmt)
        hash_value.update(("blob %d" % before.st_size).encode("ascii") + b"\0")
        count = 0
        while True:
            data = stream.read(min(CHUNK, before.st_size - count + 1))
            if not data:
                break
            count += len(data)
            gate.require(count <= before.st_size, "rehearsal tracked file changed during read")
            hash_value.update(data)
        after = os.fstat(stream.fileno())
        gate.require(count == before.st_size == after.st_size and
                     before.st_mtime_ns == after.st_mtime_ns and
                     before.st_ctime_ns == after.st_ctime_ns,
                     "rehearsal tracked file changed during read")
    return hash_value.hexdigest(), count, before.st_mode


def _clean(git, commit):
    root = Path(git.repository)
    top = Path(os.fsdecode(git._run("rev-parse", "--show-toplevel").rstrip(b"\n"))).resolve(strict=True)
    gate.require(top == root, "rehearsal requires repository root")
    same(git._run("rev-parse", "--verify", "HEAD").decode("ascii").strip(),
         commit, "rehearsal checkout HEAD differs from exact source")
    status = git._run("status", "--porcelain=v1", "-z", "--untracked-files=all",
                      "--ignored=matching", "--ignore-submodules=none")
    gate.require(not status, "rehearsal checkout has tracked, untracked or ignored changes")
    flags = git._run("ls-files", "-v", "-z")
    for record in flags.split(b"\0"):
        if record:
            # H means normal tracked entry. Lowercase flags are
            # assume-unchanged; S denotes skip-worktree.
            gate.require(record.startswith(b"H "), "rehearsal index has unsupported tracked flags")


def verify(repository, source_commit):
    git = gate.Git(repository)
    commit = git.commit(source_commit)
    _clean(git, commit)
    tree = git.tree(commit)
    root = Path(git.repository)
    total = 0
    gate.require(tree, "empty rehearsal source tree")
    for name, entry in sorted(tree.items()):
        gate.require(entry["type"] == "blob" and entry["mode"] in ("100644", "100755"),
                     "rehearsal requires regular tracked files only")
        path = _path(root, name)
        maximum = min(MAX_BLOB_BYTES, MAX_CHECKOUT_BYTES - total)
        oid, size, mode = _blob(path, git.object_format, maximum)
        same(oid, entry["oid"], "rehearsal raw tracked file differs from Git object")
        if os.name == "posix":
            same(bool(mode & stat.S_IXUSR), entry["mode"] == "100755",
                 "rehearsal tracked executable mode differs")
        total += size
    _clean(git, commit)
    return {
        "source_commit": commit, "source_tree_sha256": gate._tree_digest(tree),
        "object_format": git.object_format, "tracked_file_count": len(tree),
        "tracked_raw_byte_count": total,
    }
