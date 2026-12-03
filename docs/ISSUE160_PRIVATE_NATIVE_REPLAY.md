# Private native replay packages and exact CI export custody

These Stage A operator tools reuse the existing combined evidence assessor,
the canonical candidate history and the manual worklist. They simplify full
native replay of an exact candidate, not scientific qualification, actual
independent reproduction of GitHub runner execution, or approval of a release.

## 1. Collect exact attempt metadata

Obtain the exact CI identity from the independently retained CI plan. In a
private environment, collect the following REST responses twice:

- GET /repos/KAVentures/clinical-ai-eval/actions/runs/RUN/attempts/ATTEMPT
- GET /repos/KAVentures/clinical-ai-eval/actions/runs/RUN/attempts/ATTEMPT/jobs
  with per_page=100 and sequential page numbers.
- GET /repos/KAVentures/clinical-ai-eval/actions/runs/RUN/artifacts
  with per_page=100 and sequential page numbers.

The jobs endpoint must name the exact run attempt; the run-level artifact
endpoint can include other attempts. Native artifact identity and exact
attempt-specific names remain authoritative. Do not infer identity from names
or labels. Save the original requests and raw responses independently. Do
not save access tokens or HTTP authentication headers. Use exactly these
filenames for each pass:

- before-run.json, after-run.json
- before-jobs-001.json onward, after-jobs-001.json onward
- before-artifacts-001.json onward, after-artifacts-001.json onward

Include the short terminal page, or the terminal empty page when the count
is an exact multiple of 100. The native assessor currently supports at most
100 complete job records and at most 100 complete artifact records; an
oversized roster is refused rather than silently truncated. Every observed
step state, including additional non-required steps, is retained.

```sh
python -m tools.issue160_ci_provider_export assemble \
  --directory "$RAW_CI_DIR" --output "$CI_EXPORT_INPUT"

python -m tools.issue160_ci_provider_export assess \
  --ci-plan "$CI_PLAN" --ci-plan-sha256 "$CI_PLAN_PIN" \
  --input "$CI_EXPORT_INPUT" --input-sha256 "$CI_EXPORT_INPUT_PIN" \
  --output "$CI_EXPORT_REPORT"
```

Record the input pin before assessment and independently retain the resulting
report pin. The raw input contains provider metadata and may contain private
fields. The assessment emits only a bounded projection, preserving the
required identifiers, job and step states, and artifact metadata. The
normalized documents are available only when both projected snapshots agree
and expected artifact metadata is not refused by the native validators.
Missing jobs or artifacts may still be a valid incomplete observation.
Changed snapshots and expired or inconsistent expected artifact metadata
remain visible; no normalized inputs are emitted in those cases. A stable
snapshot is not proof of atomic or exhaustive collection. Replay using
verify with the same arguments plus the retained report and its digest.

## 2. Assemble an exact private replay package

Use a new private input directory with the following exact filenames:

| File | Meaning |
| --- | --- |
| checklist.json | Original master checklist |
| mapping.json | Original requirement map |
| spec.json | Original release capability specification |
| roster.json | Independently retained dependency roster |
| extension.json | Citation traceability extension |
| ci-plan.json | Citation CI evidence plan |
| combined-plan.json | Combined candidate evidence plan |
| run.json | Exact native workflow run export |
| jobs.json | Exact complete native jobs export |
| artifacts.json | Exact complete native artifacts export |
| original.zip | Original installed acceptance artifact bytes, if retained |
| citation.zip | Citation acceptance artifact bytes, if retained |
| payload.zip | Payload comparison artifact bytes, if retained |
| combined-observation.json | Previously retained native combined report, if available |
| ci-export-input.json | Optional two-pass raw CI input, paired with the next file |
| ci-export-observation.json | Optional independently retained CI export report |

Keep a separate JSON document with exactly these semantic pin fields:

```json
{
  "checklist_sha256": "<retained checklist pin>",
  "mapping_sha256": "<retained map pin>",
  "capability_spec_sha256": "<retained spec pin>",
  "dependency_roster_sha256": "<retained roster pin>",
  "extension_sha256": "<retained extension pin>",
  "citation_ci_plan_sha256": "<retained CI plan pin>",
  "combined_plan_sha256": "<retained combined plan pin>",
  "combined_observation_sha256": null,
  "ci_export_input_sha256": null,
  "ci_export_observation_sha256": null
}
```

Replace placeholder strings with actual independently retained 64-character
lowercase SHA-256 commitments. The combined observation pin is required when
the prior observation is included. Supply both CI export pins when the
optional provenance pair is included, otherwise keep both null. Do not
derive independent trust anchors from files received in an untrusted package.

```sh
python -m tools.issue160_private_combined_replay build \
  --directory "$INPUT_DIR" --semantic-pins "$PINS" \
  --confirm-private-custody --output "$PRIVATE_PACKAGE"
```

