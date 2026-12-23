# Issue 160: fresh release custody and original regression contracts

This Stage A increment addresses three concrete gaps left by the
[actual native source campaign](ISSUE160_NATIVE_SOURCE_CAMPAIGN.md):

1. Demonstrate the existing wheelhouse custody, restore, offline
   install, application/dependency comparison and installed RECORD
   audit on the actual frozen candidate rather than only synthetic
   fixtures.
2. Execute selected original dependency regression contracts
   against the consolidated successor without silently substituting
   successor test files or helpers.
3. Investigate future deterministic application wheel construction
   in two clean source directories under a controlled build
   toolchain, without implying reconstruction of historical bytes.

All work is limited to release engineering and developer assurance.
No clinical endpoints, model evaluation algorithms, physician
validation protocols or scientific thresholds are changed. No
historical release is approved, no original CI requirement is
waived, and no independent review obligation is closed.

## Exact source and historical payload scope

The reviewed candidate is the frozen #181 main-target checkout:

| Identity | Exact value |
| --- | --- |
| Main base | `ddeef492d45fbdde9c625ad803105db2854bedf5` |
| PR head | `64fb0bf04351b2866a38e3362308f2abb1ba50a8` |
| Original merge checkout | `953cf69b7b109a80747b7bf9040bab9f0120851e` |
| Git root tree | `732d68197b2e6740b716a4acb63844b30553f598` |
| Complete native flat-tree SHA-256 | `c8f7d5d2d61ff6ea4bb66e43bbef872e3477d5b151a5846a026c27d35fe0efc9` |
| Original full CI run and attempt | [47311132909](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47311132909), attempt 1 |
| Historical payload archive ID | 15829156522 |
| Retained provider payload archive SHA-256 | `14db2760015980038d75a79f73a150c6db04e8ac81495528bfb58836ea53535d` |

The [frozen fresh rehearsal specification](issue160/frozen-fresh-rehearsal-181.json)
has normalized SHA-256
`771bdf4f88000bbe9d8a4b443c31b7b2eafb508f10d1c2e7a750bbb35f3c0809`.
The historical canonical CI plan pin is
`4cd04ac6ce02b63d6393b0e6c286d9e729227ee35537ba7a77ebf59a940c8a8e`.
The exact archive digest was retained from provider metadata before
the actual original archive was downloaded by the new workflow;
its bytes were then checked against that pin. The native source
tree commitment independently reproduced in the prior campaign.

The historical payload archive is not the historical wheelhouse
itself. It contains four native application/dependency receipts,
whose selected source and installed claims can be validated.
The historical wheel files, original approved manifest bytes and
independently approved release identities remain unavailable.

## 1. Fresh wheelhouse custody and stopped-install comparison

Run the new workflow only against the exact declared original source.
The original #181 full CI attempt is left running and unchanged.
A separate read-only workflow obtains the exact full run artifact
listing and original pinned payload archive. An incomplete listing
or changed artifact identity/digest causes refusal. The token is
scoped to the acquisition step and is not supplied to the build or
offline installation steps.

The first run exposed a metadata adapter bug: a single returned
artifact was wrapped in an incomplete listing envelope and correctly
refused by the canonical native validator. The workflow was corrected
to acquire the actual complete run listing; no integrity or
pagination rule was weakened.

The same documented source build procedure creates a fresh
application wheel. The core and signing profiles separately resolve
local wheelhouses; the signing profile adds the existing optional
cryptography dependency. These are disposable runner-resolved
dependencies, not the original historical wheelhouse or independent
institutional approval. Each runner-generated release ID is used
only in this explicitly trusted disposable rehearsal.

For each profile the workflow executes the existing canonical tools:

- Prepare the fresh wheelhouse manifest and exact wheel byte roster.
- Pack the same fresh wheelhouse twice with the existing stored-ZIP
  custody tool and verify identical output archive hashes and reports.
- Restore the first archive into a separate fresh directory, and
  verify the archive and restored wheel roster independently.
