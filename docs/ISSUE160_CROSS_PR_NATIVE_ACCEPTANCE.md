# Issue 160: distinct-candidate native acceptance and provider replay

Stage A integration tooling. This extends the canonical native combined
assessment, provider roster observation, and cross-PR source handoff. It
does not add a clinical scoring engine, modify the physician validation
protocol, or establish new clinical or release authority.

## When to use this layer

A consolidated main-target PR may be replaced by a distinct candidate
PR, with its own independently pinned GitHub workflow run and installed
acceptance archives. The prior candidate may have a complete retained
native observation. That observation does not establish that the current
candidate was tested, even if the two complete checkout trees are equal.

For repeated observations of one PR, use the existing same-PR continuity
tool. For distinct candidates without independently retained native
packages, use the source-only handoff. The source-only path remains
available for stacked drafts such as #171. The canonical native release
identity requires PRs targeting main; the new adapter does not weaken
that contract. A stacked branch's tests are not a main-target receipt.

All tools below are offline, read-only with respect to the Git
repository, and private. Use a trusted local reviewer toolchain and
trusted Git repository containing all required immutable objects. These
tools never fetch from GitHub, execute candidate code, install a release,
authenticate an export, or perform a GitHub action.

## 1. Freeze a distinct-candidate native plan

Prepare separately for each main-target candidate the canonical private
combined replay package with its retained combined observation. Retain
independent package byte SHA-256 and manifest SHA-256 pins. Independently
capture the canonical cross-PR source handoff from the exact source
rosters in those packages and retain its pin.

```bash
native_args=(
  --repository "$LOCAL_REPOSITORY"
  --previous-package "$PREVIOUS_PACKAGE"
  --current-package "$CURRENT_PACKAGE"
  --handoff "$PRIVATE_HANDOFF"
  --confirm-private-custody
)
python -m tools.issue160_cross_pr_native_acceptance freeze \
  "${native_args[@]}" \
  --previous-manifest-sha256 "$PREVIOUS_MANIFEST_PIN" \
  --previous-package-sha256 "$PREVIOUS_PACKAGE_PIN" \
  --current-manifest-sha256 "$CURRENT_MANIFEST_PIN" \
  --current-package-sha256 "$CURRENT_PACKAGE_PIN" \
  --handoff-sha256 "$HANDOFF_PIN" \
  --output "$NEW_NATIVE_PLAN"
```

This checks package bytes, manifest/retained observation associations and
the handoff header, but does not inspect local Git or replay acceptance.
The two PR identities must differ, as must their workflow run IDs,
package and plan commitments, and source roster pins. The same complete
source tree can legitimately occur in distinct candidates. A package
without a retained native combined observation is refused.

Record the printed plan digest separately. Capture the full comparison:

```bash
python -m tools.issue160_cross_pr_native_acceptance capture \
  "${native_args[@]}" --plan "$NEW_NATIVE_PLAN" \
  --plan-sha256 "$NATIVE_PLAN_PIN" --output "$NEW_NATIVE_ACCEPTANCE"
```

Do not repeat or replace the input pins after freezing. To verify the
comparison, use `verify` with the same arguments, `--report` and
`--report-sha256`, and a fresh output file.

Both source audits must reproduce the independently pinned handoff.
Both private combined packages must reproduce their retained native
observations, including exact source audit commitment and complete
tested checkout tree. The report retains separate job and step states,
archive commitments and native integration blockers. A missing current
archive remains a blocker even if the prior run retained it. Identical
release IDs or job names do not authorize reuse of any historical
receipt. The reported current completeness is the current native
observation, not a merge decision.

## 2. Compare independently retained provider scope

For each candidate, retain the canonical provider roster plan,
provider observation and exact offline export with their independent
pins. A stable export may legitimately cover both candidates, but each
candidate must have a distinct plan and observation tied to its source
roster and exact workflow identity.

```bash
provider_args=(
  --repository "$LOCAL_REPOSITORY"
  --native-plan "$NEW_NATIVE_PLAN"
  --native-acceptance "$NEW_NATIVE_ACCEPTANCE"
  --handoff "$PRIVATE_HANDOFF"
  --previous-package "$PREVIOUS_PACKAGE"
  --current-package "$CURRENT_PACKAGE"
  --previous-provider-plan "$PREVIOUS_PROVIDER_PLAN"
  --previous-provider-observation "$PREVIOUS_PROVIDER_OBSERVATION"
  --previous-provider-export "$PREVIOUS_PROVIDER_EXPORT"
  --current-provider-plan "$CURRENT_PROVIDER_PLAN"
  --current-provider-observation "$CURRENT_PROVIDER_OBSERVATION"
  --current-provider-export "$CURRENT_PROVIDER_EXPORT"
  --confirm-private-custody
)
python -m tools.issue160_cross_pr_provider_review freeze \
  "${provider_args[@]}" \
  --native-plan-sha256 "$NATIVE_PLAN_PIN" \
  --native-acceptance-sha256 "$NATIVE_ACCEPTANCE_PIN" \
  --previous-provider-plan-sha256 "$PREVIOUS_PROVIDER_PLAN_PIN" \
  --previous-provider-observation-sha256 "$PREVIOUS_PROVIDER_OBSERVATION_PIN" \
  --previous-provider-export-sha256 "$PREVIOUS_PROVIDER_EXPORT_PIN" \
  --current-provider-plan-sha256 "$CURRENT_PROVIDER_PLAN_PIN" \
  --current-provider-observation-sha256 "$CURRENT_PROVIDER_OBSERVATION_PIN" \
  --current-provider-export-sha256 "$CURRENT_PROVIDER_EXPORT_PIN" \
  --output "$NEW_PROVIDER_REVIEW_PLAN"
python -m tools.issue160_cross_pr_provider_review capture \
  "${provider_args[@]}" --plan "$NEW_PROVIDER_REVIEW_PLAN" \
  --plan-sha256 "$PROVIDER_REVIEW_PLAN_PIN" --output "$NEW_PROVIDER_REVIEW"
```

