"""Bounded local restricted replay I/O, with exclusive atomic publication.

The operator must use an existing trusted private directory. File
permissions do not implement institution-wide authorization, encryption,
trusted timestamping, or resistance to a hostile directory owner.
Files are never overwritten, and no archive is extracted.
"""
import json
import os
from pathlib import Path
import stat
import tempfile

from . import oversight_audit as audit
from . import oversight_audit_cli as native_io
from . import oversight_replay_package as package


def read(path, max_bytes=package.MAX_PACKAGE_BYTES):
    """Read an exact JSON value; reject duplicate keys and special files."""
    path = Path(path)
    audit._require(not path.is_symlink(), "replay input symlink rejected")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        audit._require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
                       0 < info.st_size <= max_bytes, "invalid restricted replay file")
        if os.name == "posix":
            audit._require(info.st_uid == os.getuid() and not info.st_mode & 0o077,
                           "restricted replay input must be owner-only")
        data = stream.read(max_bytes + 1)
    audit._require(len(data) <= max_bytes, "restricted replay input exceeds limit")
    return json.loads(data.decode("utf-8"), object_pairs_hook=native_io._unique,
                      parse_constant=native_io._constant)


def write(path, value):
    """Write complete canonical JSON privately and publish without overwrite.

    A temporary file in the same directory is flushed and fsynced before
    an exclusive hardlink publishes it at the destination. If the file
    system cannot support this operation, fail instead of using a
    potentially destructive fallback. A crash may leave an unpublished
    temporary file, or a published complete file whose receipt was not
    printed; independently verify the expected digest before adoption.
    Directory fsync is attempted on POSIX; an error is propagated after
    publication, and must be reconciled by the custodian.
    """
    p = Path(path)
    parent = p.parent
    audit._require(parent.is_dir() and not parent.is_symlink(),
                   "replay output requires existing trusted directory")
    if os.name == "posix":
        info = parent.stat()
        audit._require(info.st_uid == os.getuid() and not info.st_mode & 0o077,
                       "replay output directory must be owner-only")
    data = audit._canonical(value) + b"\n"
    audit._require(len(data) <= package.MAX_PACKAGE_BYTES, "replay output exceeds limit")
    fd, tmp_name = tempfile.mkstemp(prefix=".replay-unpublished-", dir=parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        # os.link is atomic and refuses an existing destination, including
        # symlinks. No caller-supplied file may be replaced.
        os.link(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)
    if os.name == "posix":
        dfd = os.open(parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
