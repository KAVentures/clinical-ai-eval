# Issue 160: bootstrap the exact candidate before evidence collection

This workflow closes the operational gap preceding the private provider
collector. It does not replace the canonical source audit, native CI
assessment or independent review. The operator first commits the candidate
and all explicitly declared dependency boundaries. Only then may provider
metadata populate the proposed native roster. The operator, not the
software, determines scope and reviews the resulting proposal.

## 1. Prepare independent scope commitments

The bootstrap specification contains the exact CI identity, workflow ID,
candidate head ref, the explicitly chosen source commit mode, a scope
note and every declared dependency's PR number and immutable base/head
refs and commits. The canonical core CI identity requires repository ID,
PR number, base, head, checkout and checkout tree hashes, run ID and
run attempt. Obtain these independently. Do not select the latest run or
substitute a newer commit. A later PR may be relevant to the overall
issue but does not automatically belong to this candidate.

Example structure (replace every illustrative identifier with independently
obtained actual values):

```json
{
  "schema": "issue160-candidate-bootstrap-spec/1",
  "identity": {
    "repository": "KAVentures/clinical-ai-eval",
    "repository_id": 13,
    "pr_number": 180,
    "base_sha": "REPLACE_WITH_EXACT_BASE_SHA",
    "head_sha": "REPLACE_WITH_EXACT_HEAD_SHA",
    "checkout_sha": "REPLACE_WITH_EXACT_CHECKOUT_SHA",
    "checkout_tree_sha": "REPLACE_WITH_EXACT_CHECKOUT_TREE_SHA",
    "run_id": 51,
    "run_attempt": 1
  },
  "workflow_id": 42,
  "candidate_head_ref": "integration/example-candidate",
  "source_commit_mode": "checkout",
  "scope_note": "Explicit reviewer-declared scope; independent review remains required.",
  "dependencies": [
    {
      "number": 170,
      "base_ref": "main",
      "base_sha": "REPLACE_WITH_EXACT_DEPENDENCY_BASE",
      "head_ref": "integration/example-dependency",
      "head_sha": "REPLACE_WITH_EXACT_DEPENDENCY_HEAD"
    }
  ]
}
```

Include the complete explicitly declared dependency scope. The source
mode `checkout` uses the exact tested merge checkout. The mode `head`
is permitted only when local binding proves that its complete tree equals
the tested checkout. The selected mode is frozen; no automatic fallback
silently replaces it.

```bash
python -m tools.issue160_candidate_bootstrap freeze \
  --spec "$PRIVATE_SPEC" --confirm-private-custody \
  --output "$NEW_BOOTSTRAP_PLAN"
```

Independently retain the printed plan digest. Freeze does not access
GitHub or establish source identity, completeness or review approval.

## 2. Acquire the original provider metadata

With an approved authenticated read-only `gh` environment, run:

```bash
python -m tools.issue160_bootstrap_provider_acquisition collect \
  --plan "$NEW_BOOTSTRAP_PLAN" --plan-sha256 "$BOOTSTRAP_PIN" \
  --directory "$NEW_BOOTSTRAP_ACQUISITION" \
  --confirm-private-custody --confirm-network-get
```

The collector uses the same fixed endpoint allowlist, bounded GET
transport and deterministic request sequence as the native acquisition
tool. It checks the exact pinned attempt's CI metadata before and after
the provider scope collection, checks the exact provider merge object's
parent order and tree, and retains both open PR listings and exact
details for observed and declared subjects. It does not download any
acceptance archives or require release IDs at this stage.

A discrepancy in the main ref, candidate or declared dependency
prevents an exact roster proposal. A moved or missing declaration remains
a blocker, not a new selected head. Provider metadata disagreement
is retained without replacing the original independent commitments.
Unclassified PRs remain explicit independent scope obligations, even if
every declared boundary is exact. A proposed roster with unclassified
PRs is not an approval to proceed with a merge.

The fixed derived outputs are `provider-export.json` and
`bootstrap-observation.json`. All original private REST response bytes
are retained alongside the manifest `bootstrap-acquisition.json`.
Raw responses may include unrelated PR prose and runner metadata.
Protect the complete directory and retain its independently printed
manifest pin; do not upload these files to public CI or attach them to a
PR. No credentials, stderr or request headers are collected by the tool.

For offline inspection:

