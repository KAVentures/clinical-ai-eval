# Issue 160: private provider collection and native package assembly

## Purpose and exact scope

The existing Stage A tools can independently replay native Git objects,
canonical source and capability mapping, retained CI metadata and original
acceptance archives. Preparing the many exact input documents manually has
been an operational bottleneck. This workflow adds an explicitly authorized,
read-only collection step and a separate offline assembly step. It does not
replace the established native verifiers or introduce a new clinical evaluator.

A fresh main-target consolidation candidate must have its own evidence.
Do not transfer a prior PR's successful CI, receipts, review or approval.
The collection is not a PR merge, test rerun or deployment operation.

The operator needs a trusted local Git checkout, approved read-only GitHub
credentials, an authenticated trusted `gh` executable, independently pinned
source and CI plans, and restricted private storage. The offline assembly
does not require GitHub access. It never fetches missing Git objects or
executes candidate code. Use a reviewed toolchain and a trusted repository.
Neither the collector nor its output directory is a sandbox or encrypted
storage. Never copy credentials into any input document.

## 1. Retain the exact source and CI identity

Use the source roster and core CI plan contracts already defined by
`issue160_dependency_branch_audit` and `issue160_ci_evidence`. Obtain
all identifiers independently from the actual candidate, exact main
base, merge checkout commit and tree, workflow ID, run ID and attempt.
Do not guess them or use a workflow's latest attempt in place of its
original declared attempt. Do not mix archive names or bytes across
attempts.

The core plan can be retained before the core and signing release IDs
are available. The independently retained citation CI plan, including
both exact release IDs, is required later for assembly. A green check
does not supply these identifiers.

## 2. Collect private original evidence

```bash
python -m tools.issue160_private_provider_collection collect \
  --ci-plan "$CORE_CI_PLAN" --ci-plan-sha256 "$CORE_CI_PLAN_PIN" \
  --roster "$FROZEN_SOURCE_ROSTER" --roster-sha256 "$SOURCE_ROSTER_PIN" \
  --directory "$NEW_PRIVATE_COLLECTION" \
  --confirm-private-custody --confirm-network-get --download-artifacts
```

Without `--download-artifacts`, only metadata is collected. The tool
builds the exact fixed GET endpoints for the pinned repository and CI
attempt. It requests a before CI snapshot, the independently declared
merge object's metadata, two bounded open-PR listing walks and exact PR
details for the union of observed and declared subjects, then an after CI
snapshot. CI jobs use the attempt-specific jobs endpoint, not the latest
run job list. Artifacts are run-scoped, so names, exact run identity,
expiry and digest are validated using the existing native validators.
Pagination continues through an explicit terminal short page; duplicate
records and inconsistent totals are refused. A change across snapshots
remains visible rather than being silently normalized.

The six expected artifact roles are:

| Role | Retained name |
| --- | --- |
| Installed acceptance | original.zip |
| Citation acceptance | citation.zip |
| Payload comparison | payload.zip |
| Python 3.9 minimized tests | pytest-3.9.zip |
| Python 3.11 minimized tests | pytest-3.11.zip |
| Python 3.12 minimized tests | pytest-3.12.zip |

Only exact matching metadata observed in both snapshots is eligible for
download. The downloaded original bytes must match the provider SHA-256.
Missing, expired, malformed or changed metadata remains explicit.
There is no silent substitution of another attempt or similarly named
artifact. The collector does not extract or semantically validate ZIP
members; native verifiers do this later. A failed GET, digest mismatch,
timeout, malformed response or exceeded budget aborts the collection.
No complete manifest is published on failure. Retry with a fresh
destination, rather than modifying retained evidence.

The tool uses one trusted local `gh api --method GET` process per
request. The endpoint forms are allowlisted; no shell, user-supplied
endpoint or mutation method is used. It suppresses diagnostic output
and prompts, retains neither request headers nor stderr, and applies
per-request timeout, response size, aggregate size and request count
budgets. The caller must separately ensure the approved credential,
network environment and executable are trustworthy. This is not a
network sandbox or independent provider authentication.

Raw REST response bytes are retained. They may include unrelated PR
prose, runner metadata, and other private repository information.
The minimized provider export drops fields unnecessary to the
canonical roster verifier, but the original bytes do not. Keep the
whole directory restricted; do not attach it to a PR, publish it
through CI, upload it to another service or disclose it without
separate authorization. No artifact or credential is automatically
uploaded.

## 3. Independently retain the collection pin and inspect offline

The manifest `collection.json` is published last, following exclusive
file publication and readback. Its SHA-256 pin is printed. Retain it
independently of the directory.

```bash
python -m tools.issue160_private_provider_collection inspect \
  --ci-plan "$CORE_CI_PLAN" --ci-plan-sha256 "$CORE_CI_PLAN_PIN" \
  --roster "$FROZEN_SOURCE_ROSTER" --roster-sha256 "$SOURCE_ROSTER_PIN" \
  --directory "$PRIVATE_COLLECTION" --manifest-sha256 "$COLLECTION_PIN" \
  --confirm-private-custody --output "$NEW_INSPECTION"
```

