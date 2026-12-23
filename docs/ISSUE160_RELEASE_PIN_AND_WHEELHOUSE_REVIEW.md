# Issue 160: reconcile independent release pins and review original wheelhouse bytes

The candidate bootstrap and private provider collector retain exact source and
attempt metadata and original acceptance archives. Native assembly additionally
requires the exact core and signing release IDs. A claim inside a CI receipt is
not an independent approval of that release.

This workflow separates three operations:

1. Observe all native receipt release claims from the independently pinned
   collection, without approving a release.
2. Compare those claims with separately obtained, independently retained
   operator pins. If all claims are present, consistent and match, export
   the existing canonical citation CI plan.
3. Independently inspect the approved original wheelhouse bytes and their
   correspondence to the exact native package and local source, without
   requiring an installation.

These tools do not replace the canonical combined evidence or installed
runtime replay. The actual historical provider and runner authenticity,
scientific evidence and governance remain separate.

## 1. Observe original receipt claims

Complete the exact candidate bootstrap and acquisition steps in
[ISSUE160_CANDIDATE_BOOTSTRAP.md](ISSUE160_CANDIDATE_BOOTSTRAP.md)
and [ISSUE160_PRIVATE_PROVIDER_COLLECTION.md](ISSUE160_PRIVATE_PROVIDER_COLLECTION.md).
Collect the original installed, citation and payload-comparison ZIP
bytes for the exact run attempt. Retain the collection pin independently.

```bash
observe_args=(
  --collection "$PRIVATE_COLLECTION" --collection-sha256 "$COLLECTION_PIN"
  --ci-plan "$CORE_CI_PLAN" --ci-plan-sha256 "$CORE_CI_PLAN_PIN"
  --roster "$FROZEN_SOURCE_ROSTER" --roster-sha256 "$SOURCE_ROSTER_PIN"
  --confirm-private-custody
)
python -m tools.issue160_release_pin_reconciliation observe \
  "${observe_args[@]}" --output "$NEW_RELEASE_OBSERVATION"
```

This replays the original retained provider collection offline. It checks
exact attempt metadata, archive digest associations and the native bounded
receipt validators. No ZIP member is extracted or executed. The observation
retains six separately named origins:

| Origin | Claimed release profile |
| --- | --- |
| Original installed acceptance | Signing |
| Citation acceptance | Core |
| Core application payload | Core |
| Core dependencies payload | Core |
| Signing application payload | Signing |
| Signing dependencies payload | Signing |

Every available receipt must match the exact tested checkout source
commit. The canonical original and citation custody manifests must
reproduce; every supplied application/dependency receipt must validate
against its own claimed release ID. This is a self-reported claim check,
not evidence of an independently approved ID. If an application and
dependency receipt claim the same ID, their existing paired consistency
validator is run. If they claim different IDs, the pair's conflict remains
explicit, with no arbitrary choice of a winner.

The observation records each origin's original archive digest, receipt
digest, claimed release ID, source commit and version if available.
Absence is retained distinctly from conflicting or consistent evidence.
The profile states are:

- `consistent_complete`: every expected origin is present and all claim
  the same release ID;
- `consistent_incomplete`: a strict nonempty subset of origins is
  available and agrees;
- `conflicting`: multiple distinct release IDs occur in one profile;
- `not_observed`: no origin for that profile is available.

A shared ID across the two profiles, differing installed/citation versions
or differing CI snapshots is an additional identity blocker. A malformed
supplied archive is refused; it is not silently treated as missing.
Pending or failed native execution and provider-scope blockers remain
separate. Identical release claims never convert those blockers to success.

Retain the printed observation pin independently. Use
`verify-observation` with the same observation inputs,
`--observation "$NEW_RELEASE_OBSERVATION"`,
`--observation-sha256 "$RELEASE_OBSERVATION_PIN"` and a fresh output
path to reproduce it without network access.

## 2. Compare independently retained release pins

The operator must separately obtain and approve the two exact release
IDs under the institution's release control process, for example from
independently retained approved release manifests. Do not copy the
observed claims into the independent approval fields solely to make
the comparison pass. A matching observed hash does not authenticate
the release manifest or the operator.

```bash
python -m tools.issue160_release_pin_reconciliation freeze \
  --collection-sha256 "$COLLECTION_PIN" \
  --observation-sha256 "$RELEASE_OBSERVATION_PIN" \
  --ci-plan-sha256 "$CORE_CI_PLAN_PIN" --roster-sha256 "$SOURCE_ROSTER_PIN" \
  --core-release-id "$INDEPENDENT_CORE_RELEASE_ID" \
  --signing-release-id "$INDEPENDENT_SIGNING_RELEASE_ID" \
  --confirm-private-custody --output "$NEW_RELEASE_PIN_PLAN"
```

The plan explicitly commits independent operator inputs; no default,
inferred release ID or previous-candidate substitution is supported.

```bash
reconcile_args=(
  --collection "$PRIVATE_COLLECTION"
  --ci-plan "$CORE_CI_PLAN" --roster "$FROZEN_SOURCE_ROSTER"
  --observation "$NEW_RELEASE_OBSERVATION"
  --plan "$NEW_RELEASE_PIN_PLAN" --plan-sha256 "$RELEASE_PIN_PLAN_PIN"
  --confirm-private-custody
)
python -m tools.issue160_release_pin_reconciliation reconcile \
  "${reconcile_args[@]}" --output "$NEW_RELEASE_RECONCILIATION"
```