The provider freeze step records the independent commitments; full
associations are checked during capture. Capture first independently
replays both provider exports, refusing mismatched candidate/source
identity, wrong pins, contradictory reported provider IDs or forged
provider observations. It then replays the native acceptance and exact
source handoff. It compares all observed PR numbers, distinguishing
candidate, declared dependency, unclassified open PR and not observed.
A current provider head differing from the frozen source proposal remains
a blocker, not a replacement source roster. Omitted or closed PRs remain
historical review subjects. Changed blocker labels are text observations,
not proof of review task resolution.

The `verify` action requires the same frozen plan and inputs plus
`--report` and its independently retained `--report-sha256`. Keep
each plan and output separate, in restricted private storage.

## 3. Fixed-roster private dossier

A convenient exact directory roster avoids having to pass every native
and provider file individually during repeat verification. The operator
assembles these thirteen input files, retaining the already established
independent semantic pins:

| File | Meaning |
| --- | --- |
| native-plan.json | Distinct-candidate native plan |
| native-acceptance.json | Retained native comparison |
| source-handoff.json | Original exact cross-PR source handoff |
| previous-package.zip | Previous native combined replay package |
| current-package.zip | Current native combined replay package |
| provider-review-plan.json | Distinct-candidate provider review plan |
| provider-review.json | Retained provider review |
| previous-provider-plan.json | Previous canonical provider roster plan |
| previous-provider-observation.json | Previous canonical provider observation |
| previous-provider-export.json | Previous original provider export |
| current-provider-plan.json | Current canonical provider roster plan |
| current-provider-observation.json | Current canonical provider observation |
| current-provider-export.json | Current original provider export |

No additional file, symlink or directory member is permitted. The
manifest and subsequent receipts are written outside the input directory
and repository. The tool does not copy, extract or encrypt the archives.
Use an approved restricted directory and independently retained pins.

```bash
dossier_args=(
  --repository "$LOCAL_REPOSITORY"
  --directory "$PRIVATE_DOSSIER"
  --provider-plan-sha256 "$PROVIDER_REVIEW_PLAN_PIN"
  --provider-report-sha256 "$PROVIDER_REVIEW_PIN"
  --confirm-private-custody
)
python -m tools.issue160_cross_pr_acceptance_dossier capture \
  "${dossier_args[@]}" --output "$NEW_DOSSIER_MANIFEST"
python -m tools.issue160_cross_pr_acceptance_dossier inspect \
  "${dossier_args[@]}" --manifest "$NEW_DOSSIER_MANIFEST" \
  --manifest-sha256 "$DOSSIER_PIN" --output "$NEW_CUSTODY_RECEIPT"
python -m tools.issue160_cross_pr_acceptance_dossier replay \
  "${dossier_args[@]}" --manifest "$NEW_DOSSIER_MANIFEST" \
  --manifest-sha256 "$DOSSIER_PIN" --output "$NEW_REPLAY_RECEIPT"
```

Capture binds exact member byte lengths and SHA-256 values with metadata
preflight, not full native replay. Inspect verifies byte custody and
semantic pin associations only. Replay independently reproduces the
provider comparison and both native packages using the original Git
objects. Verify the replay receipt with the same arguments and its
independent `--report-sha256`. A changed JSON serialization may preserve
semantic meaning but changes the exact byte manifest. A resealed false
report is not a valid native observation. Aggregate byte limits apply
before replay; operator-managed secure storage and memory capacity are
required. Do not publish these artifacts to PRs or public CI.

## Verification and release boundaries

Focused synthetic regression:

```bash
python -m pytest -q \
  tests_unit/test_issue160_cross_pr_native_acceptance.py \
  tests_unit/test_issue160_cross_pr_provider_review.py \
  tests_unit/test_issue160_cross_pr_acceptance_dossier.py
```

The synthetic Git and CI archive fixtures demonstrate associations,
negative cases and reproducible software behavior only. They are not
actual GitHub attestation, hospital acceptance, independent physician
validation or real-world outcome evidence. Full exact integration CI,
source reconciliation, independent review and external governance remain
required. This layer does not close #160 or any dependency PR.