```bash
python -m tools.issue160_bootstrap_provider_acquisition inspect \
  --plan "$NEW_BOOTSTRAP_PLAN" --plan-sha256 "$BOOTSTRAP_PIN" \
  --directory "$BOOTSTRAP_ACQUISITION" --manifest-sha256 "$ACQUISITION_PIN" \
  --confirm-private-custody --output "$NEW_ACQUISITION_INSPECTION"
```

The retained request sequence, response bytes, derived documents and
manifest must reproduce without network access. This does not
independently authenticate the historical provider responses.

If original provider exports were collected independently using the
existing raw roster export workflow, use
`issue160_candidate_bootstrap capture` instead, supplying the exact
plan and independent provider export pin. This alternative does not
establish original request custody.

## 3. Bind the exact local Git checkout and publish native inputs

The local Git repository must already contain all exact original
objects. The bootstrap binding checks the proposed checkout's ordered
parents and tree, complete head and checkout trees, and independently
replays every declared dependency's native source audit. It refuses an
incorrect head-mode source tree. No checkout, fetch or execution occurs.
The source audit retains exact path-level comparisons; they do not
establish semantic equivalence or source preservation approval.

For a separate local binding receipt:

```bash
python -m tools.issue160_bootstrap_provider_acquisition bind \
  --plan "$NEW_BOOTSTRAP_PLAN" --plan-sha256 "$BOOTSTRAP_PIN" \
  --directory "$BOOTSTRAP_ACQUISITION" --manifest-sha256 "$ACQUISITION_PIN" \
  --repository "$LOCAL_REPOSITORY" --confirm-private-custody \
  --output "$NEW_LOCAL_BINDING"
```

To directly produce the fixed-roster private input handoff:

```bash
handoff_args=(
  --repository "$LOCAL_REPOSITORY"
  --acquisition "$BOOTSTRAP_ACQUISITION"
  --acquisition-sha256 "$ACQUISITION_PIN"
  --plan "$NEW_BOOTSTRAP_PLAN" --plan-sha256 "$BOOTSTRAP_PIN"
  --confirm-private-custody
)
python -m tools.issue160_bootstrap_handoff prepare \
  "${handoff_args[@]}" --directory "$NEW_PRIVATE_HANDOFF"
```

The handoff independently reproduces the original acquisition and local
binding. It retains the following exact documents:

| Member | Role |
| --- | --- |
| core-ci-plan.json | Canonical core CI plan |
| source-roster.json | Proposed canonical native source roster |
| source-audit.json | Exact local source observation |
| provider-plan.json | Canonical provider scope plan |
| provider-export.json | Original minimized provider export |
| provider-observation.json | Reproduced provider observation |
| bootstrap-binding.json | Local Git and source audit binding |
| handoff.json | Manifest and independent semantic commitments |

The output directory must be new, outside the trusted source repository
and original acquisition. Publication is exclusive, with the manifest
last. Retain the printed handoff pin separately. Review the provider
scope blockers, source observations and unresolved dependencies before
using the proposed inputs. No actual source or provider review is
performed by the export.

```bash
python -m tools.issue160_bootstrap_handoff verify \
  "${handoff_args[@]}" --directory "$PRIVATE_HANDOFF" \
  --manifest-sha256 "$HANDOFF_PIN" --output "$NEW_HANDOFF_REPLAY"
```

Verification replays the original acquisition and exact local Git
objects, and compares every retained byte. It does not rerun CI.

## 4. Continue with native evidence collection

The handoff's `core-ci-plan.json` and `source-roster.json`, with their
separately retained pins, are inputs to the existing
[private provider collection and native package assembly](ISSUE160_PRIVATE_PROVIDER_COLLECTION.md).
Collect again after the full required run completes, using the same
exact attempt. The original acquisition is not a substitute for
the native collector's later snapshots or downloaded original archives.
If the candidate changes, use a new independently frozen identity.

The independent citation CI plan still requires exact approved release
IDs. They are not inferred from an artifact name, provider conclusion,
prior release or the bootstrap metadata. The existing native assessment
and package assembly remain responsible for exact archive verification,
source and capability association and supplemental test evidence.

## Qualification boundary

Focused regression tests exercise synthetic real Git graphs, explicit
dependency scope, provider metadata discrepancies, exact candidate
identity, missing detail, unclassified open PRs, head-versus-checkout
tree differences, private custody and deterministic offline handoff.
They never use live credentials or download original private evidence.
Actual provider acquisition requires separately approved live access and
independent operator review. No clinical evaluation score, release
approval or independent physician validation is claimed. The locked
physician study and all existing scientific, security, institutional
and release gates remain unchanged.
