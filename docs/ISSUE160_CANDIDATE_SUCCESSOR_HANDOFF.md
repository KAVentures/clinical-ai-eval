# Issue 160: cross-PR candidate successor handoff

The Stage A integration successor must independently satisfy its own
exact source, CI, archive and review obligations. The existing
same-PR continuity adapter intentionally refuses reports for different
PR numbers. Do not weaken that boundary or reuse an earlier successful
assessment as evidence that another PR passed.

This workflow adds explicit cross-PR designation, runner-archive-based
CI plan preparation, exact native source comparison, a manual worklist
and an optional private review kit. It does not merge or close either
candidate, adopt a new dependency roster, or authorize release.

## 1. Retain the expected scope and original CI exports

For each candidate independently retain the explicit expected scope:

- repository and repository_id;
- pr_number, head_sha and base_sha;
- run_id, run_attempt and workflow_id.

The scope excludes a checkout SHA. The current provider merge preview
can change, and is not by itself evidence of the original runner
checkout. Independently retain the exact attempt-specific run, jobs,
and artifacts REST exports and their canonical JSON digests using
the existing gate.digest function. Preserve raw request provenance
separately. Complete job and artifact pagination is required by the
canonical CI assessor; do not treat a partial export as exhaustive.

Obtain the original installed acceptance ZIP for that exact run and
attempt. Independently retain its byte SHA-256, which must also match
the provider artifact digest. Never rename an unrelated archive to
satisfy an expected filename.

Prepare a frozen operator scope:

```bash
python -m tools.issue160_runner_plan_preparation freeze \
  --repository "$REPOSITORY" --scope "$EXPECTED_SCOPE" \
  --run-sha256 "$RUN_PIN" --jobs-sha256 "$JOBS_PIN" \
  --artifacts-sha256 "$ARTIFACTS_PIN" --archive-sha256 "$ZIP_PIN" \
  --confirm-private-custody --output "$NEW_SCOPE"
```

If the archive is unavailable, omit its pin and do not supply a ZIP.
This produces a frozen observation of missing custody, not a proposed
plan. A later archive or changed provider snapshot requires new
independent pins and a new preparation scope.

```bash
python -m tools.issue160_runner_plan_preparation capture \
  --repository "$REPOSITORY" \
  --preparation-scope "$FROZEN_SCOPE" \
  --preparation-scope-sha256 "$SCOPE_PIN" \
  --run "$RETAINED_RUN" --jobs "$RETAINED_JOBS" \
  --artifacts "$RETAINED_ARTIFACTS" --archive "$RETAINED_ZIP" \
  --confirm-private-custody --output "$NEW_PREPARATION"
```

The existing canonical archive parser and CI assessor reproduce the
installed manifest and its stage receipts. The retained manifest
identity must match the operator's scope; its ordered merge parents
and tree are checked using local Git objects. This requires the
actual synthetic merge object and both parent objects in the native
repository. Provider exports and archives still require independent
authentication. The produced plan is a review candidate, not an
independently approved plan or proof that the full suite passed.

Use verify or export-candidate with the same original inputs,
--report and --report-sha256, and a new private output path. The
exported CI plan retains the existing canonical plan schema and
can be reviewed and pinned independently. No plan is exported when
the installed runner archive is missing.

## 2. Freeze the successor designation and compare native trees

After separately reviewing the two proposed CI plans, freeze the
explicit successor relation:

```bash
common=(
  --repository "$REPOSITORY"
  --previous-ci-plan "$PREVIOUS_PLAN"
  --previous-ci-plan-sha256 "$PREVIOUS_PIN"
  --successor-ci-plan "$SUCCESSOR_PLAN"
  --successor-ci-plan-sha256 "$SUCCESSOR_PIN"
  --confirm-private-custody
)
python -m tools.issue160_candidate_successor_handoff freeze \
  "${common[@]}" --output "$NEW_HANDOFF"
```

The plans must designate distinct PRs and workflow runs in the same
repository and workflow. The native source comparison requires the
previous head and base to be ancestors of the successor head and
base respectively (equality is allowed). The two synthetic merge
commits do not need to be ancestors of one another.

```bash
common+=(--handoff-plan "$HANDOFF" --handoff-plan-sha256 "$HANDOFF_PIN")
python -m tools.issue160_candidate_successor_handoff source \
  "${common[@]}" --output "$NEW_SOURCE"
```