- Install from the original fresh wheelhouse and from the restored
  wheelhouse into two separate new offline venvs. The installer uses
  hash-checked local wheel bytes and `--no-index`, not source builds.
- Stop both installations and re-observe application source mapping,
  selected installed application/dependency payloads and native
  installer ownership/launcher RECORD consistency.

The new read-only rehearsal verifier then checks exact archive
and manifest byte commitments, complete wheel and distribution
rosters, original versus restored selected stable payload
projections and both stopped installation ownership reports.
The canonical native paired profile assessor preserves core and
signing separation. Its original limitations for generated
metadata, bootstrap roots, bytecode, non-site files and launcher
authenticity are retained.

### Local operator procedure

Use the existing independently reviewed
[wheelhouse custody](ISSUE160_WHEELHOUSE_CUSTODY.md) and
[offline release tools](ISSUE160_INDEPENDENT_REPLAY.md) to prepare
trusted disposable installations, in separate directories outside
the original repository. Keep original historical payload archive
and complete artifact metadata in approved private custody. The
new verifier does not build, fetch or install; the explicit runner
workflow separately performs those actions.

Create a fresh pin map with one row per profile:

```json
{
  "core": {
    "release_id": "REPLACE_WITH_EXACT_FRESH_REHEARSAL_RELEASE_ID",
    "archive_sha256": "REPLACE_WITH_RETAINED_FRESH_ARCHIVE_PIN",
    "custody_report_sha256": "REPLACE_WITH_RETAINED_CUSTODY_REPORT_PIN"
  },
  "signing": {
    "release_id": "REPLACE_WITH_EXACT_FRESH_SIGNING_RELEASE_ID",
    "archive_sha256": "REPLACE_WITH_RETAINED_FRESH_SIGNING_ARCHIVE_PIN",
    "custody_report_sha256": "REPLACE_WITH_RETAINED_SIGNING_CUSTODY_REPORT_PIN"
  }
}
```

The two profiles must have distinct commitments. Never substitute
these fresh IDs for the historical runner's claims. The profile path
descriptor must specify distinct existing directories
`original_bundle`, `restored_bundle`, `original_installed`,
`restored_installed` and an exact `archive` file for each profile.
All directories and archive files must be separate from the
reviewed repository and one another.

```bash
python -m tools.issue160_fresh_release_rehearsal freeze \
  --spec docs/issue160/frozen-fresh-rehearsal-181.json \
  --spec-sha256 "$RETAINED_SOURCE_SPEC_PIN" \
  --fresh-pins "$FRESH_REHEARSAL_PINS" --confirm-private-custody \
  --output "$NEW_REHEARSAL_PLAN"
```

```bash
review_args=(
  --plan "$NEW_REHEARSAL_PLAN" --plan-sha256 "$REHEARSAL_PLAN_PIN"
  --repository "$TRUSTED_ORIGINAL_SOURCE_REPOSITORY"
  --profiles "$PRIVATE_PROFILE_PATHS"
  --artifact-metadata "$COMPLETE_HISTORICAL_ARTIFACT_LISTING"
  --historical-archive "$ORIGINAL_HISTORICAL_PAYLOAD_ARCHIVE"
  --confirm-private-custody --confirm-stopped-disposable-installations
)
python -m tools.issue160_fresh_release_rehearsal capture \
  "${review_args[@]}" --output "$NEW_REHEARSAL_REPORT"
```

Verify the exact retained observation with action `verify`, the
same arguments, independently retained `--report-sha256`, retained
`--report` and a fresh output. The original source, both fresh
wheelhouses, both stopped installations per profile and exact
historical archive must still be available.

Cross-build comparison independently validates both native
historical and fresh receipts. It omits only the release ID from
the selected stable projection, explicitly reports release-ID
equality separately, and retains all selected wheel hashes, source
rows, installed stable rows, dependency distribution inventories
and target identity. Distribution transitions are classified by
normalized distribution name, retaining added, removed, changed and
exact observations. Equality of selected source bytes alone cannot
substitute for exact archive or original release identity.

