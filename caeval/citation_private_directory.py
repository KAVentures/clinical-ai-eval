"""Descriptor-bound private directory reading for retained research artifacts.

On platforms with directory-relative open/stat and no-follow support, keep
one directory descriptor for the whole roster read. This prevents a path
replacement from redirecting later reads into a different directory.
This is not a sandbox against privileged administrators, nor a guarantee
against concurrent writers that can restore metadata or control storage.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import stat

from . import citation_applicability as qual
from . import citation_applicability_cli as io


def supported():
    return (os.name == "posix" and hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY")
            and os.open in os.supports_dir_fd and os.stat in os.supports_dir_fd
            and os.stat in os.supports_follow_symlinks and os.listdir in os.supports_fd)


def _identity(info):
    return info.st_dev, info.st_ino


def _stamp(info):
    return (*_identity(info), info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns,
            info.st_nlink)


def _directory(info):
    qual.require(stat.S_ISDIR(info.st_mode), "existing private input directory required")
    if os.name == "posix":
        qual.require(not (info.st_mode & 0o077), "input directory must be private")


def _regular(info):
    qual.require(stat.S_ISREG(info.st_mode), "nonregular study input refused")
    if os.name == "posix":
        qual.require(not (info.st_mode & 0o077), "study input file must be private")
        # A hard link can expose a supposedly private file through another
        # directory. Refuse rather than infer the other path's permissions.
        qual.require(info.st_nlink == 1, "multiply linked study input refused")
    qual.require(0 <= info.st_size <= qual.MAX_JSON, "study input file exceeds limit")


def _names(roles):
    qual.require(isinstance(roles, (tuple, list, set, frozenset)), "invalid input role roster")
    names = {}
    for role in roles:
        qual.token(role)
        qual.require("/" not in role and "\\" not in role and role not in (".", ".."),
                     "invalid input role name")
        qual.require(role not in names, "duplicate input role")
        names[role] = role + ".json"
    return names


def _check_roster(actual, names):
    expected = set(names.values())
    actual = set(actual)
    qual.require(actual <= expected, "unexpected study input file")
    qual.require(actual == expected, "study input directory roster incomplete")


def _budget(records, limit):
    total = 0
    for info in records.values():
        _regular(info)
        total += info.st_size
        qual.require(total <= limit, "aggregate study input file budget exceeded")
    return total


def _decode(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=io._unique,
                          parse_constant=io._constant)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise qual.QualificationError("invalid bounded JSON file") from exc


@contextmanager
def _open_directory(path):
    before = path.lstat()
    _directory(before)
    fd = os.open(str(path), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        actual = os.fstat(fd)
        _directory(actual)
        qual.require(_identity(before) == _identity(actual), "study input directory changed while opening")
        yield fd, actual
    finally:
        os.close(fd)


def _stat(fd, name):
    return os.stat(name, dir_fd=fd, follow_symlinks=False)


def _read_at(fd, name, expected):
    flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
    file_fd = os.open(name, flags, dir_fd=fd)
    try:
        before = os.fstat(file_fd)
        _regular(before)
        qual.require(_stamp(before) == _stamp(expected), "study input file changed while opening")
        # Bound actual bytes, even if an input grows after its initial stat.
        chunks = []
        left = before.st_size + 1
        while left:
            chunk = os.read(file_fd, min(left, 65536))
            if not chunk:
                break
            chunks.append(chunk)
            left -= len(chunk)
        raw = b"".join(chunks)
        after = os.fstat(file_fd)
        qual.require(len(raw) == before.st_size and _stamp(after) == _stamp(before),
                     "study input file changed while loading")
        return _decode(raw)
    finally:
        os.close(file_fd)


def _read_members(path, fd, initial, names, limit, prior=None, *, order=None, validate=None):
    _check_roster(os.listdir(fd), names)
    records = {role: _stat(fd, name) for role, name in sorted(names.items())}
    _budget(records, limit)
    values = {}
    if prior is not None:
        role, value, expected = prior
        qual.require(_stamp(records[role]) == _stamp(expected),
                     "study input index changed while loading")
        values[role] = value
    for role in (records if order is None else order):
        if role not in values:
            values[role] = _read_at(fd, names[role], records[role])
        if validate is not None:
            validate(role, values[role])
    # Recheck every member, not only the most recently read member.
    _check_roster(os.listdir(fd), names)
    for role, expected in records.items():
        qual.require(_stamp(_stat(fd, names[role])) == _stamp(expected),
                     "study input file changed while loading")
    actual = os.fstat(fd)
    _directory(actual)
    qual.require(_stamp(actual) == _stamp(initial), "study input directory changed while loading")
    visible = path.lstat()
    _directory(visible)
    qual.require(_stamp(visible) == _stamp(actual), "study input directory changed while loading")
    return values


def _read_descriptor(path, names, limit, *, order=None, validate=None):
    with _open_directory(path) as (fd, initial):
        return _read_members(path, fd, initial, names, limit, order=order, validate=validate)


def _indexed_plan(index, roles_for_index, order_for_index):
    """Select a complete fixed roster and optional application read order."""
    names = _names((*roles_for_index(index), "index"))
    if order_for_index is None:
        return names, None
    order = order_for_index(index)
    expected = set(names) - {"index"}
    qual.require(isinstance(order, (tuple, list)) and len(order) == len(expected)
                 and all(isinstance(role, str) for role in order)
                 and set(order) == expected, "invalid indexed member read order")
    return names, ("index", *order)


def read_indexed_directory(path, roles_for_index, limit, *, order_for_index=None, validate_member=None):
    """Authenticate an index before opening other files, on the same descriptor.

    The roster and order callbacks are application-defined allowlists.
    The index is decoded once; its identity is checked again after
    reading the entire roster. An optional validator receives the
    authenticated index and each decoded member, never a path. A
    failed validator aborts further content reads. All file metadata
    and raw-byte budgets are still checked before any member read.
    The portable path fallback cannot provide descriptor race protection.
    """
    qual.require(type(limit) is int and limit >= 0, "invalid aggregate input budget")
    qual.require(callable(roles_for_index), "invalid index roster callback")
    qual.require(order_for_index is None or callable(order_for_index), "invalid index order callback")
    qual.require(validate_member is None or callable(validate_member), "invalid index member validator")

    def validator(index):
        if validate_member is None:
            return None

        def check(role, value):
            if role != "index":
                validate_member(index, role, value)
        return check

    root = Path(path)
    if supported():
        with _open_directory(root) as (fd, initial):
            expected = _stat(fd, "index.json")
            _budget({"index": expected}, limit)
            index = _read_at(fd, "index.json", expected)
            names, order = _indexed_plan(index, roles_for_index, order_for_index)
            return _read_members(root, fd, initial, names, limit, ("index", index, expected),
                                 order=order, validate=validator(index))
    initial = root.lstat()
    _directory(initial)
    marker = root / "index.json"
    before = marker.lstat()
    _budget({"index": before}, limit)
    index = io.read(marker)
    names, order = _indexed_plan(index, roles_for_index, order_for_index)
    qual.require(_stamp(root.lstat()) == _stamp(initial) and
                 _stamp(marker.lstat()) == _stamp(before), "study input index changed while loading")
    return _read_path(root, names, limit, order=order, validate=validator(index),
                      prior=("index", index, before), initial=initial)


def _read_path(path, names, limit, *, order=None, validate=None, prior=None, initial=None):
    # Portable fallback retains path-based checks. It is intentionally
    # not described as having the descriptor-bound race protection.
    actual = path.lstat()
    _directory(actual)
    if initial is None:
        initial = actual
    else:
        qual.require(_stamp(initial) == _stamp(actual), "study input directory changed while loading")
    _check_roster(os.listdir(path), names)
    records = {role: (path / name).lstat() for role, name in sorted(names.items())}
    _budget(records, limit)
    values = {}
    if prior is not None:
        role, value, expected = prior
        qual.require(_stamp(records[role]) == _stamp(expected),
                     "study input index changed while loading")
        values[role] = value
    for role in (records if order is None else order):
        expected = records[role]
        file = path / names[role]
        qual.require(_stamp(file.lstat()) == _stamp(expected), "study input file changed while opening")
        if role not in values:
            values[role] = io.read(file)
        if validate is not None:
            validate(role, values[role])
    _check_roster(os.listdir(path), names)
    for role, expected in records.items():
        qual.require(_stamp((path / names[role]).lstat()) == _stamp(expected),
                     "study input file changed while loading")
    actual = path.lstat()
    _directory(actual)
    qual.require(_stamp(initial) == _stamp(actual), "study input directory changed while loading")
    return values


def read_directory(path, roles, limit, *, order=None, validate=None):
    """Read an exact private roster with bounded bytes and stable identities.

    Optional order and validation are supplied by the calling application,
    never derived as filenames from file content. Every member is statted
    and the aggregate raw-byte budget checked before any member is parsed.
    An application validator can reject a member immediately after decoding,
    before later members are opened. Final identity and roster checks still
    apply to a successful read; this is not a trusted verification cache.
    """
    names = _names(roles)
    qual.require(type(limit) is int and limit >= 0, "invalid aggregate input budget")
    if order is not None:
        qual.require(isinstance(order, (list, tuple)) and len(order) == len(names)
                     and all(isinstance(role, str) for role in order)
                     and set(order) == set(names), "invalid private input read order")
        order = tuple(order)
    qual.require(validate is None or callable(validate), "invalid private input validator")
    root = Path(path)
    if supported():
        return _read_descriptor(root, names, limit, order=order, validate=validate)
    return _read_path(root, names, limit, order=order, validate=validate)


def publication_supported():
    return (supported() and os.mkdir in os.supports_dir_fd and os.unlink in os.supports_dir_fd)


def _write_at(fd, name, raw):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    member = os.open(name, flags, 0o600, dir_fd=fd)
    info = None
    try:
        # umask can remove access but cannot add it. Check the actual
        # descriptor before exposing any bytes.
        info = os.fstat(member)
        _regular(info)
        view = memoryview(raw)
        while view:
            count = os.write(member, view)
            qual.require(0 < count <= len(view), "short study output write")
            view = view[count:]
        os.fsync(member)
        after = os.fstat(member)
        _regular(after)
        qual.require(_identity(after) == _identity(info) and after.st_size == len(raw),
                     "study output changed while writing")
        return after
    except BaseException:
        # A failed write must not leave our partially written marker (or
        # member) visible. Never unlink a substituted directory entry.
        if info is not None:
            try:
                if _identity(_stat(fd, name)) == _identity(info):
                    os.unlink(name, dir_fd=fd)
            except OSError:
                pass
        raise
    finally:
        os.close(member)


def _check_destination(parent, parent_fd, child, child_fd, members):
    parent_info = os.fstat(parent_fd)
    _directory(parent_info)
    visible = parent.lstat()
    _directory(visible)
    qual.require(_identity(parent_info) == _identity(visible),
                 "study output parent changed while publishing")
    actual = os.fstat(child_fd)
    _directory(actual)
    current = _stat(parent_fd, child)
    qual.require(_identity(actual) == _identity(current),
                 "study output directory changed while publishing")
    qual.require(set(os.listdir(child_fd)) == set(members), "study output file roster changed")
    for name, info in members.items():
        qual.require(_stamp(_stat(child_fd, name)) == _stamp(info),
                     "study output file changed while publishing")


def _publish_descriptor(root, raws):
    with _open_directory(root.parent) as (parent_fd, _):
        os.mkdir(root.name, 0o700, dir_fd=parent_fd)
        fd = os.open(root.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
        try:
            _directory(os.fstat(fd))
            members = {}
            for name in sorted(raws):
                if name != "index.json":
                    members[name] = _write_at(fd, name, raws[name])
            _check_destination(root.parent, parent_fd, root.name, fd, members)
            # The completion marker must be last, after all other members
            # have been written and checked. Never replace existing output.
            marker = None
            try:
                marker = _write_at(fd, "index.json", raws["index.json"])
                members["index.json"] = marker
                _check_destination(root.parent, parent_fd, root.name, fd, members)
                os.fsync(fd)
                os.fsync(parent_fd)
                _check_destination(root.parent, parent_fd, root.name, fd, members)
            except BaseException:
                # Remove only the marker whose identity we actually wrote.
                # If creation itself failed, leave the directory quarantined;
                # a partial or malformed marker will fail pinned inspection.
                if marker is not None:
                    try:
                        if _identity(_stat(fd, "index.json")) == _identity(marker):
                            os.unlink("index.json", dir_fd=fd)
                    except OSError:
                        pass
                raise
        finally:
            os.close(fd)


def publish_indexed_directory(path, files, index, limit):
    """Exclusive private publication of fixed-role artifacts, index last.

    The platform fallback keeps the existing private path-based publication
    semantics. Neither path claims a transaction across files or complete
    crash durability on every filesystem.
    """
    qual.require(isinstance(files, dict) and "index" not in files, "invalid publication roles")
    names = _names((*files, "index"))
    qual.require(type(limit) is int and limit >= 0, "invalid aggregate output budget")
    root = Path(path)
    qual.require(root.name not in ("", ".", ".."), "invalid study output directory")
    values = {**files, "index": index}
    total = 0
    raws = {}
    for role, name in names.items():
        raw = qual.canonical(values[role])
        total += len(raw)
        qual.require(total <= limit, "detached directory publication budget exceeded")
        raws[name] = raw
    if publication_supported():
        _publish_descriptor(root, raws)
    else:
        _directory(root.parent.lstat())
        root.mkdir(mode=0o700, exist_ok=False)
        for role in sorted(files):
            io.write(root / names[role], files[role])
        io.write(root / "index.json", index)
    return index


def read_private_file(path):
    """Read one explicitly named metadata artifact in a private parent.

    Unlike a study directory, the parent can contain unrelated files.
    The name is explicitly supplied by the operator, never taken from
    an artifact. Hold the parent descriptor when supported and check
    the target's identity and metadata without opening neighboring files.
    """
    target = Path(path)
    qual.require(target.name not in ("", ".", ".."), "invalid study input filename")
    parent = target.parent
    if supported():
        with _open_directory(parent) as (fd, initial):
            expected = _stat(fd, target.name)
            _regular(expected)
            value = _read_at(fd, target.name, expected)
            qual.require(_stamp(_stat(fd, target.name)) == _stamp(expected),
                         "study input file changed while loading")
            actual = os.fstat(fd)
            visible = parent.lstat()
            _directory(actual)
            _directory(visible)
            qual.require(_identity(actual) == _identity(initial) == _identity(visible),
                         "study input parent changed while loading")
            return value
    initial = parent.lstat()
    _directory(initial)
    expected = target.lstat()
    _regular(expected)
    value = io.read(target)
    actual = parent.lstat()
    _directory(actual)
    qual.require(_identity(initial) == _identity(actual), "study input parent changed while loading")
    qual.require(_stamp(target.lstat()) == _stamp(expected), "study input file changed while loading")
    return value


def _output_target(path):
    target = Path(path)
    qual.require(target.name not in ("", ".", ".."), "invalid study output filename")
    return target


def check_output_available(path):
    """Refuse an occupied or nonprivate destination without creating anything.

    This is only an early rejection check. It does not reserve a name,
    authenticate the operator, or permit a later nonexclusive write.
    Publication must repeat all relevant checks.
    """
    target = _output_target(path)
    parent = target.parent
    if supported():
        with _open_directory(parent) as (fd, initial):
            try:
                _stat(fd, target.name)
            except FileNotFoundError:
                pass
            else:
                raise FileExistsError("study output already exists")
            visible = parent.lstat()
            _directory(visible)
            qual.require(_identity(visible) == _identity(initial),
                         "study output parent changed while checking")
    else:
        initial = parent.lstat()
        _directory(initial)
        try:
            target.lstat()
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError("study output already exists")
        visible = parent.lstat()
        _directory(visible)
        qual.require(_identity(visible) == _identity(initial),
                     "study output parent changed while checking")


def _check_single_destination(parent, parent_fd, name, initial, written):
    actual = os.fstat(parent_fd)
    visible = parent.lstat()
    _directory(actual)
    _directory(visible)
    qual.require(_identity(actual) == _identity(initial) == _identity(visible),
                 "study output parent changed while publishing")
    current = _stat(parent_fd, name)
    _regular(current)
    qual.require(_stamp(current) == _stamp(written),
                 "study output file changed while publishing")


def _unlink_written_at(fd, name, written):
    # The identity check is best effort, not an atomic compare-and-unlink.
    # Do not clean up a different entry supplied by a concurrent writer.
    try:
        if _identity(_stat(fd, name)) == _identity(written):
            os.unlink(name, dir_fd=fd)
    except OSError:
        pass


def _publish_single_descriptor(target, raw):
    with _open_directory(target.parent) as (fd, initial):
        written = None
        try:
            written = _write_at(fd, target.name, raw)
            _check_single_destination(target.parent, fd, target.name, initial, written)
            os.fsync(fd)
            _check_single_destination(target.parent, fd, target.name, initial, written)
        except BaseException:
            if written is not None:
                _unlink_written_at(fd, target.name, written)
            raise


def _check_single_path(target, initial, written):
    visible = target.parent.lstat()
    _directory(visible)
    qual.require(_identity(visible) == _identity(initial), "study output parent changed while publishing")
    current = target.lstat()
    _regular(current)
    qual.require(_stamp(current) == _stamp(written), "study output file changed while publishing")


def _unlink_written_path(target, initial, written):
    # On a path-only platform, do not attempt cleanup through a parent
    # which no longer identifies the directory checked at entry.
    try:
        if (_identity(target.parent.lstat()) == _identity(initial)
                and _identity(target.lstat()) == _identity(written)):
            target.unlink()
    except OSError:
        pass


def _publish_single_path(target, raw):
    """Portable exclusive fallback; does not claim descriptor race protection."""
    initial = target.parent.lstat()
    _directory(initial)
    flags = (os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
             | getattr(os, "O_BINARY", 0))
    fd = os.open(str(target), flags, 0o600)
    written = None
    try:
        written = os.fstat(fd)
        _regular(written)
        _check_single_path(target, initial, written)
        view = memoryview(raw)
        while view:
            count = os.write(fd, view)
            qual.require(0 < count <= len(view), "short study output write")
            view = view[count:]
        os.fsync(fd)
        final = os.fstat(fd)
        _regular(final)
        qual.require(_identity(final) == _identity(written) and final.st_size == len(raw),
                     "study output changed while writing")
        _check_single_path(target, initial, final)
    except BaseException:
        # Windows may not permit removal until the file handle is closed.
        os.close(fd)
        fd = None
        if written is not None:
            _unlink_written_path(target, initial, written)
        raise
    finally:
        if fd is not None:
            os.close(fd)


def write_private_file(path, value):
    """Publish one bounded canonical JSON receipt without replacing another.

    On supported platforms, hold the private parent descriptor across
    creation, write, identity checks and directory fsync. A failed
    publication never reports success. Best-effort cleanup only targets
    the file identity we created, not a substituted name. The portable
    fallback keeps exclusive creation and private path checks, but lacks
    descriptor-relative race protection and directory fsync guarantees.

    Neither path is a secure vault or a transactional filesystem. In
    particular, another local process with the same authority can observe
    a partially written file; it must not treat it as a complete pinned
    receipt. Approved custody and independent pin retention remain needed.
    """
    target = _output_target(path)
    raw = qual.canonical(value)
    if publication_supported():
        _publish_single_descriptor(target, raw)
    else:
        _publish_single_path(target, raw)
