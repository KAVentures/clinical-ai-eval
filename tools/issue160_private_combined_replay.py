"""Portable private input custody for the canonical combined candidate assessor.

This is transport and exact replay, not an alternative assurance engine.
A package commits the independently declared input bytes. Replaying a
package uses the existing native combined source and CI verifier on a
trusted local Git repository. The package does not establish authorship,
provider authenticity, clinical validity or authority to merge.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import sys
import zipfile

from . import issue160_ci_evidence as ci
from . import issue160_citation_ci_evidence as citation
from . import issue160_ci_provider_export as exporter
from . import issue160_release_evidence as release
from . import issue160_combined_candidate_evidence as combined
from . import issue160_integration_gate as gate
from . import issue160_payload_receipts as payload

MANIFEST = "issue160-private-combined-replay-inputs/1"
REPORT = "issue160-private-combined-replay-observation/1"
JSON_NAMES = (
    "checklist.json", "mapping.json", "spec.json", "roster.json",
    "extension.json", "ci-plan.json", "combined-plan.json",
    "run.json", "jobs.json", "artifacts.json",
)
OPTIONAL_REPORT = "combined-observation.json"
CI_EXPORT_NAMES = ("ci-export-input.json", "ci-export-observation.json")
OPTIONAL_JSON = (OPTIONAL_REPORT, *CI_EXPORT_NAMES)
CI_EXPORT_PINS = ("ci_export_input_sha256", "ci_export_observation_sha256")
ARCHIVES = {
    "original.zip": ci.MAX_ARCHIVE,
    "citation.zip": citation.MAX_ARCHIVE,
    "payload.zip": payload.MAX_ARCHIVE,
}
PIN_FIELDS = (
    "checklist_sha256", "mapping_sha256", "capability_spec_sha256",
    "dependency_roster_sha256", "extension_sha256", "citation_ci_plan_sha256",
    "combined_plan_sha256",
)
INPUT_PINS = dict(zip(JSON_NAMES[:7], PIN_FIELDS))
MANIFEST_NAME = "manifest.json"
MAX_JSON = gate.MAX_DOC_BYTES
MAX_AGGREGATE = 384 * 1024 * 1024
MAX_MANIFEST = 64 * 1024
MAX_PACKAGE = MAX_AGGREGATE + 4 * 1024 * 1024
FLAGS = tuple(sorted(set(combined.FLAGS) | {
    "package_author_identity_established",
    "provider_metadata_authenticated",
    "private_package_safe_to_disclose",
    "installed_runtime_independently_replayed",
    "clinical_evidence_independently_validated",
    "requirements_closed",
}))
LIMITATIONS = (
    "The independently retained manifest pin commits exact input bytes, not their authorship or truth.",
    "The package is private and is not encrypted by this tool.",
    "Local Git objects and native validation code must be obtained and trusted separately.",
    "Native combined source and CI evidence is replayed; original runner execution and installed runtime are not independently reproduced.",
    "Optional two-pass CI export provenance is separately replayed and must exactly match all normalized native inputs.",
    "No clinical qualification, external governance approval, merge or deployment authority is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _limit(name):
    if name == MANIFEST_NAME:
        return MAX_MANIFEST
    if name in JSON_NAMES or name in OPTIONAL_JSON:
        return MAX_JSON
    gate.require(name in ARCHIVES, "unsupported private replay member")
    return ARCHIVES[name]


def _names(names):
    allowed = set(JSON_NAMES) | set(OPTIONAL_JSON) | set(ARCHIVES)
    gate.require(isinstance(names, (list, tuple, set)) and len(names) == len(set(names)),
                 "duplicate replay members")
    gate.require(set(JSON_NAMES) <= set(names) <= allowed, "incorrect replay input roster")
    gate.require(not set(CI_EXPORT_NAMES) & set(names) or set(CI_EXPORT_NAMES) <= set(names),
                 "CI export provenance must be supplied as an exact pair")
    return sorted(names)


def _json(raw):
    gate.require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_JSON,
                 "bounded replay JSON required")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=gate._unique,
                          parse_constant=gate._constant)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise gate.GateError("invalid private replay JSON") from exc


def _pins(value, has_report, has_ci_export):
    expected = (*PIN_FIELDS, "combined_observation_sha256", *CI_EXPORT_PINS)
    gate.fields(value, expected)
    for name in PIN_FIELDS:
        gate._digest(value[name])
    if has_report:
        gate._digest(value["combined_observation_sha256"])
    else:
        gate.require(value["combined_observation_sha256"] is None,
                     "unexpected combined observation pin without retained report")
    for name in CI_EXPORT_PINS:
        if has_ci_export:
            gate._digest(value[name])
        else:
            gate.require(value[name] is None, "unexpected CI export pin without provenance pair")
    return dict(value)


def _file_identity(info):
    """Observed filesystem identity, excluding access time changed by reads."""
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _read_regular(path, maximum):
    """Read bounded ordinary bytes from an observed stable directory entry.

    Compare the path before open, the opened descriptor before and after the
    read, and the path at completion. Refuse observed replacements, metadata
    changes and special files. This is not an atomic filesystem snapshot.
    Exact independent digest verification remains necessary.
    """
    path = Path(path)
    try:
        initial = path.lstat()
        gate.require(stat.S_ISREG(initial.st_mode),
                     "regular private replay file required")
        gate.require(type(maximum) is int and 0 < initial.st_size <= maximum,
                     "private replay member size or type refused")
        expected = _file_identity(initial)
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) |
                     getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
        try:
            handle = os.fdopen(fd, "rb")
        except BaseException:
            os.close(fd)
            raise
        with handle:
            gate.require(_file_identity(os.fstat(handle.fileno())) == expected,
                         "private replay member changed during open")
            # The observed size is already within the caller's budget. Read
            # only that size plus a growth sentinel, not the entire budget.
            raw = handle.read(initial.st_size + 1)
            gate.require(len(raw) == initial.st_size and len(raw) <= maximum and
                         _file_identity(os.fstat(handle.fileno())) == expected and
                         _file_identity(path.lstat()) == expected,
                         "private replay member changed or exceeds limit")
        return raw
    except OSError as exc:
        raise gate.GateError("private replay member unavailable") from exc


def _capture_directory(root, names=None, *, label, regular=True, maximum_members=None):
    """Observe bounded directory and member identities without following symlinks.

    With declared names, the exact roster is required. Discovery mode requires
    an explicit finite limit and leaves schema-specific name validation to the
    caller. The observation is not an atomic filesystem snapshot.
    """
    if names is not None:
        expected = set(names)
        gate.require(len(expected) == len(names), "duplicate declared " + label + " member")
        limit = len(expected)
    else:
        expected = None
        gate.require(type(maximum_members) is int and maximum_members > 0,
                     "bounded " + label + " directory roster required")
        limit = maximum_members
    root = Path(root)
    try:
        initial = root.lstat()
        gate.require(stat.S_ISDIR(initial.st_mode),
                     "private " + label + " directory required")
        found = {}
        members = []
        # Path.iterdir() may materialize the full listing on supported
        # Python versions. A streaming scan enforces the limit while walking.
        with os.scandir(root) as entries:
            for item in entries:
                name = item.name
                gate.require(len(found) < limit and name not in found
                             and (expected is None or name in expected),
                             "unexpected " + label + " member")
                entry = root / name
                info = entry.lstat()
                gate.require(stat.S_ISREG(info.st_mode) or
                             (not regular and stat.S_ISDIR(info.st_mode)),
                             "unexpected " + label + " member type")
                found[name] = entry
                members.append((name, _file_identity(info)))
        gate.require(expected is None or set(found) == expected,
                     label + " directory incomplete")
        root_identity = _file_identity(initial)
        gate.require(_file_identity(root.lstat()) == root_identity,
                     label + " directory changed during enumeration")
        return found, (root_identity, tuple(sorted(members)))
    except OSError as exc:
        raise gate.GateError(label + " directory unavailable during enumeration") from exc


def _confirm_directory(root, names, expected, *, label, regular=True):
    """Compare another exact bounded roster before returning evidence."""
    _, observed = _capture_directory(root, names, label=label, regular=regular)
    gate.require(observed == expected, label + " directory changed during read")


def _read_directory(directory, *, from_ci_export=False):
    root = Path(directory)
    entries, before = _capture_directory(
        root, label="replay", maximum_members=len(JSON_NAMES) + len(ARCHIVES) + len(OPTIONAL_JSON))
    for name in entries:
        _limit(name)
        gate.require(name != MANIFEST_NAME, "unexpected private replay input")
    if from_ci_export:
        generated = {"run.json", "jobs.json", "artifacts.json"}
        gate.require(not generated & set(entries) and set(CI_EXPORT_NAMES) <= set(entries),
                     "CI export assembly requires provenance and forbids preexisting generated inputs")
        _names([*entries, *generated])
        names = sorted(entries)
    else:
        names = _names(list(entries))
    result, total = {}, 0
    for name in names:
        raw = _read_regular(entries[name], min(_limit(name), MAX_AGGREGATE - total))
        total += len(raw)
        gate.require(total <= MAX_AGGREGATE, "private replay input budget exceeded")
        result[name] = raw
    _confirm_directory(root, names, before, label="replay")
    return result


def _decode(members, pins):
    """Validate all logical commitments using the canonical existing plans.

    The byte commitments in the outer manifest are distinct from each
    semantic pin: exact JSON formatting may differ without changing a
    canonical native document digest. Both remain independently bound.
    """
    names = _names(list(members))
    pins = _pins(pins, OPTIONAL_REPORT in members, CI_EXPORT_NAMES[0] in members)
    docs = {}
    total = 0
    for name in names:
        raw = members[name]
        gate.require(isinstance(raw, bytes) and 0 < len(raw) <= _limit(name),
                     "private replay member length differs")
        total += len(raw)
        gate.require(total <= MAX_AGGREGATE, "private replay aggregate budget exceeded")
        if name not in ARCHIVES:
            docs[name] = _json(raw)
    baseline = (
        docs["checklist.json"], pins["checklist_sha256"],
        docs["mapping.json"], pins["mapping_sha256"],
        docs["spec.json"], pins["capability_spec_sha256"],
    )
    source = (
        docs["roster.json"], pins["dependency_roster_sha256"],
        docs["extension.json"], pins["extension_sha256"],
        docs["ci-plan.json"], pins["citation_ci_plan_sha256"],
    )
    plan = docs["combined-plan.json"]
    pp = pins["combined_plan_sha256"]
    scope = combined.check_plan(plan, pp, *source, *baseline)
    identity = scope["identity"]
    ci._check_run(docs["run.json"], identity, docs["ci-plan.json"]["ci_plan"]["workflow_id"])
    ci._jobs(docs["jobs.json"], identity)
    # Validate that the provider artifact roster is structurally complete.
    # Exact artifact identity and archive contents are replayed by assess.
    ci._records(docs["artifacts.json"], "artifacts")
    # A supplied archive is checked against the native attempt's exact
    # expected artifact metadata before packaging; absent archives remain
    # legitimate incomplete observations.
    getters = (ci._artifact, citation._artifact, release.artifact_metadata)
    for name, getter in zip(ARCHIVES, getters):
        if name in members:
            linked = getter(docs["artifacts.json"], identity)
            gate.require(linked is not None, "archive lacks matching provider metadata")
            same(_sha(members[name]), linked["archive_sha256"], "archive differs from provider digest")
    if CI_EXPORT_NAMES[0] in docs:
        exported = exporter.verify(
            docs[CI_EXPORT_NAMES[1]], pins[CI_EXPORT_PINS[1]], docs["ci-plan.json"],
            pins["citation_ci_plan_sha256"], docs[CI_EXPORT_NAMES[0]], pins[CI_EXPORT_PINS[0]],
        )
        projected = exported["payload"]["normalized_native_inputs"]
        gate.require(projected is not None, "CI export provenance has no consistent native inputs")
        for key in ("run", "jobs", "artifacts"):
            same(projected[key], docs[key + ".json"], "native input differs from replayed CI export")
    prior = None
    if OPTIONAL_REPORT in docs:
        prior = docs[OPTIONAL_REPORT]
        observed = gate.open_envelope(prior, combined.REPORT, pins["combined_observation_sha256"])
        same(observed["plan_sha256"], pp, "retained combined observation plan differs")
        same(observed["identity"], identity, "retained combined observation identity differs")
        gate.require(all(observed[key] is False for key in combined.FLAGS),
                     "retained observation claims unestablished authority")
    arguments = (
        *source, baseline, docs["run.json"], docs["jobs.json"], docs["artifacts.json"],
        members.get("original.zip"), members.get("citation.zip"), members.get("payload.zip"),
    )
    return identity, plan, pp, prior, pins["combined_observation_sha256"], arguments


def _manifest(members, pins):
    identity, _, _, _, _, _ = _decode(members, pins)
    return gate.seal(MANIFEST, {
        "identity": identity,
        "semantic_pins": pins,
        "members": [{"name": name, "size_bytes": len(members[name]),
                     "sha256": _sha(members[name])} for name in sorted(members)],
        "private_custody_required": True,
        "encrypted_by_tool": False,
    })


def _manifest_rows(manifest, pin):
    p = gate.open_envelope(manifest, MANIFEST, pin)
    gate.fields(p, ("identity", "semantic_pins", "members", "private_custody_required", "encrypted_by_tool"))
    ci._identity_fields(p["identity"])
    gate.require(p["private_custody_required"] is True and p["encrypted_by_tool"] is False,
                 "incorrect private package custody flags")
    rows = p["members"]
    gate.require(isinstance(rows, list) and len(rows) <= len(JSON_NAMES) + len(ARCHIVES) + len(OPTIONAL_JSON),
                 "bounded replay member manifest required")
    index = {}
    total = 0
    for row in rows:
        gate.fields(row, ("name", "size_bytes", "sha256"))
        name = row["name"]
        gate.require(isinstance(name, str) and name not in index and name != MANIFEST_NAME,
                     "duplicate or reserved manifest member")
        size = row["size_bytes"]
        gate.require(type(size) is int and 0 < size <= _limit(name), "invalid replay member size")
        gate._digest(row["sha256"])
        total += size
        gate.require(total <= MAX_AGGREGATE, "private replay aggregate budget exceeded")
        index[name] = row
    same(list(index), _names(list(index)), "noncanonical manifest member order")
    _pins(p["semantic_pins"], OPTIONAL_REPORT in index, CI_EXPORT_NAMES[0] in index)
    return p, index


def _zip_member(name, raw):
    entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    entry.create_system = 3
    entry.external_attr = (stat.S_IFREG | 0o600) << 16
    entry.compress_type = zipfile.ZIP_STORED
    return entry, raw


def build(members, pins, *, authorized=False):
    """Build deterministic private ZIP bytes; never write into the repository."""
    gate.require(authorized is True, "explicit private package authorization required")
    manifest = _manifest(members, pins)
    raw_manifest = gate.canonical(manifest) + b"\n"
    gate.require(len(raw_manifest) <= MAX_MANIFEST, "private replay manifest exceeds limit")
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", allowZip64=False) as archive:
        for name, raw in [(MANIFEST_NAME, raw_manifest), *sorted(members.items())]:
            entry, data = _zip_member(name, raw)
            archive.writestr(entry, data)
    data = stream.getvalue()
    gate.require(len(data) <= MAX_PACKAGE, "private replay package exceeds limit")
    return manifest, data


def build_from_ci_export(members, pins, *, authorized=False):
    """Derive exact native inputs from a replayed two-pass CI export receipt.

    The caller must supply a source/plan directory and both independently
    pinned CI provenance documents. Never overwrite pre-existing run, job
    or artifact inputs, because that would silently alter a retained package.
    A retained combined report, if included, must later reproduce using
    these exact derived documents.
    """
    gate.require(authorized is True, "explicit private package authorization required")
    generated = ("run.json", "jobs.json", "artifacts.json")
    gate.require(not set(generated) & set(members) and set(CI_EXPORT_NAMES) <= set(members),
                 "CI export assembly requires provenance and forbids preexisting generated inputs")
    _names([*members, *generated])
    pins = _pins(pins, OPTIONAL_REPORT in members, True)
    # Enforce input budgets before decoding any provenance documents.
    total = 0
    for name, raw in members.items():
        gate.require(isinstance(raw, bytes) and 0 < len(raw) <= _limit(name),
                     "private replay member length differs")
        total += len(raw)
        gate.require(total <= MAX_AGGREGATE, "private replay aggregate budget exceeded")
    plan = _json(members["ci-plan.json"])
    raw_export = _json(members[CI_EXPORT_NAMES[0]])
    observed = _json(members[CI_EXPORT_NAMES[1]])
    result = exporter.verify(observed, pins[CI_EXPORT_PINS[1]], plan,
                             pins["citation_ci_plan_sha256"], raw_export, pins[CI_EXPORT_PINS[0]])
    projection = result["payload"]["normalized_native_inputs"]
    gate.require(projection is not None, "CI export provenance has no consistent native inputs")
    enriched = dict(members)
    for name in generated:
        enriched[name] = gate.canonical(projection[name[:-5]]) + b"\n"
    return build(enriched, pins, authorized=True)


def _member_info(entry):
    name = entry.filename
    gate.require(entry.orig_filename == name and not entry.is_dir() and
                 entry.compress_type == zipfile.ZIP_STORED and not entry.flag_bits & 1 and
                 stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG),
                 "unsupported private replay archive member")
    gate.require(name == MANIFEST_NAME or name in JSON_NAMES or name in OPTIONAL_JSON or name in ARCHIVES,
                 "unexpected private replay archive member")
    gate.require(0 < entry.file_size <= _limit(name) and entry.compress_size == entry.file_size,
                 "invalid private replay archive member size")
    return name


def _read_entry(archive, entry, maximum):
    with archive.open(entry) as handle:
        raw = handle.read(maximum + 1)
    gate.require(len(raw) == entry.file_size and len(raw) <= maximum,
                 "private replay archive member length differs")
    return raw


def open_package(raw, manifest_pin, *, authorized=False):
    """Verify exact pins without extracting any path or executing archive content."""
    gate.require(authorized is True, "explicit private package authorization required")
    gate._digest(manifest_pin)
    gate.require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_PACKAGE,
                 "bounded private replay package required")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            gate.require(len(entries) <= len(JSON_NAMES) + len(ARCHIVES) + len(OPTIONAL_JSON) + 1,
                         "too many private replay archive members")
            index = {}
            total = 0
            for entry in entries:
                name = _member_info(entry)
                gate.require(name not in index, "duplicate private replay archive member")
                index[name] = entry
                total += entry.file_size
                gate.require(total <= MAX_AGGREGATE + MAX_MANIFEST, "private replay archive budget exceeded")
            gate.require(MANIFEST_NAME in index, "private replay manifest missing")
            manifest = _json(_read_entry(archive, index.pop(MANIFEST_NAME), MAX_MANIFEST))
            p, declared = _manifest_rows(manifest, manifest_pin)
            same(sorted(index), sorted(declared), "archive member roster differs from manifest")
            members = {}
            for name in sorted(index):
                row = declared[name]
                same(index[name].file_size, row["size_bytes"], "archive member size differs from manifest")
                data = _read_entry(archive, index[name], row["size_bytes"])
                same(_sha(data), row["sha256"], "archive member digest differs from manifest")
                members[name] = data
    except (OSError, ValueError, RuntimeError, EOFError, UnicodeError, RecursionError, zipfile.BadZipFile) as exc:
        raise gate.GateError("invalid private replay package") from exc
    same(_manifest(members, p["semantic_pins"]), manifest, "private replay manifest does not reproduce")
    return manifest, members


def replay(repository, raw, manifest_pin, *, authorized=False, expected_package_sha256=None):
    """Run native combined assess or exact native verify on the package's inputs."""
    gate.require(authorized is True, "explicit private package authorization required")
    if expected_package_sha256 is not None:
        same(_sha(raw), gate._digest(expected_package_sha256), "private package byte digest differs")
    manifest, members = open_package(raw, manifest_pin, authorized=True)
    identity, plan, plan_pin, prior, prior_pin, args = _decode(
        members, manifest["payload"]["semantic_pins"])
    if prior is None:
        observed = combined.assess(repository, plan, plan_pin, *args)
    else:
        observed = combined.verify(prior, prior_pin, repository, plan, plan_pin, *args)
    p = gate.open_envelope(observed, combined.REPORT, observed["sha256"])
    same(p["identity"], identity, "native replay identity differs")
    same(p["plan_sha256"], plan_pin, "native replay plan differs")
    gate.require(all(p[key] is False for key in combined.FLAGS),
                 "native replay claims unestablished authority")
    result = gate.seal(REPORT, {
        "manifest_sha256": manifest_pin,
        "package_sha256": _sha(raw),
        "identity": identity,
        "combined_plan_sha256": plan_pin,
        "previous_combined_observation_sha256": prior_pin,
        "native_combined_observation_sha256": observed["sha256"],
        "native_combined_observation": observed,
        "native_assessment_recomputed": True,
        "retained_observation_reproduced": prior is not None,
        "member_count": len(members),
        "ci_export_provenance_replayed": CI_EXPORT_NAMES[0] in members,
        "ci_export_observation_sha256": manifest["payload"]["semantic_pins"][CI_EXPORT_PINS[1]],
        "supplied_archives": [name for name in ARCHIVES if name in members],
        "reported_observation_complete": p["declared_source_and_ci_observations_complete"],
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "replay report exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False, expected_package_sha256=None):
    gate.require(authorized is True, "explicit private package authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = replay(*inputs, authorized=True, expected_package_sha256=expected_package_sha256)
    same(result, report, "private combined replay report does not reproduce")
    return result


def _target(value, *roots):
    target = Path(value)
    gate.require(not target.exists() and not target.is_symlink() and target.parent.is_dir(),
                 "new private output file required")
    resolved = target.resolve()
    for root in roots:
        base = Path(root).resolve(strict=True)
        gate.require(resolved != base and base not in resolved.parents,
                     "private output must be outside reviewed input roots")
    return target


def _write_private(path, raw):
    """Write exclusive private bytes using the gate's publish-by-hardlink pattern."""
    import tempfile
    path = Path(path).absolute()
    fd, temporary = tempfile.mkstemp(prefix=".issue160-private-replay-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temporary, path)
    finally:
        os.unlink(temporary)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("build", "build-from-ci-export"):
        create = sub.add_parser(action)
        for key in ("directory", "semantic-pins", "output"):
            create.add_argument("--" + key, required=True)
    for action in ("replay", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "package", "manifest-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--package-sha256")
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    for command in sub.choices.values():
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        if a.action in ("build", "build-from-ci-export"):
            target = _target(a.output, a.directory)
            derived = a.action == "build-from-ci-export"
            maker = build_from_ci_export if derived else build
            manifest, raw = maker(_read_directory(a.directory, from_ci_export=derived),
                                  gate.read_json(a.semantic_pins), authorized=a.confirm_private_custody)
            _write_private(target, raw)
            print(manifest["sha256"])
            print(_sha(raw))
            return 0
        target = _target(a.output, a.repository)
        raw = _read_regular(a.package, MAX_PACKAGE)
        args = (a.repository, raw, a.manifest_sha256)
        options = {"authorized": a.confirm_private_custody,
                   "expected_package_sha256": a.package_sha256}
        result = (replay(*args, **options) if a.action == "replay" else
                  verify(gate.read_json(a.report), a.report_sha256, *args, **options))
        gate.write_json(target, result)
        print(result["sha256"])
        return 0 if result["payload"]["reported_observation_complete"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private combined replay unavailable; no release conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