Reconciliation independently replays the original retained collection
and observed claims. Every observed claim that differs from its
independently supplied profile pin is retained with its exact origin.
A canonical citation CI plan is available only if the release identity
reconciliation has no blockers. The tool then calls the original
canonical citation and combined release assessors with the independent
pins and exact archives. Those assessors' actual execution and payload
blockers remain visible, even if a citation plan can be constructed.

A plan is an input to the native verifier, not a release approval.
If claims are incomplete or inconsistent, independently approved pins
can still be used with the existing canonical incomplete-observation
workflow; this conservative reconciliation tool does not export a
citation plan from incomplete identity evidence.

For exact offline plan export:

```bash
python -m tools.issue160_release_pin_reconciliation export-plan \
  "${reconcile_args[@]}" --report "$NEW_RELEASE_RECONCILIATION" \
  --report-sha256 "$RELEASE_RECONCILIATION_PIN" \
  --output "$NEW_CITATION_CI_PLAN"
```

The export independently reproduces the original report and prints the
canonical citation plan pin. It refuses to generate a plan when any
release-identity blocker remains. Use the resulting plan and separately
retained pin with the existing native collection assembly. No native
assessor is replaced or bypassed.

## 3. Independently review original approved wheelhouse bytes

When original approved core and signing wheelhouse directories are
available, a separate local review can re-observe their bytes and
source mapping before any installation. The existing independent
installed-runtime replay requires stopped approved installations;
this wheelhouse-only companion deliberately does not.

Use an approved trusted review interpreter compatible with the original
release target. The canonical offline release verifier checks the
manifest target against that interpreter. Cross-platform or different
Python review is not silently treated as equivalent.

Each wheelhouse, the source repository and the private output must be
distinct, nonoverlapping review roots. Original wheelhouses contain
the approved release manifest and exact original wheels, not installed
site-packages or arbitrary extra files. Use independently retained
release pins, the exact native package manifest pin and the exact
native package byte pin.

```bash
python -m tools.issue160_native_wheelhouse_review freeze \
  --native-manifest-sha256 "$NATIVE_MANIFEST_PIN" \
  --native-package-sha256 "$NATIVE_PACKAGE_PIN" \
  --core-release-id "$INDEPENDENT_CORE_RELEASE_ID" \
  --signing-release-id "$INDEPENDENT_SIGNING_RELEASE_ID" \
  --confirm-private-custody --output "$NEW_WHEELHOUSE_PLAN"
```

```bash
wheelhouse_args=(
  --repository "$LOCAL_REPOSITORY"
  --core-wheelhouse "$ORIGINAL_APPROVED_CORE_WHEELHOUSE"
  --signing-wheelhouse "$ORIGINAL_APPROVED_SIGNING_WHEELHOUSE"
  --package "$ORIGINAL_NATIVE_PACKAGE"
  --plan "$NEW_WHEELHOUSE_PLAN" --plan-sha256 "$WHEELHOUSE_PLAN_PIN"
  --confirm-private-custody
)
python -m tools.issue160_native_wheelhouse_review capture \
  "${wheelhouse_args[@]}" --output "$NEW_WHEELHOUSE_REVIEW"
```

The tool first checks independent package and manifest commitments and
the two profile IDs against the canonical package plan. It independently
replays the native package and exact local merge object. It then uses
the original offline release verifier, application source/wheel
comparator and dependency wheel inspector for each approved wheelhouse.
The approved manifest's exact wheel names, versions and SHA-256 digests
are checked against the fresh distribution inventory. The original
manifest is checked again after the observation to reduce accidental
scope drift. This is not a concurrent mutation-proof sandbox.

The report compares the fresh and historical source/wheel projections
on the selected native scope, not the historical installed scope. It
records separately:

- application wheel identity, source tree, exact source rows and
  source/wheel comparison;
- dependency target, original wheel distribution inventory and
  non-site-scheme members;
- local and historical projection digests;
- changed, added, missing and exact row counts; changed field names
  and exact row digests for nonmatching rows;
- historical receipt availability, native integration blockers,
  local wheelhouse blockers and historical payload blockers.

Installed application/dependency comparisons are explicitly unavailable
in the fresh local wheelhouse-only observations. Their absence is not a
successful installed comparison. Missing historical receipts remain
unmeasured rather than being classified as exact or different. Matching
wheelhouse bytes do not establish original runner identity, installed
runtime integrity, dependency safety, publisher authenticity or
clinical qualification.

Verify with action `verify`, the same inputs,
`--report "$NEW_WHEELHOUSE_REVIEW"`,
`--report-sha256 "$WHEELHOUSE_REVIEW_PIN"` and a fresh output path.
The independent installed-runtime replay remains a separate requirement
where appropriate; this workflow does not perform an installation.

## 4. Regression and operational boundaries

Focused CI exercises synthetic real Git graphs, synthetic native
receipt archives, real synthetic approved wheels and the entire
bootstrap-to-native-assembly chain. Cases include incomplete and
conflicting release claims, independently supplied pin mismatch,
unstable later CI snapshots, provider drift, forged receipts,
exact wheelhouse identity, missing historical payload and altered
approved wheel bytes. The locked physician validation protocol
and existing scientific estimators remain unchanged.

All original collections, release manifests, observations and
wheelhouses require approved private custody. No credentials, native
evidence or private archives are uploaded by these tools. Synthetic
passing tests are software validation only; the live collection
workflow and actual candidate evidence still require independent
operator verification. No merge, requirement closure, supersession,
deployment or clinical authorization follows.
