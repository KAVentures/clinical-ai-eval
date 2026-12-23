# Issue 160: frozen-stack consolidation into a fresh main-target candidate

This is Stage A source and evidence reconciliation, not deployment approval.
A long stack of integration drafts has accumulated while the expensive full
matrix runs. The stacked candidates exercise existing software tests but the
canonical native release evidence intentionally accepts main-target PRs
only. A fresh main-target candidate must therefore retain its own original
source audit, CI attempt, release evidence and provider scope.

## Observed stack boundary metadata

The following PR metadata was observed when preparing this consolidation
branch on 4 December 2026 Stockholm time. It is an operator snapshot, not
an independently authenticated provider export or evidence of merge approval.

| PR | Declared base | Frozen head |
| --- | --- | --- |
| #170 | `main` | `7d79b541b9ee9dad39aad1e217ddf6df4e680218` |
| #171 | #170 | `473528e6f1ad53fd4402f70d1fa026458371ebf3` |
| #172 | #171 | `c4fbc3d14a02adc3a9b914984802093ecc28871d` |
| #173 | #172 | `4c2eb27f5d7e1ce4846863c0b7d989e4f1360a34` |
| #174 | #173 | `356c409d544ed8ae43a171a0ef98a793575c0c9b` |
| #175 | #174 | `c88767f49d59a626093bca3100bebab0052d6101` |

The observed main base for #170 was
`ddeef492d45fbdde9c625ad803105db2854bedf5`.
Each observed subsequent base commit matched the preceding frozen head.
The earlier #168 main-target full matrix passed all seven jobs. At the
time of preparation, #175's focused Python 3.9/3.12 checks passed.
The original #170 Python 3.9 job was cancelled at approximately 74%
progress; the specific cancelled job was requested to rerun. That
request does not establish a successful test outcome or fresh native
receipt completeness. Do not mix archives from different workflow
attempts or use historical green checks to certify a distinct candidate.

This table is a starting point for independently obtaining and
retaining exact current provider metadata. Do not silently substitute
advanced heads, invent a checkout SHA, or assume branch labels remain
unchanged. All earlier protected candidates and dependencies remain
separate review obligations. No automatic closing or merging occurs.

## 1. Freeze the exact stack and proposed target

Use a trusted local repository with all original pinned Git objects.
The read-only tools never fetch missing objects, check out branches,
execute candidate code or perform a merge. Independently obtain the
target main base, proposed head and exact two-parent merge checkout
commit and tree IDs. If the merge preview is unavailable or the main
base moved, do not guess the missing values.

Prepare an exact JSON specification:

```json
{
  "schema": "issue160-stack-consolidation-spec/1",
  "repository": "KAVentures/clinical-ai-eval",
  "issue": 160,
  "stack": [
    {
      "pr_number": 170,
      "base_pr_number": null,
      "base_ref": "main",
      "head_ref": "integration/issue-160-local-rehearsal",
      "base_sha": "ddeef492d45fbdde9c625ad803105db2854bedf5",
      "head_sha": "7d79b541b9ee9dad39aad1e217ddf6df4e680218"
    },
    {
      "pr_number": 171,
      "base_pr_number": 170,
      "base_ref": "integration/issue-160-local-rehearsal",
      "head_ref": "integration/issue-160-cross-pr-source-handoff",
      "base_sha": "7d79b541b9ee9dad39aad1e217ddf6df4e680218",
      "head_sha": "473528e6f1ad53fd4402f70d1fa026458371ebf3"
    }
  ],
  "target": {
    "pr_number": 999,
    "base_ref": "main",
    "head_ref": "integration/example-target",
    "base_sha": "REPLACE_WITH_EXACT_CURRENT_MAIN_SHA",
    "head_sha": "REPLACE_WITH_EXACT_TARGET_HEAD_SHA",
    "checkout_sha": "REPLACE_WITH_EXACT_MERGE_CHECKOUT_SHA",
    "checkout_tree_sha": "REPLACE_WITH_EXACT_MERGE_TREE_SHA"
  }
}
```

This is an illustrative two-boundary example. Include the complete
independently retained stack in order, and replace the illustrative
target number, ref and all target commits with actual values. No
placeholder is accepted by the verifier. Each subsequent base ref,
base PR number and base commit must exactly match the previous boundary.
The target must be a distinct main-target candidate.

```bash
python -m tools.issue160_stack_consolidation freeze \
  --spec "$PRIVATE_STACK_SPEC" --confirm-private-custody \
  --output "$NEW_STACK_PLAN"

python -m tools.issue160_stack_consolidation capture \
  --repository "$LOCAL_REPOSITORY" --plan "$NEW_STACK_PLAN" \
  --plan-sha256 "$STACK_PLAN_PIN" --confirm-private-custody \
  --output "$NEW_STACK_REPORT"
```

Retain each printed digest independently. Verify using action
`verify`, the same repository and plan, `--report "$NEW_STACK_REPORT"`,
`--report-sha256 "$STACK_REPORT_PIN"` and a fresh output destination.

The report distinguishes all intermediate stack deltas, changes
between original and current main, changes from frozen stack tip
to proposed head, and changes from head to exact merge checkout.
It validates forward ancestry at every boundary and the target
merge object's exact ordered parent and tree IDs. It retains a
unique path roster plus the separate count of transition references.

