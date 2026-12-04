# Combined source and CI candidate evidence

Issue #160 requires source preservation and full integration CI before
further assurance behavior is promoted. The existing source and CI
validators observe different objects; a PR head is not necessarily the
synthetic merge checkout tested by GitHub Actions. This adapter binds
them without inventing another scoring engine.

Retain the original checklist, map, capability specification, citation
extension, dependency roster and citation CI plan with their separate
independent digests. The roster must identify the exact PR, base and
repository and either its head or tested checkout commit. Freeze the
combined plan with:

```sh
python -m tools.issue160_combined_candidate_evidence freeze \
  --checklist "$CHECKLIST" --checklist-sha256 "$CHECKLIST_PIN" \
  --mapping "$MAP" --mapping-sha256 "$MAP_PIN" \
  --spec "$SPEC" --spec-sha256 "$SPEC_PIN" \
  --roster "$ROSTER" --roster-sha256 "$ROSTER_PIN" \
  --extension "$EXTENSION" --extension-sha256 "$EXTENSION_PIN" \
  --ci-plan "$CI_PLAN" --ci-plan-sha256 "$CI_PLAN_PIN" \
  --output "$COMBINED_PLAN"
```

The plan does not fetch remote Git objects or infer PR completeness.
Retain its digest separately. Use the same six input files and pins,
`assess`, and the following additional flags:

```sh
  --repository "$TRUSTED_GIT_REPOSITORY" \
  --plan "$COMBINED_PLAN" --plan-sha256 "$COMBINED_PLAN_PIN" \
  --run "$RUN_JSON" --jobs "$JOBS_JSON" --artifacts "$ARTIFACTS_JSON" \
  --original-archive "$ORIGINAL_ARCHIVE" --citation-archive "$CITATION_ARCHIVE" \
  --payload-archive "$PAYLOAD_ARCHIVE" \
  --output "$COMBINED_OBSERVATION"
```

The trusted repository must contain complete pinned source objects.
The verifier inspects the actual two-parent merge commit without
requiring the working directory to be checked out at that revision.
The two ordered parents must be the exact base and head. The Git
tree OID and canonical complete tree digest must match the CI
checkout. If the roster names the PR head instead of the checkout,
the full source tree must equal the checkout tree. If it differs,
freeze a new roster observing the checkout itself.

The original and citation archives must refer to their respective independently
retained signing and core releases, with the same package version. The existing
payload comparison gate replays both profiles and requires the complete payload
archive. Each complete profile must also report the exact tested checkout tree
and the same package version as the installed acceptance receipts. Each
available application receipt, even in a partial archive, must declare the
complete expected source roster and Git blob commitments of the actual local
checkout. The comparison does not independently read wheel or installed bytes.
The citation rehearsal steps must follow the required payload comparison steps. The original validator remains required; a passed supplementary citation
run is not a replacement. Incomplete CI or absent archives remain visible.

All source dependencies and selected anchors are checked using the
existing source capture. Nonmatching proposals and unavailable anchors
are separate from CI blockers. Requirements without selected anchors
remain explicit, including process and external dependencies. A
source mismatch may represent an intentional newer change, but this
command cannot determine semantic equivalence or authorize closure.

The command returns 0 when the declared source and CI observations
are complete, 3 for a valid observation with blockers, and 2 for
inconsistent inputs. Exit code 0 is not a merge or release approval.
Use `verify` with the same inputs and `--report` and independently
retained `--report-sha256` to reproduce the report exactly.

The tool does not authenticate exported GitHub data, review clinical
methods, prove live PR roster completeness or run CI. All requirement
closure, clinical qualification, security review, governance and
deployment authorization remain separate.