### Actual fresh release result, 4 December 2026

The corrected workflow
[47317995441](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47317995441)
passed both focused Python environments and the real fresh
rehearsal job
[144990093985](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47317995441/job/144990093985).
The retained report reproduced byte-for-byte before temporary
custody was cleaned up.

| Fresh native observation | Core | Signing |
| --- | ---: | ---: |
| Fresh wheels | 6 | 9 |
| Stored custody ZIP bytes | 30,869,723 | 36,077,914 |
| Original RECORD rows | 6,170 | 6,450 |
| Restored RECORD rows | 6,170 | 6,450 |
| Selected RECORD blockers, original/restored | 0 / 0 | 0 / 0 |
| Application receipt after restore | Exact | Exact |
| Dependency receipt after restore | Exact | Exact |

| Commitment | SHA-256 |
| --- | --- |
| Fresh rehearsal plan | `5aeac6370b7b641fad8213ba5bdab13ea035ac07f6f526b12575f12c53a204d7` |
| Fresh rehearsal report | `acc18fc7b6b4879805542627a1b2ab7b3152a8b0756b10db9a7af2398f6c4bf6` |
| Core fresh custody archive | `378cf002317eb4ed634655c2840b6fa878ba758ba84af55dc3cb20d93ef49063` |
| Signing fresh custody archive | `3d01ef7eb020cb8a093625311ddcf9e018d5910a999a8531c1334653f9e90bac` |
| Original historical payload assessment | `661eb22bfc0a9e03de0f483858bf47390308627fe8803b490295e4182c728294` |
| Fresh original/restored payload assessment | `a7cd20c72ae99880b555aaa755a98d3cf821d5aee7920529f82b469faa927a19` |

The actual restored fresh application/dependency receipts agree
exactly with their original fresh installation receipts in all four
comparisons. The paired assessment reports no fresh selected
rehearsal blocker. The original and restored RECORD reports need
not have the same digest, because generated launcher and installer
metadata can legitimately depend on the installation directory;
both audits reported zero blockers. No launcher or installer
metadata authenticity is established.

The historical-versus-fresh comparison revealed an important
difference:

| Application wheel | SHA-256 |
| --- | --- |
| Historical receipt claim | `404b70c2d7a88207419b0d871298f35a7f8a2ed7fd8c19ae4e87d40632864571` |
| Actual fresh build | `3b7540f23e6fe1f0fd20747c40417a1fc2b1a0124f8d9f548bb79fdab2010ed9` |

Both application source row inventories match exactly. In both
application stable projections, the only differing field after
excluding the release ID is the application archive SHA-256.
For dependencies, the target and stable installed projections
match; the distribution field differs, with one changed distribution
per profile, five exact core distributions and eight exact signing
distributions. Neither new profile's release ID matches its
historical claim. No historical comparison can be counted as an
exact selected-projection reproduction.

The historical wheel archive itself was not available. The
observations are consistent with an archive-container difference
without selected payload change, but cannot identify its historical
cause. Do not claim that ZIP timestamps, compression or another
particular field caused the historical difference without original
wheel bytes. The deterministic-build experiment below is a new,
separate prospective rehearsal, not a reconstruction of those bytes.

The temporary original and restored fresh wheelhouses and
installations were removed; none was uploaded or committed.
Institutional durable private custody, independent approval of
release IDs, original historical wheel bytes and an independent
review of actual runtime/security behavior remain outstanding.

## 2. Original regression contract campaign

The [frozen historical contract specification](issue160/frozen-historical-contract-campaign-181.json)
commits the exact historical head and selected original test blob
identity for each of five dependency contexts. Its normalized
SHA-256 is
`689df66055ada228e29a82d57c890a60c097dc2046d43cc8e57d80502dfecbb7`.
The complete source trees are verified through the existing native
Git reader rather than a provider compare summary.

