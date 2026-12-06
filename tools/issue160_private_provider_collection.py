"""Collect exact-attempt GitHub evidence into a private, replayable directory.

Explicit operator network authorization is required. Only bounded GET
requests to the fixed repository and pinned CI attempt are constructed.
Original response bytes and permitted digest-matched archives stay in
restricted storage. Offline inspection replays collection and canonical
metadata projections without any network request. Neither operation
authenticates historical evidence, executes tests, or authorizes release.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

from . import issue160_ci_evidence as ci
from . import issue160_ci_provider_export as exporter
from . import issue160_ci_pytest_matrix as tested
from . import issue160_citation_ci_evidence as citation
from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_directory as private
from . import issue160_provider_roster as provider
from . import issue160_release_evidence as release

SCHEMA = "issue160-private-provider-collection/1"
MANIFEST = "collection.json"
MAX_RESPONSE = 16 * 1024 * 1024
MAX_JSON_TOTAL = 96 * 1024 * 1024
MAX_TOTAL = 256 * 1024 * 1024
MAX_REQUESTS = 2 * provider.MAX_PAGES + 4 * exporter.MAX_PAGES + provider.MAX_DETAILS + 32
MAX_MANIFEST = 2 * 1024 * 1024
DEFAULT_TIMEOUT = 60
MAX_TIMEOUT = 300
DERIVED = ("ci-export-input.json", "provider-export.json", "provider-plan.json",
           "provider-observation.json")
FLAGS = (
    "provider_authenticity_independently_established", "provider_listing_atomicity_established",
    "provider_listing_completeness_established", "native_archive_contents_verified",
    "native_combined_observation_replayed", "full_repository_ci_independently_reproduced",
    "historical_ci_transferred", "requirements_closed", "merge_authorized",
    "deployment_authorized", "clinical_qualification_established",
)
LIMITATIONS = (
    "Only the fixed repository, exact pinned run attempt and explicit artifact IDs are requested by GET.",
    "The authenticated local CLI is trusted; request records and response hashes do not independently authenticate the provider.",
    "All raw JSON response bytes are private, including unrelated PR prose and runner metadata.",
    "Two snapshots do not establish atomicity or exhaustive provider scope.",
    "Artifact download requires identical native-compatible metadata in both snapshots and exact byte digest.",
    "Raw ZIP bytes are not extracted or semantically verified here; native acceptance verifiers remain required.",
    "Offline inspection reproduces retained bytes, request ordering and canonical projections, not original network execution.",
    "No review, requirement, merge, deployment, rerun or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _timeout(value):
    gate.require(type(value) is int and 1 <= value <= MAX_TIMEOUT, "bounded request timeout required")
    return value


_ENDPOINT = re.compile(re.escape("repos/" + audit.REPOSITORY) +
                       r"(?:/git/ref/heads/main|/git/commits/[0-9a-f]{40}|/pulls/[1-9][0-9]*|"
                       r"/pulls\?state=open&sort=created&direction=asc&per_page=100&page=[1-9][0-9]*|"
                       r"/actions/runs/[1-9][0-9]*/attempts/[1-9][0-9]*"
                       r"(?:/jobs\?per_page=100&page=[1-9][0-9]*)?|"
                       r"/actions/runs/[1-9][0-9]*/artifacts\?per_page=100&page=[1-9][0-9]*|"
                       r"/actions/artifacts/[1-9][0-9]*/zip)?\Z")


def _allowed_endpoint(endpoint):
    gate.require(isinstance(endpoint, str) and len(endpoint) <= 512 and
                 _ENDPOINT.fullmatch(endpoint) is not None, "unexpected collection endpoint")
    return endpoint


class GhReader:
    """Trusted local gh CLI, no shell, output headers, prompts or credential logging.

    The caller must provision an approved read-only GitHub credential and
    trusted executable. This is not a network sandbox. A temporary file
    limits retained output, with a polling guard and per-request timeout.
    """

    def __init__(self, timeout=DEFAULT_TIMEOUT):
        self.timeout = _timeout(timeout)
        executable = shutil.which("gh")
        gate.require(executable is not None, "trusted authenticated gh executable required")
        self.executable = str(Path(executable).resolve(strict=True))

    def __call__(self, endpoint, maximum):
        _allowed_endpoint(endpoint)
        # No shell interpolation, configuration aliases or user-supplied
        # flags. Do not retain stderr, headers or authentication material.
        env = dict(os.environ)
        for key in ("GH_DEBUG", "DEBUG", "GH_PAGER", "PAGER", "GH_HOST", "GH_REPO", "GH_FORCE_TTY"):
            env.pop(key, None)
        env.update(GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1",
                   GH_NO_EXTENSION_UPDATE_NOTIFIER="1")
        command = [self.executable, "api", "--hostname", "github.com", "--method", "GET",
                   "-H", "Accept: application/vnd.github+json",
                   "-H", "X-GitHub-Api-Version: 2022-11-28", endpoint]
        try:
            with tempfile.TemporaryFile() as output:
                with subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL,
                                      stdout=output, stderr=subprocess.DEVNULL) as process:
                    deadline = time.monotonic() + self.timeout
                    try:
                        while process.poll() is None:
                            gate.require(os.fstat(output.fileno()).st_size <= maximum,
                                         "provider response exceeds byte budget")
                            gate.require(time.monotonic() < deadline, "provider request timed out")
                            time.sleep(0.05)
                        gate.require(process.returncode == 0, "provider GET failed")
                        size = os.fstat(output.fileno()).st_size
                        gate.require(0 < size <= maximum, "provider response exceeds byte budget or is empty")
                        output.seek(0)
                        raw = output.read(maximum + 1)
                        gate.require(len(raw) == size, "provider response length differs")
                        return raw
                    finally:
                        if process.poll() is None:
                            process.kill()
                            process.wait()
        except OSError as exc:
            raise gate.GateError("provider GET execution failed") from exc


class Collector:
    """The same deterministic read sequence is used online and offline."""

    def __init__(self, reader):
        self.reader = reader
        self.requests = []
        self.files = {}
        self.total = 0
        self.json_total = 0

    def request(self, name, endpoint, limit=MAX_RESPONSE, *, archive=False):
        _allowed_endpoint(endpoint)
        gate.require(name not in self.files and name not in DERIVED and name != MANIFEST,
                     "duplicate collection member")
        gate.require(len(self.requests) < MAX_REQUESTS, "provider request budget exceeded")
        remaining = MAX_TOTAL - self.total
        if not archive:
            remaining = min(remaining, MAX_JSON_TOTAL - self.json_total)
        maximum = min(limit, remaining)
        gate.require(maximum > 0, "collection aggregate byte budget exhausted")
        raw = self.reader(endpoint, maximum)
        gate.require(isinstance(raw, bytes) and 0 < len(raw) <= maximum,
                     "bounded original provider response required")
        self.total += len(raw)
        if not archive:
            self.json_total += len(raw)
        self.files[name] = raw
        self.requests.append({"member": name, "endpoint": endpoint, "method": "GET",
                              "size_bytes": len(raw), "sha256": bundle._sha(raw),
                              "kind": "archive" if archive else "json"})
        return raw if archive else bundle._json(raw)

    def json(self, name, value):
        gate.require(name in DERIVED and name not in self.files, "unexpected derived member")
        raw = gate.canonical(value) + b"\n"
        gate.require(len(raw) <= gate.MAX_DOC_BYTES, "derived collection document exceeds limit")
        self.total += len(raw)
        gate.require(self.total <= MAX_TOTAL, "collection aggregate byte budget exceeded")
        self.files[name] = raw


def _path(suffix=""):
    return "repos/" + audit.REPOSITORY + suffix


def _pr_metadata(raw, repo, *, detail=False):
    row = provider._row(raw, repo, detail=detail, open_only=not detail)
    result = {key: row[key] for key in ("number", "id", "state", "title", "draft")}
    for side in ("base", "head"):
        obj = row[side]
        result[side] = {"ref": obj["ref"], "sha": obj["sha"], "repo": obj["repository"]}
    if detail:
        result.update(merged=row["merged"], merge_commit_sha=row["merge_commit_sha"])
    return result


def _provider_snapshot(c, side, repo):
    main = c.request("provider-" + side + "-main.json", _path("/git/ref/heads/main"))
    sha = provider._main(main)
    pages = []
    for n in range(1, provider.MAX_PAGES + 1):
        raw = c.request("provider-%s-%03d.json" % (side, n),
                        _path("/pulls?state=open&sort=created&direction=asc&per_page=%d&page=%d"
                              % (provider.PAGE_SIZE, n)))
        gate.require(isinstance(raw, list) and len(raw) <= provider.PAGE_SIZE, "invalid open PR page")
        rows = [_pr_metadata(row, repo) for row in raw]
        pages.append({"page": n, "per_page": provider.PAGE_SIZE, "state": "open",
                      "sort": "created", "direction": "asc", "items": rows})
        gate.require(sum(len(page["items"]) for page in pages) <= provider.MAX_OPEN,
                     "open PR roster exceeds limit")
        if len(raw) < provider.PAGE_SIZE:
            break
    else:
        raise gate.GateError("missing terminal open PR page")
    provider._pages(pages, repo)
    return {"main_ref": {"ref": "refs/heads/main", "object": {"type": "commit", "sha": sha}},
            "pages": pages}


def _provider_export(c, dependency_numbers, identity):
    repo = provider._repo(c.request("provider-repository.json", _path()))
    same(repo, {"id": identity["repository_id"], "full_name": identity["repository"]},
         "provider repository identity differs")
    before = _provider_snapshot(c, "before", repo)
    after = _provider_snapshot(c, "after", repo)
    numbers = {row["number"] for snap in (before, after) for page in snap["pages"] for row in page["items"]}
    numbers.update(dependency_numbers)
    numbers.add(identity["pr_number"])
    gate.require(len(numbers) <= provider.MAX_DETAILS, "provider detail roster exceeds limit")
    details = []
    for number in sorted(numbers):
        row = _pr_metadata(c.request("provider-detail-%d.json" % number, _path("/pulls/%d" % number)),
                           repo, detail=True)
        same(row["number"], number, "provider detail number differs")
        details.append(row)
    value = {"schema": provider.EXPORT, "repository": repo, "before": before, "after": after, "details": details}
    return value


def _provider(c, roster, roster_pin, identity):
    value = _provider_export(c, (row["number"] for row in roster["branches"]), identity)
    plan = provider.freeze(roster, roster_pin, identity)
    pin = provider.export_pin(value)
    observed = provider.assess(plan, plan["sha256"], roster, roster_pin, value, pin)
    c.json("provider-export.json", value)
    c.json("provider-plan.json", plan)
    c.json("provider-observation.json", observed)
    return observed, pin, plan["sha256"]


def _ci_pages(c, side, key, endpoint):
    pages = []
    for n in range(1, exporter.MAX_PAGES + 1):
        raw = c.request("ci-%s-%s-%03d.json" % (side, key, n),
                        endpoint + "?per_page=%d&page=%d" % (exporter.PAGE_SIZE, n))
        gate.require(isinstance(raw, dict) and isinstance(raw.get(key), list)
                     and len(raw[key]) <= exporter.PAGE_SIZE, "invalid CI page")
        gate.require(type(raw.get("total_count")) is int and 0 <= raw["total_count"] <= ci.MAX_RECORDS,
                     "invalid CI record count")
        pages.append({"page": n, "per_page": exporter.PAGE_SIZE, "response": raw})
        if len(raw[key]) < exporter.PAGE_SIZE:
            break
    else:
        raise gate.GateError("missing terminal CI page")
    return pages


def _ci_snapshot(c, side, identity, workflow):
    run_path = _path("/actions/runs/%d" % identity["run_id"])
    attempt = run_path + "/attempts/%d" % identity["run_attempt"]
    raw = {"run": c.request("ci-" + side + "-run.json", attempt),
           "job_pages": _ci_pages(c, side, "jobs", attempt + "/jobs"),
           "artifact_pages": _ci_pages(c, side, "artifacts", run_path + "/artifacts")}
    projected = exporter._snapshot(raw, identity, workflow)
    return raw, projected


def _checkout(c, identity):
    raw = c.request("provider-checkout.json", _path("/git/commits/" + identity["checkout_sha"]))
    gate.require(isinstance(raw, dict), "provider checkout object required")
    same(raw.get("sha"), identity["checkout_sha"], "provider checkout commit differs")
    same(ci._object(raw.get("tree")).get("sha"), identity["checkout_tree_sha"], "provider checkout tree differs")
    parents = [ci._object(parent).get("sha") for parent in ci._array(raw.get("parents"))]
    same(parents, [identity["base_sha"], identity["head_sha"]], "provider checkout parents differ")
    return {"commit": identity["checkout_sha"], "tree": identity["checkout_tree_sha"], "parents": parents}


def _artifact_specs(identity):
    result = [
        ("original.zip", ci.artifact_name(identity), ci.MAX_ARCHIVE, ci._artifact),
        ("citation.zip", citation.artifact_name(identity), citation.MAX_ARCHIVE, citation._artifact),
        ("payload.zip", release.artifact_name(identity), bundle.ARCHIVES["payload.zip"], release.artifact_metadata),
    ]
    for version in tested.VERSIONS:
        def getter(doc, ident, version=version):
            return tested._metadata(doc, ident, version)
        result.append(("pytest-" + version + ".zip", tested.artifact_name(identity, version),
                       tested.MAX_ARCHIVE_BYTES, getter))
    return result


def _artifact_rows(c, before, after, identity, download):
    rows = []
    for member, name, maximum, getter in _artifact_specs(identity):
        old = exporter._artifact_observation(name, getter, before["artifacts"], identity)
        new = exporter._artifact_observation(name, getter, after["artifacts"], identity)
        if old != new:
            state = "metadata_changed_between_snapshots"
        elif new["state"] != "observed_metadata_matches_native_identity":
            state = new["state"]
        elif not download:
            state = "download_not_requested"
        else:
            match = new["native_match"]
            endpoint = _path("/actions/artifacts/%d/zip" % match["artifact_id"])
            raw = c.request(member, endpoint, maximum, archive=True)
            same(bundle._sha(raw), match["archive_sha256"], "downloaded archive differs from provider digest")
            state = "original_archive_bytes_retained"
        rows.append({"member": member, "expected_name": name, "state": state,
                     "before": old, "after": new,
                     "archive_sha256": bundle._sha(c.files[member]) if member in c.files else None})
    return rows


def _scope(ci_plan, ci_pin, roster, roster_pin):
    identity = ci._pinned(ci_plan, ci_pin)
    same(identity["repository"], audit.REPOSITORY, "collection is limited to the issue-160 repository")
    frozen, _ = provider._scope(roster, roster_pin, identity)
    return identity, frozen


def collect(reader, ci_plan, ci_pin, roster, roster_pin, *, download=False, authorized=False):
    """Build the original and derived bytes with a trusted GET transport.

    The public CLI additionally requires explicit network consent; the
    injected reader is used for deterministic tests and offline inspection.
    """
    gate.require(authorized is True and type(download) is bool, "explicit private collection authorization required")
    identity, roster = _scope(ci_plan, ci_pin, roster, roster_pin)
    workflow = ci_plan["workflow_id"]
    c = Collector(reader)
    a, old = _ci_snapshot(c, "before", identity, workflow)
    checkout = _checkout(c, identity)
    observed, provider_pin, provider_plan_pin = _provider(c, roster, roster_pin, identity)
    b, new = _ci_snapshot(c, "after", identity, workflow)
    # The canonical provider export tool requires release IDs later. Keep
    # exact raw CI inputs now; no release IDs are invented while jobs run.
    value = {"schema": exporter.INPUT, "before": a, "after": b}
    raw_pin = exporter.input_pin(value)
    c.json("ci-export-input.json", value)
    delta = exporter._delta(old, new)
    stable = exporter._stable(delta)
    artifacts = _artifact_rows(c, old, new, identity, download)
    members = [{"name": name, "size_bytes": len(raw), "sha256": bundle._sha(raw)}
               for name, raw in sorted(c.files.items())]
    p = observed["payload"]
    manifest = gate.seal(SCHEMA, {
        "ci_plan_sha256": ci_pin, "source_roster_sha256": roster_pin,
        "identity": identity, "workflow_id": workflow, "provider_checkout": checkout,
        "archive_download_requested": download, "requests": c.requests, "request_count": len(c.requests),
        "members": members, "total_member_bytes": c.total,
        "ci_export_input_sha256": raw_pin, "provider_export_sha256": provider_pin,
        "provider_plan_sha256": provider_plan_pin, "provider_observation_sha256": observed["sha256"],
        "ci_snapshot_delta": delta, "projected_ci_snapshots_identical": stable,
        "current_required_job_success_observed": all(row["required_success_observed"] for row in new["required_jobs"]),
        "current_run_status": new["run"]["status"], "current_run_conclusion": new["run"]["conclusion"],
        "provider_scope_blockers": p["blockers"],
        "provider_candidate_exact_identity_observed": p["candidate"]["exact_candidate_identity_observed"],
        "expected_archives": artifacts,
        "downloaded_archive_count": sum(row["state"] == "original_archive_bytes_retained" for row in artifacts),
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(manifest)) + 1 <= MAX_MANIFEST, "collection manifest exceeds limit")
    return manifest, c.files


def _canonical(value):
    return gate.canonical(value) + b"\n"


def _publish(root, manifest, files, *, manifest_name=MANIFEST):
    root.mkdir(mode=0o700)
    for name, raw in sorted(files.items()):
        bundle._write_private(root / name, raw)
    entries, before = bundle._capture_directory(root, set(files), label="collection publication")
    for name, raw in files.items():
        gate.require(bundle._read_regular(entries[name], len(raw)) == raw, "published collection bytes differ")
    bundle._confirm_directory(root, set(files), before, label="collection publication")
    bundle._write_private(root / manifest_name, _canonical(manifest))


def prepare(directory, ci_plan, ci_pin, roster, roster_pin, *, reader=None, download=False,
            authorized=False, network_authorized=False, protected=(), timeout=DEFAULT_TIMEOUT):
    gate.require(authorized is True and network_authorized is True,
                 "explicit private custody and network authorization required")
    _scope(ci_plan, ci_pin, roster, roster_pin)
    root = private._location(directory, *protected)
    _timeout(timeout)
    result, files = collect(GhReader(timeout) if reader is None else reader, ci_plan, ci_pin, roster,
                            roster_pin, download=download, authorized=True)
    _publish(root, result, files)
    return result


def _read(directory, pin, *, schema=SCHEMA, flags=FLAGS, manifest_name=MANIFEST):
    root = Path(directory)
    entries, before = bundle._capture_directory(
        root, label="collection", maximum_members=MAX_REQUESTS + len(DERIVED) + 1)
    gate.require(manifest_name in entries, "collection directory incomplete")
    limits = {name: MAX_MANIFEST if name == manifest_name else gate.MAX_DOC_BYTES for name in entries}
    gate._preflight_directory_bytes(before, limits, MAX_TOTAL + MAX_MANIFEST)
    raw = bundle._read_regular(entries[manifest_name], MAX_MANIFEST)
    value = bundle._json(raw)
    p = gate.open_envelope(value, schema, pin)
    gate.require(raw == _canonical(value), "noncanonical collection manifest bytes")
    gate.require(all(p[key] is False for key in flags)
                 and p["private_custody_required"] is True and p["independent_review_required"] is True
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0,
                 "collection manifest claims unestablished authority")
    rows = p["members"]
    gate.require(isinstance(rows, list) and 0 < len(rows) <= MAX_REQUESTS + len(DERIVED),
                 "bounded collection member roster required")
    index, total = {}, 0
    for row in rows:
        gate.fields(row, ("name", "size_bytes", "sha256"))
        name, size = row["name"], row["size_bytes"]
        gate.require(isinstance(name, str) and name.isascii() and len(name) <= 128 and
                     all(ch.isalnum() or ch in "-." for ch in name) and not name.startswith(".") and
                     name.endswith((".json", ".zip")) and name not in (MANIFEST, manifest_name)
                     and name in entries and name not in index,
                     "unsafe or duplicate collection member")
        gate.require(type(size) is int and 0 < size <= min(gate.MAX_DOC_BYTES, MAX_TOTAL-total),
                     "collection member size exceeds limit")
        gate._digest(row["sha256"])
        index[name] = row
        total += size
    expected = [*index, manifest_name]
    same(sorted(entries), sorted(expected), "collection directory roster differs")
    sizes = {name: row["size_bytes"] for name, row in index.items()}
    sizes[manifest_name] = len(raw)
    gate._preflight_directory_bytes(before, limits, MAX_TOTAL + MAX_MANIFEST, exact_sizes=sizes)
    files = {}
    for name, row in index.items():
        data = bundle._read_regular(entries[name], row["size_bytes"])
        same(len(data), row["size_bytes"], "retained collection member size differs")
        same(bundle._sha(data), row["sha256"], "retained collection member digest differs")
        files[name] = data
    bundle._confirm_directory(root, expected, before, label="collection")
    same(p["total_member_bytes"], total, "collection byte denominator differs")
    same([row["name"] for row in rows], sorted(files), "collection member order differs")
    return value, files


class RetainedReader:
    """Strictly consume the original request sequence; no network fallback."""

    def __init__(self, records, files):
        gate.require(isinstance(records, list) and len(records) <= MAX_REQUESTS, "bounded request roster required")
        self.records, self.files, self.position = records, files, 0

    def __call__(self, endpoint, maximum):
        gate.require(self.position < len(self.records), "retained request missing")
        row = self.records[self.position]
        self.position += 1
        gate.fields(row, ("member", "endpoint", "method", "size_bytes", "sha256", "kind"))
        same(row["method"], "GET", "retained request method differs")
        same(row["endpoint"], endpoint, "retained request endpoint differs")
        gate.require(row["member"] in self.files and row["member"] not in DERIVED, "retained response missing")
        raw = self.files[row["member"]]
        gate.require(0 < len(raw) <= maximum, "retained response exceeds request budget")
        same(row["size_bytes"], len(raw), "retained response size differs")
        same(row["sha256"], bundle._sha(raw), "retained response digest differs")
        return raw


def _inspect_files(directory, pin, ci_plan, ci_pin, roster, roster_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private collection inspection authorization required")
    value, files = _read(directory, pin)
    p = value["payload"]
    same(p["ci_plan_sha256"], ci_pin, "collection CI plan pin differs")
    same(p["source_roster_sha256"], roster_pin, "collection source roster pin differs")
    reader = RetainedReader(p["requests"], files)
    result, rebuilt = collect(reader, ci_plan, ci_pin, roster, roster_pin,
                              download=p["archive_download_requested"], authorized=True)
    same(reader.position, len(reader.records), "unconsumed retained request")
    same(value, result, "retained provider collection does not reproduce")
    gate.require(files == rebuilt, "retained provider collection members do not reproduce")
    return result, rebuilt


def inspect(directory, pin, ci_plan, ci_pin, roster, roster_pin, *, authorized=False):
    return _inspect_files(directory, pin, ci_plan, ci_pin, roster, roster_pin, authorized=authorized)[0]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("collect", "inspect"))
    parser.add_argument("--ci-plan", required=True)
    parser.add_argument("--ci-plan-sha256", required=True)
    parser.add_argument("--roster", required=True)
    parser.add_argument("--roster-sha256", required=True)
    parser.add_argument("--directory", required=True)
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--output")
    parser.add_argument("--timeout-seconds", type=int, default=DEFAULT_TIMEOUT)
    parser.add_argument("--download-artifacts", action="store_true")
    parser.add_argument("--confirm-private-custody", action="store_true")
    parser.add_argument("--confirm-network-get", action="store_true")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private collection custody required")
        ci_plan, roster = gate.read_json(args.ci_plan), gate.read_json(args.roster)
        inputs = (ci_plan, args.ci_plan_sha256, roster, args.roster_sha256)
        if args.action == "collect":
            gate.require(args.confirm_network_get and args.manifest_sha256 is None and args.output is None,
                         "collect requires explicit network authorization and fresh directory")
            value = prepare(args.directory, *inputs, download=args.download_artifacts,
                            authorized=True, network_authorized=True, timeout=args.timeout_seconds,
                            protected=(args.ci_plan, args.roster))
        else:
            gate.require(not args.confirm_network_get and not args.download_artifacts and args.manifest_sha256 and args.output,
                         "inspect is offline and requires independent manifest pin and fresh output")
            root = private._location(args.directory, args.ci_plan, args.roster, existing=True)
            target = bundle._target(args.output, root, args.ci_plan, args.roster)
            value = inspect(root, args.manifest_sha256, *inputs, authorized=True)
            gate.write_json(target, value)
        print(value["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError):
        print("private provider collection refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