Alternatively omit run.json, jobs.json and artifacts.json and include both
CI provenance files. Use build-from-ci-export instead of build. This replays
the exact provenance receipt and derives the three normalized inputs in
memory; it does not overwrite or materialize them in the input directory.
Do not include an old combined observation unless it was generated with
those exact normalized native inputs.

The command prints the manifest digest followed by the full ZIP byte digest.
Retain both independently. The ZIP is deterministic for exact input bytes,
uses stored rather than compressed members, and is bounded by the package
and aggregate limits. Each member's exact byte digest and length are
committed separately from the native semantic pins. Supplied archives must
match the canonical provider artifact identity and digest. Missing archives
are not silently replaced or reported as successes.

**This package is not encrypted.** It may contain private code-derived
metadata, raw provider exports and research artifacts. Use approved private
storage and independently authorized recipients. Do not upload it as a
public artifact or paste its content in PR comments. Keep original input
provenance and independent semantic pins outside the package.

## 3. Replay the native assessor

Obtain a trusted complete local repository containing the exact immutable
base, head and tested checkout objects. Use trusted validation code and
runtime independently of the untrusted input package. Do not extract or
execute package members.

```sh
python -m tools.issue160_private_combined_replay replay \
  --repository "$TRUSTED_REPO" --package "$PRIVATE_PACKAGE" \
  --manifest-sha256 "$MANIFEST_PIN" --package-sha256 "$PACKAGE_PIN" \
  --confirm-private-custody --output "$REPLAY_RECEIPT"
```

The native combined assessor checks Git checkout identity, independently
pinned source scope, exact CI run and attempt, native receipts and package
payload evidence. If a previously retained combined observation is supplied,
the existing native verify command must reproduce it exactly. Otherwise a
new native observation is generated without claiming historical reproduction.
Optional CI export provenance is separately replayed. Verify the replay
receipt using verify with the same arguments, --report and --report-sha256.

Exit 0 means the supplied combined observation reports no integration
blockers; exit 3 means one or more reported blockers; exit 2 means invalid
or unavailable inputs. None of these statuses authorizes clinical deployment,
merging, supersession, or closing a requirement. Replaying a receipt is
distinct from repeating original clinical studies or independent execution
of the full CI matrix.

## 4. Replay a bounded native history

Unlike summary-only history, native replay history requires the private
input package and independently retained combined observation for every
historical snapshot. Use a private directory with exactly package-001.zip,
package-002.zip, and so on, up to 12 packages. Keep a separate scope object
(repository, repository_id, pr_number) and an ordered JSON array of records:

```json
[
  {
    "manifest_sha256": "<retained manifest pin>",
    "package_sha256": "<retained exact ZIP pin>",
    "combined_observation_sha256": "<retained native observation pin>"
  }
]
```

```sh
python -m tools.issue160_native_replay_history freeze \
  --scope "$SCOPE" --roster "$PACKAGE_ROSTER" \
  --confirm-private-custody --output "$HISTORY_PLAN"

python -m tools.issue160_native_replay_history capture \
  --repository "$TRUSTED_REPO" --plan "$HISTORY_PLAN" \
  --plan-sha256 "$HISTORY_PLAN_PIN" --packages "$PACKAGE_DIR" \
  --confirm-private-custody --output "$NATIVE_HISTORY"
```

All package byte commitments are checked before the first local Git replay
and checked again when each package is consumed. The canonical history
requires the same repository and PR throughout and checks workflow-attempt
ordering and identity. The native observations are then passed to the
existing summary history and worklist projection. Do not treat repeated
snapshots or workflow reruns as independent studies. The latest declared
observation alone determines reported completeness; prior green evidence
does not transfer, and a disappearing blocker is not independent proof of
resolution. The worklist remains advisory and unexecuted.

The native history plan and resulting receipt must be independently pinned.
Reproduce via verify with the same inputs and the retained report and pin.
Ordering is reviewer declared, not independently authenticated chronology.
Keep the source repository and packages private. No prior history is
rewritten or deleted by the tool.

### Extend a retained history without rewriting the prefix

Freeze a new plan whose roster starts with the exact previous package
records and then appends at least one new independently retained record.
Use the complete expanded numbered package directory. The old plan and
native history receipt must also be retained with independent pins.

```sh
python -m tools.issue160_native_replay_history extend \
  --repository "$TRUSTED_REPO" \
  --prior "$NATIVE_HISTORY" --prior-sha256 "$NATIVE_HISTORY_PIN" \
  --prior-plan "$HISTORY_PLAN" --prior-plan-sha256 "$HISTORY_PLAN_PIN" \
  --plan "$EXPANDED_PLAN" --plan-sha256 "$EXPANDED_PLAN_PIN" \
  --packages "$EXPANDED_PACKAGE_DIR" --confirm-private-custody \
  --output "$HISTORY_EXTENSION"
```