| Historical dependency | Explicit selected original test files |
| --- | ---: |
| #162 (original protected audit) | 2 |
| #163 (original citation applicability) | 3 |
| #168 (combined candidate) | 7 |
| #170 (local rehearsal successor) | 2 |
| #177 (original provider collector) | 1 |

A total of 15 file-context references are selected; files selected
in multiple historical contexts remain separate observations.
This is a deliberately bounded engineering selection associated
with differing source paths from the previous source audit.
Documentation and workflow semantics still require separate review;
the selected tests are not exhaustive evidence of preservation.

For each context, create two disposable full local clones from a
trusted complete repository. Verify the original branch's exact
source and the successor's exact pinned merge object, parent
order and tree. The baseline uses its own original source and
original tests. The successor uses its exact original non-test
source, configuration and the **complete historical tests_unit
tree**, including original test helper modules. The original
historical test tree replaces the successor test tree only in
the disposable successor clone; its index and raw bytes are
checked against the explicitly composed expected tree.

The selected test file names are passed individually as arguments
to pytest, not executable shell expressions. Both sides use one
shared trusted interpreter, no automatic third-party pytest
plugin loading or implicit Python paths, no candidate editable
installation and no known provider/model credentials. A private
temporary copy of the existing native pytest identity recorder
and its dependencies is placed in a uniquely named package, so
the recorder cannot shadow the actual historical or successor
`tools` or `caeval` packages.

The same random owner-only 32-byte HMAC key is used for the two
executions of each group. The existing private identity validators
reconcile collected test item rosters, ordinary setup/call/teardown
outcomes and per-parent subtest outcome totals. The report emits
only bounded source-free aggregate counts and selected file
references. It distinguishes missing/extra collected identities,
changed shared observations, timeouts, missing profiles, nonzero
exits, collection errors, unlocated observations and changes to
the expected tracked/untracked workspace at post-execution checks.
It does not publish test parameters, raw names, pseudonym tokens,
keys, captured exception details, original raw profiles or output.

A matching set of passing observations is useful regression
evidence but is not semantic equivalence, complete original
coverage, authenticated execution or a substitute for the full
normal CI matrix. A successful report-producing workflow can
also report adverse observations; inspect the explicit comparison
state rather than the workflow color alone.

### Local operator procedure

Run only on trusted historical source in a dedicated environment
with a local full-history repository, no secrets and an isolated
scratch directory. The trusted test subprocess is not a sandbox;
it has the runner's machine permissions. Never run this against
unreviewed or untrusted PR code on an institutional workstation.

```bash
python -m tools.issue160_historical_contract_rehearsal freeze \
  --spec docs/issue160/frozen-historical-contract-campaign-181.json \
  --spec-sha256 "$RETAINED_CONTRACT_SCOPE_PIN" \
  --confirm-private-custody --output "$NEW_CONTRACT_PLAN"

python -m tools.issue160_historical_contract_rehearsal run \
  --repository "$TRUSTED_COMPLETE_SOURCE_REPOSITORY" \
  --scratch "$EXISTING_PRIVATE_SCRATCH_DIRECTORY" --dependency-pr 162 \
  --plan "$NEW_CONTRACT_PLAN" --plan-sha256 "$CONTRACT_PLAN_PIN" \
  --seconds 900 --confirm-private-custody \
  --confirm-trusted-disposable-execution --output "$NEW_CONTRACT_REPORT"
```

Each side is bounded to the selected timeout, and the complete
clone preparation is separately bounded. Use a fresh output.
The original local repository's worktree and refs are not changed.
The private clones and identity key are deleted after the run;
scratch cleanup is not secure erasure. The output is a retained
point-in-time comparison, not a portable raw profile archive
or independently repeatable keyed-identity report. A fresh
execution has its own new private key and report pin.

### Actual historical contract result