A path changed then returned to its original exact entry remains
a historical review subject. A net stack change differing from
the proposed merge tree is visible without assuming the difference
is a defect or an approved resolution. A distinct change in both
main and the stack is an explicit comparison, not a proof of
semantic conflict. Even identical final trees do not establish
review equivalence or justify carrying historical CI forward.

## 2. Bind the fresh native candidate package

Produce the original native package for the new main-target candidate
using the canonical combined evidence and private replay workflow
described in [ISSUE160_CROSS_PR_NATIVE_ACCEPTANCE.md](ISSUE160_CROSS_PR_NATIVE_ACCEPTANCE.md).
Retain its original archive and semantic pins separately.

```bash
binding_args=(
  --stack-plan "$NEW_STACK_PLAN" --stack-report "$NEW_STACK_REPORT"
  --package "$ORIGINAL_TARGET_PACKAGE" --confirm-private-custody
)
python -m tools.issue160_stack_native_binding freeze \
  "${binding_args[@]}" --stack-plan-sha256 "$STACK_PLAN_PIN" \
  --stack-report-sha256 "$STACK_REPORT_PIN" \
  --manifest-sha256 "$TARGET_MANIFEST_PIN" \
  --package-sha256 "$TARGET_PACKAGE_PIN" --output "$NEW_BINDING_PLAN"

python -m tools.issue160_stack_native_binding capture \
  "${binding_args[@]}" --repository "$LOCAL_REPOSITORY" \
  --plan "$NEW_BINDING_PLAN" --plan-sha256 "$BINDING_PLAN_PIN" \
  --output "$NEW_NATIVE_BINDING"
```

The plan checks the exact target PR number, base, head, checkout and
checkout tree against the retained package descriptor. Capture
independently replays the stack and fresh native source audit,
combined observation and release evidence. Each original stack PR's
declared base ref, base commit and head commit is reconciled against
the new target's independently pinned dependency roster. Additional
native dependencies remain visible; absence or drift of a frozen
stack PR is explicitly reported, not silently approved or excluded.
Current native blockers and exact-entry stack review obligations
remain separate. Verify with action `verify`, the same inputs and
plan, and independently pinned binding report.

## 3. Bind fresh provider scope

Retain the original canonical provider plan, observation and
two-pass provider export for this exact target and native roster.
Do not reuse the provider scope from an earlier PR. Use the existing
provider roster workflow to produce those documents.

```bash
python -m tools.issue160_stack_provider_binding freeze \
  --binding-plan-sha256 "$BINDING_PLAN_PIN" \
  --binding-report-sha256 "$NATIVE_BINDING_PIN" \
  --provider-plan-sha256 "$PROVIDER_PLAN_PIN" \
  --provider-report-sha256 "$PROVIDER_REPORT_PIN" \
  --provider-export-sha256 "$PROVIDER_EXPORT_PIN" \
  --confirm-private-custody --output "$NEW_PROVIDER_BINDING_PLAN"

provider_args=(
  --repository "$LOCAL_REPOSITORY"
  --binding-plan "$NEW_BINDING_PLAN" --binding-report "$NEW_NATIVE_BINDING"
  --stack-plan "$NEW_STACK_PLAN" --stack-report "$NEW_STACK_REPORT"
  --package "$ORIGINAL_TARGET_PACKAGE"
  --provider-plan "$ORIGINAL_PROVIDER_PLAN"
  --provider-report "$ORIGINAL_PROVIDER_REPORT"
  --provider-export "$ORIGINAL_PROVIDER_EXPORT"
  --plan "$NEW_PROVIDER_BINDING_PLAN"
  --plan-sha256 "$PROVIDER_BINDING_PLAN_PIN" --confirm-private-custody
)
python -m tools.issue160_stack_provider_binding capture \
  "${provider_args[@]}" --output "$NEW_PROVIDER_BINDING"
```

The original provider observation must reproduce against the exact
native target identity and roster. The report distinguishes provider
role (declared dependency, unclassified open or not observed) from
metadata comparison to the independently frozen original stack
boundary. An exact unclassified PR does not repair an omitted native
declaration. Missing detail remains distinct from absent provider
scope; a newer provider head is not substituted into the frozen
source audit. Native, stack-source, scope and provider blockers remain
separate review obligations. Use action `verify` and independently
retained report pin to replay all original inputs.

## 4. Review boundary and qualification

All tools preserve existing canonical evidence contracts. The new
focused CI uses real synthetic Git objects and original synthetic
native packages to test path accounting, ancestry, stale/changed
provider metadata, missing scope and evidence, tampering, and
exclusive private output. These are engineering tests only.

A new main-target draft requires its own full CI attempt, native
source audit, installed/release and minimized pytest receipts, exact
provider scope, independent source/security review, and all applicable
scientific and clinical gates. Partial attempts, local branch
ancestry and green stacked checks do not replace them. The master
epic remains open. Do not close old PRs merely because a new branch
contains their heads. The locked physician validation protocol
remains unchanged. Store original and derived evidence in approved
restricted private storage; the tools do not encrypt or authorize
disclosure.