All expanded package byte commitments are checked before replaying the
prior history. The prior history must reproduce exactly; the expanded
history is separately recomputed. The new receipt commits both histories,
both plans and the exact native replay receipts for the preserved prefix.
Changing any earlier package bytes, manifest or observation pin is not an
append operation, even if a human considers the new observation equivalent.
Retain the original and make a separately reviewed corrected history
instead. Use verify-extension with the same arguments and the independently
retained extension report and pin. The extension status refers only to the
latest observation and never approves a deployment.

## 5. Associate exact dependency provider review with native replay

The native provider-review adapter combines the independently retained
private replay package and provider roster observation. Obtain the provider
plan, export and report using the existing source review instructions in
[ISSUE160_PROVIDER_ROSTER_AND_SOURCE_REVIEW.md](ISSUE160_PROVIDER_ROSTER_AND_SOURCE_REVIEW.md).
The native package must include the independently retained combined
observation, not merely a plan from which a new observation can be generated.

```sh
python -m tools.issue160_native_provider_review capture \
  --repository "$TRUSTED_REPO" --package "$PRIVATE_PACKAGE" \
  --manifest-sha256 "$MANIFEST_PIN" --package-sha256 "$PACKAGE_PIN" \
  --provider-plan "$PROVIDER_PLAN" --provider-plan-sha256 "$PROVIDER_PLAN_PIN" \
  --provider-observation "$PROVIDER_REPORT" --provider-observation-sha256 "$PROVIDER_REPORT_PIN" \
  --provider-export "$PROVIDER_EXPORT" --provider-export-sha256 "$PROVIDER_EXPORT_PIN" \
  --confirm-private-custody --output "$NATIVE_PROVIDER_REVIEW"
```

The provider inputs must match the exact tested checkout, frozen source
roster and independently retained export. The provider report reproduces
before local source review begins. The native package is then replayed,
and the exact source audit is derived from immutable Git objects and
compared to the digest committed by the original native combined report.
The canonical source-packet and integration-brief tools are invoked on
these inputs. Their newly derived commitments are not a second independent
trust anchor or evidence of review completion.

This adapter emits no private source text. It retains branch/path task
identifiers and metadata, which may themselves be private. Keep its output
under the same custody rules as the input package. It reports native and
provider blockers with separate origins, including new open PRs, changed
heads and missing native evidence. It does not declare that a source
proposal is semantically preserved, or that a historical provider listing
is the live roster. Replay via verify using the same inputs and the
independently retained report pin.

## 6. Associate independent selected local installed-byte replay

The optional independent local release replay requires two separately
approved, stopped local installations and their exact retained wheelhouses.
Use the canonical offline release and wheelhouse custody tools to establish
the independently retained release IDs. Do not prepare replacement wheels
from newly resolved dependencies and call them the historical release.
The repository, both wheelhouses and both installed roots must be distinct
and nonoverlapping. The tool does not start or import candidate code.

```sh
python -m tools.issue160_native_local_release_replay capture \
  --repository "$TRUSTED_REPO" \
  --core-bundle "$CORE_WHEELHOUSE" --core-installed "$CORE_STOPPED_INSTALL" \
  --signing-bundle "$SIGNING_WHEELHOUSE" --signing-installed "$SIGNING_STOPPED_INSTALL" \
  --package "$PRIVATE_PACKAGE" --manifest-sha256 "$MANIFEST_PIN" \
  --package-sha256 "$PACKAGE_PIN" --confirm-private-custody \
  --confirm-stopped-installations --output "$LOCAL_REPLAY_RECEIPT"
```

This first reproduces the retained combined report using the native private
package. It derives the original release subassessment from the same
inputs and verifies its digest against the combined report, then invokes
the existing independent local release replay. The legacy subassessment
digest is derived, not a second independently retained trust anchor.

The result retains both native and local blockers with their separate
origins. Local selected payload agreement cannot substitute for missing
citation evidence, incomplete source preservation or absent historical
payload receipts. Native limitations on bytecode, installer metadata,
bootstrap roots, non-site scheme content and startup hooks remain
unchanged. Stopped installations are operator-confirmed, not independently
proven quiescent. No full runtime integrity or clinical validation claim
is made. Output is written outside all five reviewed roots. Use verify
with the same inputs and the independently retained receipt and pin.

## 7. Regression checks

```sh
python -m pytest -q \
  tests_unit/test_issue160_ci_provider_export.py \
  tests_unit/test_issue160_private_combined_replay.py \
  tests_unit/test_issue160_native_replay_history.py \
  tests_unit/test_issue160_native_local_release_replay.py \
  tests_unit/test_issue160_native_provider_review.py
```

The tests use synthetic local Git graphs, native synthetic receipts and
provider exports. They cover exact archive and input identity, private
custody, missing and altered evidence, cross-attempt isolation, bounded
pagination, non-required job failures, full native replay and history.
They are not a clinical validation or a replacement for full integration CI.
