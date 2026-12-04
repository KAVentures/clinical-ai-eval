"""Minimize and reconcile two retained REST exports for one exact CI attempt.

This does not call GitHub or infer missing execution identity. It preserves
all job and step states required by the existing combined evidence assessor.
Run-level artifacts are not assumed to be attempt-specific; the native
artifact names and identity checks remain authoritative. Private raw provider
exports must be independently retained with their request provenance.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_ci_evidence as ci
from . import issue160_citation_ci_evidence as citation
from . import issue160_integration_gate as gate
from . import issue160_release_evidence as release

SCHEMA = "issue160-ci-provider-export-observation/1"
INPUT = "issue160-ci-provider-export-input/1"
MAX_PAGES = 20
PAGE_SIZE = 100
MAX_RAW_BYTES = gate.MAX_DOC_BYTES
FLAGS = tuple(sorted(set(ci.AUTHORITY) | {
    "provider_exports_authenticated",
    "provider_pagination_completeness_established",
    "runner_identity_independently_attested",
    "execution_independently_reproduced",
    "artifact_bytes_independently_verified",
    "clinical_validation",
    "merge_authorized",
    "deployment_authorized",
}))
LIMITATIONS = (
    "Input is two retained offline REST exports; request provenance and provider authenticity require separate review.",
    "Matching projected snapshots cannot prove an atomic or exhaustive provider view.",
    "All jobs and steps, including non-required steps, retain their reported execution state.",
    "Artifact metadata does not establish archive custody; native archive verification remains required.",
    "No CI execution, clinical qualification, or release decision is authorized by this report.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _status_fields(row):
    state, conclusion = ci._status(row)
    return {"status": state, "conclusion": conclusion}


def _run(row, identity, workflow_id):
    ci._check_run(row, identity, workflow_id)
    pr = row["pull_requests"][0]
    return {
        "id": row["id"],
        "run_attempt": row["run_attempt"],
        "workflow_id": row["workflow_id"],
        "head_sha": row["head_sha"],
        "repository": {"id": row["repository"]["id"], "full_name": row["repository"]["full_name"]},
        "path": row["path"],
        "event": row["event"],
        "pull_requests": [{
            "number": pr["number"],
            "head": {"sha": pr["head"]["sha"]},
            "base": {"sha": pr["base"]["sha"], "ref": pr["base"]["ref"],
                     "repo": {"id": pr["base"]["repo"]["id"]}},
        }],
        **_status_fields(row),
    }


def _step(row):
    row = ci._object(row)
    name = row.get("name")
    gate.require(isinstance(name, str) and 0 < len(name) <= 500, "bounded CI step name required")
    return {"number": ci._id(row.get("number")), "name": name, **_status_fields(row)}


def _job(row):
    row = ci._object(row)
    name = row.get("name")
    gate.require(name in ci.REQUIRED_STEPS, "unexpected CI job")
    steps = [_step(step) for step in ci._array(row.get("steps"))]
    return {
        "id": ci._id(row.get("id")),
        "name": name,
        "run_id": ci._id(row.get("run_id")),
        "run_attempt": ci._id(row.get("run_attempt")),
        "head_sha": gate._oid(row.get("head_sha"), "sha1"),
        "steps": sorted(steps, key=lambda step: step["number"]),
        **_status_fields(row),
    }


def _artifact(row):
    row = ci._object(row)
    name = row.get("name")
    gate.require(isinstance(name, str) and 0 < len(name) <= 500, "bounded artifact name required")
    result = {"id": ci._id(row.get("id")), "name": name}
    # Preserve missing identity and digest fields as missing, not guessed
    # null values. Only the native expected artifact validators determine
    # whether an absent field is adverse or irrelevant to this attempt.
    if "expired" in row:
        gate.require(type(row["expired"]) is bool, "invalid artifact expiry state")
        result["expired"] = row["expired"]
    if "digest" in row:
        digest = row["digest"]
        gate.require(digest is None or isinstance(digest, str) and len(digest) <= 256,
                     "invalid artifact digest metadata")
        result["digest"] = digest
    if "workflow_run" in row:
        linked = row["workflow_run"]
        if linked is None:
            result["workflow_run"] = None
        else:
            linked = ci._object(linked)
            result["workflow_run"] = {key: linked[key] for key in ("id", "repository_id", "head_sha")
                                      if key in linked}
    return result


def _pages(pages, key, projector):
    """Check declared consecutive pages and stable total count before flattening.

    The canonical CI gate deliberately bounds its complete job/artifact
    rosters. More than that limit must be handled by an independently
    reviewed future schema, never by dropping irrelevant records.
    """
    gate.require(isinstance(pages, list) and 1 <= len(pages) <= MAX_PAGES,
                 "bounded CI pagination walk required")
    rows, seen, sizes, declared_total = [], set(), [], None
    for number, page in enumerate(pages, 1):
        gate.fields(page, ("page", "per_page", "response"))
        same(page["page"], number, "CI page sequence differs")
        same(page["per_page"], PAGE_SIZE, "fixed CI page size required")
        response = ci._object(page["response"])
        total = response.get("total_count")
        gate.require(type(total) is int and 0 <= total <= ci.MAX_RECORDS,
                     "CI total count outside native roster limit")
        if declared_total is None:
            declared_total = total
        same(total, declared_total, "CI total count changed across pages")
        raw = response.get(key)
        gate.require(isinstance(raw, list) and len(raw) <= PAGE_SIZE, "invalid CI page size")
        if number < len(pages):
            gate.require(len(raw) == PAGE_SIZE, "short nonterminal CI page")
        else:
            gate.require(len(raw) < PAGE_SIZE, "missing terminal CI page")
        sizes.append(len(raw))
        for item in raw:
            projected = projector(item)
            gate.require(projected["id"] not in seen, "duplicate CI record across pages")
            rows.append(projected)
            seen.add(projected["id"])
    same(len(rows), declared_total, "CI page total does not reproduce")
    result = {"total_count": declared_total, key: sorted(rows, key=lambda row: row["id"])}
    ci._records(result, key)
    return result, sizes


def _snapshot(value, identity, workflow_id):
    gate.fields(value, ("run", "job_pages", "artifact_pages"))
    run = _run(value["run"], identity, workflow_id)
    jobs, job_sizes = _pages(value["job_pages"], "jobs", _job)
    artifacts, artifact_sizes = _pages(value["artifact_pages"], "artifacts", _artifact)
    job_summary, citation_steps = citation._step_records(jobs, identity)
    payload_steps = release.additional_steps(jobs, identity)
    # Cross-stage order is enforced by the combined assessor; verify it
    # here as well using the same two ordered step observations.
    left = [row["number"] for row in payload_steps if row["number"] is not None]
    right = [row["number"] for row in citation_steps if row["number"] is not None]
    gate.require(not left or not right or max(left) < min(right),
                 "citation acceptance precedes required payload comparison")
    return {
        "run": run, "jobs": jobs, "artifacts": artifacts,
        "job_page_sizes": job_sizes, "artifact_page_sizes": artifact_sizes,
        "required_jobs": job_summary, "citation_steps": citation_steps,
        "payload_steps": payload_steps,
    }


def _index(rows, key):
    result = {}
    for row in rows:
        number = row[key]
        gate.require(number not in result, "duplicate projected CI record")
        result[number] = row
    return result


def _record_delta(before, after, key):
    a, b = _index(before[key], "id"), _index(after[key], "id")
    common = set(a) & set(b)
    return {
        "only_before": sorted(set(a) - set(b)),
        "only_after": sorted(set(b) - set(a)),
        "changed_ids": sorted(n for n in common if gate.canonical(a[n]) != gate.canonical(b[n])),
    }


def _delta(before, after):
    return {
        "run_changed": gate.canonical(before["run"]) != gate.canonical(after["run"]),
        "jobs": _record_delta(before["jobs"], after["jobs"], "jobs"),
        "artifacts": _record_delta(before["artifacts"], after["artifacts"], "artifacts"),
        "job_page_sizes_changed": before["job_page_sizes"] != after["job_page_sizes"],
        "artifact_page_sizes_changed": before["artifact_page_sizes"] != after["artifact_page_sizes"],
    }


def _stable(delta):
    return (not delta["run_changed"] and not delta["job_page_sizes_changed"]
            and not delta["artifact_page_sizes_changed"]
            and not any(delta[section][field] for section in ("jobs", "artifacts")
                        for field in ("only_before", "only_after", "changed_ids")))


def input_pin(value):
    gate.fields(value, ("schema", "before", "after"))
    same(value["schema"], INPUT, "incorrect CI export input schema")
    gate.require(len(gate.canonical(value)) <= MAX_RAW_BYTES, "CI export exceeds size limit")
    return gate.digest(value)


def _artifact_observation(name, getter, artifacts, identity):
    # Expired or malformed relevant metadata must remain a visible problem.
    # Preserve the specific raw projected metadata alongside the state, not
    # a fabricated matching digest or an absent-artifact classification.
    rows = [row for row in artifacts["artifacts"] if row["name"] == name]
    gate.require(len(rows) <= 1, "duplicate expected artifact name")
    if not rows:
        return {"name": name, "state": "not_observed", "metadata": None, "native_match": None}
    try:
        matched = getter(artifacts, identity)
    except ValueError:
        return {"name": name, "state": "metadata_refused_by_native_validator",
                "metadata": rows[0], "native_match": None}
    gate.require(matched is not None, "expected artifact disappeared during native metadata check")
    return {"name": name, "state": "observed_metadata_matches_native_identity",
            "metadata": rows[0], "native_match": matched}


def assess(plan, plan_pin, value, value_pin):
    identity = citation._pinned(plan, plan_pin)
    same(input_pin(value), gate._digest(value_pin), "independent CI export input pin differs")
    workflow = plan["ci_plan"]["workflow_id"]
    before = _snapshot(value["before"], identity, workflow)
    after = _snapshot(value["after"], identity, workflow)
    delta = _delta(before, after)
    stable = _stable(delta)
    artifacts = after["artifacts"]
    names = (
        (ci.artifact_name(identity), ci._artifact),
        (citation.artifact_name(identity), citation._artifact),
        (release.artifact_name(identity), release.artifact_metadata),
    )
    observations = [_artifact_observation(name, getter, artifacts, identity) for name, getter in names]
    metadata_blockers = []
    if not stable:
        metadata_blockers.append("retained_ci_snapshots_differ")
    metadata_blockers.extend("artifact_metadata_refused:" + row["name"] for row in observations
                             if row["state"] == "metadata_refused_by_native_validator")
    # Absence of a needed archive is not the same as inconsistent export
    # metadata. Canonical combined assessment retains that as a blocker.
    # A stable but incomplete job roster is likewise a legitimate input.
    normalized = None if metadata_blockers else {
        key: after[key] for key in ("run", "jobs", "artifacts")
    }
    result = gate.seal(SCHEMA, {
        "citation_ci_plan_sha256": plan_pin,
        "input_sha256": value_pin,
        "identity": identity,
        "before": before,
        "after": after,
        "snapshot_delta": delta,
        "projected_snapshots_identical": stable,
        "expected_artifact_metadata": observations,
        "metadata_blockers": metadata_blockers,
        "normalized_native_inputs": normalized,
        "normalized_inputs_available": normalized is not None,
        "required_job_success_observed": all(row["required_success_observed"] for row in after["required_jobs"]),
        "artifact_bytes_supplied": False,
        "independent_review_required": True,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "CI export observation exceeds limit")
    return result


def verify(report, pin, *inputs):
    gate.open_envelope(report, SCHEMA, pin)
    result = assess(*inputs)
    same(report, result, "CI provider export observation does not reproduce")
    return result


def read_raw(directory):
    """Read exact before/after raw REST files; do not make network requests."""
    root = Path(directory)
    gate.require(root.is_dir() and not root.is_symlink(), "private raw CI directory required")
    fixed = {"before-run.json", "after-run.json"}
    entries, groups, total = {}, {}, 0
    for entry in root.iterdir():
        name = entry.name
        gate.require(not entry.is_symlink() and entry.is_file(), "regular CI export file required")
        if name not in fixed:
            parts = name.split("-")
            gate.require(len(parts) == 3 and parts[0] in ("before", "after")
                         and parts[1] in ("jobs", "artifacts") and parts[2].endswith(".json"),
                         "unexpected raw CI filename")
            token = parts[2][:-5]
            gate.require(token.isascii() and token.isdecimal() and len(token) == 3,
                         "noncanonical CI page filename")
            number = int(token)
            gate.require(1 <= number <= MAX_PAGES and token == "%03d" % number,
                         "invalid CI page number")
            group = groups.setdefault((parts[0], parts[1]), {})
            gate.require(number not in group, "duplicate CI page number")
            group[number] = entry
        entries[name] = entry
        total += entry.stat().st_size
        gate.require(len(entries) <= len(fixed) + 4 * MAX_PAGES and total <= MAX_RAW_BYTES,
                     "raw CI export exceeds limit")
    gate.require(fixed <= set(entries), "raw CI run metadata missing")
    result = {"schema": INPUT}
    for side in ("before", "after"):
        row = {"run": gate.read_json(entries[side + "-run.json"])}
        for key, field in (("jobs", "job_pages"), ("artifacts", "artifact_pages")):
            group = groups.get((side, key), {})
            gate.require(bool(group), "missing raw CI pagination walk")
            same(sorted(group), list(range(1, len(group) + 1)), "raw CI page sequence differs")
            row[field] = [{"page": n, "per_page": PAGE_SIZE, "response": gate.read_json(group[n])}
                          for n in sorted(group)]
        result[side] = row
    input_pin(result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    capture = sub.add_parser("assemble")
    capture.add_argument("--directory", required=True)
    capture.add_argument("--output", required=True)
    for action in ("assess", "verify"):
        command = sub.add_parser(action)
        for key in ("ci-plan", "ci-plan-sha256", "input", "input-sha256", "output"):
            command.add_argument("--" + key, required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    a = parser.parse_args(argv)
    try:
        target = Path(a.output)
        gate.require(not target.exists() and not target.is_symlink() and target.parent.is_dir(),
                     "new CI export output required")
        if a.action == "assemble":
            root = Path(a.directory).resolve(strict=True)
            out = target.resolve()
            gate.require(out != root and root not in out.parents,
                         "write outside private raw CI directory")
            value = read_raw(a.directory)
            gate.write_json(target, value)
            print(input_pin(value))
            return 0
        inputs = (gate.read_json(a.ci_plan), a.ci_plan_sha256, gate.read_json(a.input), a.input_sha256)
        result = (assess(*inputs) if a.action == "assess" else
                  verify(gate.read_json(a.report), a.report_sha256, *inputs))
        gate.write_json(target, result)
        print(result["sha256"])
        return 0 if result["payload"]["normalized_inputs_available"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("CI provider export unavailable or inconsistent; no release conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