The source receipt records the exact six flat Git trees (previous
and successor base, head, checkout), with complete tree commitments.
Every changed path and every head/checkout discrepancy is retained,
including unchanged persistent discrepancies and checkout-only
changes not visible in head or base changes. Blob IDs, type, and
mode are compared; rename intent, merge correctness and behavior
equivalence are not inferred. All source review obligations remain
open. Use verify-source with --source and --source-sha256 to replay.

## 3. Compare separately assessed CI and source observations

Use the original combined candidate evidence engine to assess each
candidate against its own source roster, CI plan and native archive
inputs. Retain independent combined assessment pins. A missing
assessment must remain missing; it is not an empty blocker roster.

```bash
common+=(--source "$SOURCE" --source-sha256 "$SOURCE_PIN")
python -m tools.issue160_candidate_successor_handoff observe \
  "${common[@]}" \
  --previous-assessment "$OLD_ASSESSMENT" \
  --previous-assessment-sha256 "$OLD_ASSESSMENT_PIN" \
  --successor-assessment "$NEW_ASSESSMENT" \
  --successor-assessment-sha256 "$NEW_ASSESSMENT_PIN" \
  --output "$NEW_OBSERVATION"
```

Either assessment and its matching pin may be omitted as a pair.
A supplied assessment must match the frozen PR, run, attempt and
checkout exactly. A disappearing historical blocker is not a
resolution; an older successful job is not current evidence.
Use verify-observation with --observation and its independent pin.

The companion issue160_candidate_successor_worklist tool takes the
same source and assessment inputs plus --observation and
--observation-sha256. The capture action generates exact source-row
linked tasks, uses the existing canonical blocker classification
for current blockers, and includes independent review obligations.
Missing successor assessment produces a collection task and null
current blocker denominator. The verify and csv actions require
the worklist and its independent pin. The CSV is a formula-safe
navigation aid, not a substitute for the canonical JSON.

## 4. Optional runner-bound private review kit

The kit composes both independently retained runner preparations and
all original inputs. Each private original directory must have the
exact roster preparation.json, scope.json (the frozen preparation
scope), run.json, jobs.json, artifacts.json, installed.zip. Both
original archives must be available to produce the kit.

```bash
kit_args=(
  --repository "$REPOSITORY" --directory "$NEW_KIT"
  --previous-originals "$OLD_ORIGINALS"
  --previous-preparation-sha256 "$OLD_PREPARATION_PIN"
  --previous-scope-sha256 "$OLD_SCOPE_PIN"
  --successor-originals "$NEW_ORIGINALS"
  --successor-preparation-sha256 "$NEW_PREPARATION_PIN"
  --successor-scope-sha256 "$NEW_SCOPE_PIN"
  --confirm-private-custody
)
python -m tools.issue160_runner_bound_successor_kit publish "${kit_args[@]}"
```

The optional previous/successor assessment and pin flags are the
same as in the observation command. The new directory retains both
proposed CI plans, handoff-plan.json, source.json, observation.json,
worklist.json and worklist.csv. The successor-manifest.json is
published last and commits to every exact member's bytes. Original
provider exports and ZIP archives are not copied. The kit is not
encrypted; do not distribute its private contents without approval.

The verify action takes the same original inputs, --manifest-sha256
and --output for a new receipt outside all protected input roots.
It replays the native source and runner preparations and reproduces
every member byte. Verification of a kit with unavailable successor
assessment does not establish integration success.

## Actual integration checkpoint: 3 December 2026

At the observed checkpoint, the two open drafts target the same
main commit ddeef492d45fbdde9c625ad803105db2854bedf5:

| Candidate | Head | Run / attempt | Wheel runner checkout |
| --- | --- | --- | --- |
| #168 | fe23ef5892b2886feb5cd1a2b347cacb7015e592 | 47110204251 / 1 | 11673ac93836daa7529ff56e03c25405b5d6507b |
| #170 | 7d79b541b9ee9dad39aad1e217ddf6df4e680218 | 47164392125 / 1 | 2e98589892b9f58fe9b87c839a5b42027f30d549 |

The checkout values were observed in the original wheel job checkout
logs, and the provider merge objects reported the expected ordered
parents. The previous run was six of seven successful jobs; the
successor was four of seven successful jobs, with the three full
Python suites still running. These are historical provider/log
observations, not independently retained original runner manifests
or native replay results. No completed handoff receipt is claimed
for the real PRs. Retain original exports and archives and run the
workflow above before independent review. Neither candidate is
authorized to merge by this checkpoint.