The dedicated workflow
[47319202774](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47319202774)
passed both focused Python regression environments. The following
actual selected original contract results were observed at the
time of preparing this document:

| Historical context | Collected items each side | Matched observations | Result |
| --- | ---: | ---: | --- |
| #162 | 176 | 176 | Exact selected outcomes; both executions exit 0 |
| #163 | 156 | 156 | 155 passed calls and one skipped call on each side |
| #170 | 101 | 101 | Exact selected outcomes; both executions exit 0 |
| #177 | 24 | 24 | Exact selected outcomes; both executions exit 0 |
| #168 | 278 | 278 | Exact selected outcomes; both executions exit 0 |

| Historical group | Actual report SHA-256 |
| --- | --- |
| #162 | `66a1feb9ea608004d23de60f83fa7eb39f32228f701ad21c812e17485c56b409` |
| #163 | `e12950222515ced5ff7125e7456cc3bf8715b2423d9de87553ae865b481f40ab` |
| #170 | `e85dcbad00a5e97723170edfaeb474b8180daf9585b02e3912f965288e7c1abc` |
| #177 | `0d001c9a1f33287a4124f3dd1bc43dbd03332204f2cd253fa88da93032232960` |
| #168 | `5d15d1a674447997a8edc3ac6b91e10459e7e22b5768dc3accf44606900e0461` |

All five groups (735 selected item-context observations per side,
734 passed and one consistently skipped) verified pre/post worktree boundaries,
with no missing or additional collected identities, no shared
outcome changes and no comparison blocker. The 24 original
provider-collection tests provide specific evidence for the
#177 helper refactor in #178, without replacing an independent
semantic review. The #163 result uses the original detached
citation tests and helper tree despite the original #163 head
not being an ancestor of #181. It does not establish that all
citation research behavior is equivalent or validated.

## 3. Controlled prospective application build reproduction

A newly built application wheel can have the same selected
source/installed payload bytes but a different archive hash.
A future release procedure should make its build inputs and
archive metadata as reproducible as practicable and retain its
actual original wheelhouse under independently approved custody.

The separate controlled build workflow uses the exact frozen
#181 source in two clean independent local source directories.
It creates a dedicated build environment and observes the
actual interpreter identity and complete installed distribution
version roster in that build environment. Both builds use the
same observed toolchain and exact commit's committer timestamp
as SOURCE_DATE_EPOCH, with PYTHONHASHSEED=0, TZ=UTC,
LC_ALL=C.UTF-8 and PYTHONDONTWRITEBYTECODE=1. It runs the
existing data bundler and builds the application wheel without
PEP 517 isolation, using the already installed build toolchain.
Both prebuild source trees and all tracked raw source files
and index entries after building are checked against the exact
frozen Git object tree. Generated untracked build artifacts
are not considered source modifications; their wheel contents
are subsequently inspected by the native source validator.

The verifier records independently measured output wheel hashes,
canonical logical member byte inventories and full member RECORD
validation. It compares selected ZIP central-directory metadata
including member ordering, dates, compression and compressed
sizes, flags, attributes, header offsets and extra/comment
commitments. It separately classifies exact archive bytes,
different logical members, differing observed container metadata
and unresolved container-byte differences. A missing or
incorrect source, environment or archive pin refuses the
observation. Source matching and exact archive matching are
separate findings.

Use the actual disposable build interpreter to record each
prebuild environment:

```bash
export SOURCE_DATE_EPOCH="$EXACT_COMMIT_TIMESTAMP"
export PYTHONHASHSEED=0 TZ=UTC LC_ALL=C.UTF-8 PYTHONDONTWRITEBYTECODE=1
python -m tools.issue160_controlled_application_build environment \
  --confirm-private-custody --output "$FIRST_BUILD_ENVIRONMENT"
```

The returned canonical environment digest is a version-roster
and selected-variable commitment, not verification of the
actual installed build tool bytes or their publisher. Freeze
the exact environment and source before the first build:

```bash
python -m tools.issue160_controlled_application_build freeze \
  --spec docs/issue160/frozen-fresh-rehearsal-181.json \
  --spec-sha256 "$RETAINED_SOURCE_SPEC_PIN" \
  --environment "$FIRST_BUILD_ENVIRONMENT" \
  --environment-sha256 "$RETAINED_BUILD_ENVIRONMENT_PIN" \
  --source-date-epoch "$EXACT_COMMIT_TIMESTAMP" \
  --confirm-private-custody --output "$NEW_CONTROLLED_BUILD_PLAN"
```

After two separate builds, with a second independently observed
environment and the measured archive byte hashes:

```bash
build_args=(
  --plan "$NEW_CONTROLLED_BUILD_PLAN" --plan-sha256 "$BUILD_PLAN_PIN"
  --repository "$TRUSTED_COMPLETE_SOURCE_REPOSITORY"
  --first-wheel "$FIRST_WHEEL" --first-wheel-sha256 "$FIRST_WHEEL_PIN"
  --second-wheel "$SECOND_WHEEL" --second-wheel-sha256 "$SECOND_WHEEL_PIN"
  --first-environment "$FIRST_BUILD_ENVIRONMENT"
  --second-environment "$SECOND_BUILD_ENVIRONMENT"
  --confirm-private-custody
)
python -m tools.issue160_controlled_application_build capture \
  "${build_args[@]}" --output "$NEW_CONTROLLED_BUILD_REPORT"
```

Replay the report with `verify`, the same arguments, retained
report/pin and a fresh output. This is a same-run same-toolchain
experiment, not a cross-run or cross-platform reproducibility
claim. It neither reconstructs historical wheel bytes nor
establishes clinical, security, supply-chain or deployment
qualification. Independently pin and retain the actual build
toolchain and wheelhouse bytes under the approved release
procedure if stronger reproducibility and durable replay are
required.

### Actual controlled build result

The dedicated [workflow 47319830679](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47319830679)
passed all three jobs, including focused Python 3.9 and 3.12
and the two-build experiment. Both builds produced exactly
1,826,981 bytes with identical SHA-256, 550 identical logical
members, identical member order and selected ZIP metadata, and
544 exact selected source blobs. No logical member was added,
removed or changed. The actual source date epoch was 1796378155;
six installed build distributions were observed.

| Commitment | SHA-256 |
| --- | --- |
| Report | `9b6aca56b2dbbee0deaf20463f35d2e7d809cb3050eebec7eb0db518dc4625bd` |
| Plan | `a87ea6b93a6d88bdea88983b6a9eef4727edc6926b25c856f5276cd65c9d01fe` |
| Observed environment | `b84b5c67d9de3f2d4a49ddcb20261ebf7be78e72a6dde2207562b80a82241761` |
| Both measured wheel archives | `f82f80bc8db53aa7bf0a57781244dbd5b91909bfa51ecafe9ed05a2908fb795b` |
| Both member rosters | `15584c4b29892f1d8f194a3db599eaf67e730fea86c991766675ad2020bc2fba` |
| Both selected ZIP metadata observations | `126c746da5891a33cf32beddf47f47f179ec53b2f0aacac801cba087d085b3f3` |

This is exact observed archive reproduction with one toolchain
in one workflow, not historical wheel recovery. The build toolchain
bytes were not independently verified. Cross-environment and
cross-run reproducibility, independent approval and durable custody
remain separate obligations.

## Remaining Stage A requirements

The successful actual fresh custody and stopped-install replay
narrows the technical gap around future original-byte retention.
The historical regression campaign supplies actual original-test
compatibility observations for selected differing paths.
Historical original wheelhouse and independently approved release
identities remain unavailable. #181 and #182 need their own
full exact CI results, and any consolidated successor needs
fresh exact native CI and receipt custody. Independent semantic,
clinical, scientific, governance, security and institutional
review remains mandatory. No original draft is superseded or
merged on the basis of these engineering observations alone.
