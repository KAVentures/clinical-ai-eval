# Issue #160: exact integration source gate

The source integration gate is a local read-only release-engineering
tool for reconciling independently developed branches against a pinned
common baseline. It is not a merge bot, CI attestation, hospital
acceptance, clinical validation, or deployment authorization.

Run it from a trusted checkout of the tool, using a local Git repository
that contains the exact independently retained base and branch commits.
Fetch any missing commits through an approved separate Git operation.
The tool itself never fetches, checks out, executes candidate code,
changes branches, modifies refs, runs hooks, or initializes submodules.
Git must support full object format reporting. A complete repository
with the intended ancestry is necessary.

## 1. Freeze the source plan

    python tools/issue160_integration_gate.py --repository REPO plan --base BASE_COMMIT --integration INTEGRATION_HEAD --protected PROTECTED_HEAD --output PRIVATE/source-plan.json

Every argument is a full lowercase Git commit object ID, not a mutable
branch or symbolic ref. Both branches must descend from the pinned base.
The plan records a canonical digest of each complete flat tree, exact
path counts and every changed path's base, integration and protected
blob/gitlink identity and mode.

A change made by only one branch is preserved. An identical change
by both branches is preserved once. Distinct changes to a shared path
are unresolved, including delete/modify and different executable modes.
File/directory conflicts can arise from otherwise disjoint path names,
so the expected combined tree is also checked for prefix conflicts.
The automatic tree digest is available only if every conflict is absent.

Retain the plan digest separately. It is a digest of a reproducible
content inventory, not independent evidence that a clinical capability
works or that any particular branch is ready to merge.

## 2. Record explicitly reviewed integration edits when necessary

For a conflict-free exact union and merge preserving both branch heads,
no resolution document is required. Otherwise, prepare an independently
reviewed resolution specification with precisely these fields:

    {
      "history_mode": "both_ancestors",
      "history_basis_sha256": null,
      "rows": [
        {
          "path": "caeval/example.py",
          "expected": {
            "mode": "100644",
            "type": "blob",
            "oid": "FULL_GIT_BLOB_ID"
          },
          "basis_sha256": "EXACT_EXTERNAL_REVIEW_BASIS_SHA256"
        }
      ]
    }

Use null for expected to explicitly resolve a path as deleted. Every
divergent shared path and every involved file/directory conflict path
must have exactly one resolution. Additional integration edits (new,
changed or deleted paths) must also be explicitly accounted for, with
an independent external review-basis digest. Redundant entries and
resolutions that leave an impossible combined tree are rejected.

The default history mode requires both original branch heads to be
ancestors of the proposed combined candidate. A reviewed squash/rebase
may instead use content_only with a separately retained history basis
digest. The candidate must still descend from the pinned base and
match the exact reviewed content. The report always discloses all
three actual ancestry results. This exception is not proof of preserved
commit history, peer review or merge authorization.

    python tools/issue160_integration_gate.py --repository REPO resolve --plan PRIVATE/source-plan.json --plan-sha256 PLAN_PIN --spec PRIVATE/reviewed-resolutions.json --output PRIVATE/resolutions.json

The tool verifies the original source plan from local Git objects,
then records the exact reviewed tree selections. It cannot verify
the actual external human review or scientific equivalence of a change.

## 3. Check a proposed integrated commit

    python tools/issue160_integration_gate.py --repository REPO check --plan PRIVATE/source-plan.json --plan-sha256 PLAN_PIN --candidate EXACT_COMBINED_COMMIT --output PRIVATE/content-gate.json

When applicable add --resolutions PRIVATE/resolutions.json and
--resolutions-sha256 RESOLUTION_PIN. The proposed candidate must match
every expected path, object identity, and mode, including deletions.
The report enumerates unresolved conflicts, missing paths, unexpected
paths and content or mode changes. It never silently accepts a
different file because a similarly named module is present.

Exit status 0 means the requested operation completed (for check, the
exact source-content and required ancestry gate passed). Status 2
means invalid input, unavailable objects or output failure. Status 3
means a valid check report was published but the source gate failed.
Outputs are exclusively created; existing receipts are not replaced.

## 4. Separate remaining release gates

A passing source gate is only one part of integration acceptance.
Run the exact combined commit's complete repository CI, installed
wheel checks, dependency/security review, migration and restoration
rehearsal, native browser and agent acceptance, and the independently
governed clinical research required by issue #160. The source gate
does not run those tests, verify any CI claim, authorize a merge, or
assert clinical maturity.

A subsequent change to base, branch, candidate or reviewed resolutions
requires a new exact source check. Do not treat an old pinned plan as
verification of a newer branch. Git object identity protects against
unintentional content differences in a trusted repository, not a
malicious repository or administrator who can replace all independent
pins. A local Git object inventory does not include worktree changes,
external data, resolved dependencies, submodule contents, or build
outputs. Review these separately. Symlinks and gitlinks are compared
as Git entries, never dereferenced or executed.

## Tests

    python -m pytest -q tests_unit/test_issue160_integration_gate.py

The tests use disposable real Git repositories to exercise additions,
deletions, mode changes, identical and divergent edits, file/directory
conflicts, ancestry and reviewed resolution rules, malformed inputs,
non-overwriting receipts and read-only source verification.