Inspection is offline, with no network fallback. The original request
sequence, response bytes, derived documents and archive digests must
reproduce exactly. Extra, missing, changed or linked members are
refused. These checks do not prove that the historical network requests
were actually performed or that the provider authenticated the content.
The collection retains the provider observation and raw CI export for
the existing canonical tools:

- `provider-plan.json`, `provider-export.json` and
  `provider-observation.json`;
- `ci-export-input.json`;
- original digest-matched ZIPs, where available;
- exact raw REST responses and the independent manifest.

Do not infer success from the presence of files. Read the reported
provider blockers, CI snapshot drift, required job states and expected
archive observations.

## 4. Assemble the existing native candidate and supplemental evidence

Once exact release IDs are independently retained in the citation CI plan,
use the existing baseline checklist, mapping, capability spec and canonical
extension. Their independent pins are required. The source roster and core
CI plan must match the collection exactly.

```bash
assembly_args=(
  --repository "$LOCAL_REPOSITORY"
  --collection "$PRIVATE_COLLECTION" --collection-sha256 "$COLLECTION_PIN"
  --ci-plan "$CORE_CI_PLAN" --ci-plan-sha256 "$CORE_CI_PLAN_PIN"
  --roster "$FROZEN_SOURCE_ROSTER" --roster-sha256 "$SOURCE_ROSTER_PIN"
  --citation-plan "$CITATION_CI_PLAN" --citation-plan-sha256 "$CITATION_CI_PLAN_PIN"
  --extension "$EXTENSION" --extension-sha256 "$EXTENSION_PIN"
  --checklist "$CHECKLIST" --checklist-sha256 "$CHECKLIST_PIN"
  --mapping "$MAPPING" --mapping-sha256 "$MAPPING_PIN"
  --spec "$CAPABILITY_SPEC" --spec-sha256 "$CAPABILITY_SPEC_PIN"
  --confirm-private-custody
)
python -m tools.issue160_native_collection_assembly prepare \
  "${assembly_args[@]}" --directory "$NEW_PRIVATE_ASSEMBLY"
```

This first replays the original collection against its independent pin,
then invokes the existing canonical CI provider export assessor.
Inconsistent metadata is refused; it cannot be normalized by choosing
the later snapshot. It freezes the combined plan using the independently
retained source and release commitments, performs the native source and
combined CI assessment, and constructs the canonical private native
package including the original CI export provenance and retained
combined observation. The package's capability matrix and supplemental
test observation are then independently reproduced using the existing
native verifiers.

A stable but incomplete observation can legitimately produce an
incomplete package, with native and supplemental blockers retained.
Missing archive bytes remain missing. This does not qualify or approve
the candidate. Malformed supplied archives are refused rather than
reclassified as absent. The output structure is directly compatible
with the canonical native and cross-PR test tools:

| Member | Role |
| --- | --- |
| native-package.zip | Canonical private combined replay package |
| package-manifest.json | Native package semantic and byte commitments |
| combined-plan.json | Exact combined plan |
| combined-observation.json | Reproduced combined observation |
| ci-export-observation.json | Canonical provider CI projection |
| supplemental/matrix.json | Native capability matrix |
| supplemental/observation.json | Supplemental minimized test observation |
| supplemental/archives/ | Original supplied minimized pytest ZIPs |
| assembly.json | Independently retainable assembly manifest |

The source/provider scope blocker labels, native CI blockers and
supplemental blockers remain separate. The package manifest and byte
pins, capability matrix and test observation pins are retained in the
assembly manifest. Its own pin is printed and must be retained
independently. The output directory must be new and outside protected
input locations. The tool does not overwrite or automatically remove a
partial directory.

Reproduce the exact assembly offline:

```bash
python -m tools.issue160_native_collection_assembly verify \
  "${assembly_args[@]}" --directory "$PRIVATE_ASSEMBLY" \
  --manifest-sha256 "$ASSEMBLY_PIN" --output "$NEW_REPLAY_RECEIPT"
```

This verifies exact retained bytes, the original private collection
and all canonical native inputs. It does not rerun tests, independently
authenticate provider or runner execution, resolve a dependency,
establish a clinical outcome or approve release.

## 5. Consolidation review

Use the resulting original package and exact provider documents with
[ISSUE160_STACK_CONSOLIDATION.md](ISSUE160_STACK_CONSOLIDATION.md) and
the existing cross-candidate review workflows. Keep every independently
pinned candidate and dependency review obligation visible. The locked
physician validation protocol is unchanged. Clinical qualification,
security review, scientific validation, institutional governance and
release authorization remain separate requirements.

The focused workflow uses synthetic real Git graphs and synthetic
provider/CI fixtures. It makes no live GitHub requests, uses no
credentials, and does not upload private evidence. The operational
collector itself must still be exercised in an approved live environment
before relying on it for actual acquisition.
