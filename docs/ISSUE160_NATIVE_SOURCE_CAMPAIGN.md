# Issue 160: actual native source and master traceability campaign

This Stage A operator campaign moves the previously recorded provider
tree observations into the existing canonical local Git source audit.
It uses exact frozen PR merge checkouts on an isolated read-only GitHub
Actions runner, rather than substituting a mutable branch or relying
on provider-reported ancestry. The original #176 and #181 heads and
their full CI attempts remain untouched.

The original product implementation embargo remains in effect.
These tools and results are release-engineering and source evidence.
Neither passing synthetic regression tests nor exact native source
preservation establishes clinical validation, scientific maturity,
security qualification, institutional authorization or permission
to merge or close original dependency PRs.

## Exact historical source scope

The historical campaign specification is
[issue160/frozen-source-campaign-176-181.json](issue160/frozen-source-campaign-176-181.json).
It commits the original two exact main-target candidate identities,
all 12 previously declared dependency boundaries for #176, all 17
declared boundaries for #181 and the intervening ordered stack
#176, #177, #178, #179 and #180. The five added stack boundaries
are not silently substituted into the earlier scope. Every historical
dependency declaration must match the newer roster exactly.

The specification's Git blob is
`affc52188ed4ee49319cfba6f62801ff9be09347`.
Its canonical SHA-256 pin, independently computed when preparing
the campaign, is
`fbe185a8573c171d6f78f309d32f9bbf77d38f4f6c8672839e70dbf1a4bac66d`.

| Frozen identity | #176 | #181 |
| --- | --- | --- |
| Base commit | `ddeef492d45fbdde9c625ad803105db2854bedf5` | Same |
| Head commit | `29aca3555d0dd33bbcb2be62e4f62a87be417532` | `64fb0bf04351b2866a38e3362308f2abb1ba50a8` |
| Exact merge checkout | `24d13048383f65dae8fe450993121db764ada5ba` | `953cf69b7b109a80747b7bf9040bab9f0120851e` |
| Git root tree OID | `5486a061b96ea3749015f1a4d5fbe87d97bd6507` | `732d68197b2e6740b716a4acb63844b30553f598` |
| Full CI run, attempt 1 | [47230605374](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47230605374) | [47311132909](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47311132909) |

These are historical source and execution identity observations, not
an assertion that the current live open PR roster remains unchanged.
A moved PR ref, unavailable historical merge object, shallow clone,
incorrect tree pin, mismatched original dependency scope or changed
specification causes refusal. Do not update the expected historical
pin just to make a later run succeed. A different candidate requires
a new independently frozen scope.

## 1. Native source and stack campaign

Use two trusted local repositories containing all original exact Git
objects for the specified candidates. These may be the same local
repository if it contains both complete histories. The CLI never
fetches, checks out, executes a candidate or changes Git refs. The
workflow uses separately authorized read-only checkouts to provide the
objects; it does not execute code from the two reviewed checkouts.

```bash
python -m tools.issue160_native_source_campaign freeze \
  --spec docs/issue160/frozen-source-campaign-176-181.json \
  --spec-sha256 "$INDEPENDENT_CAMPAIGN_SPEC_PIN" \
  --confirm-private-custody --output "$NEW_SOURCE_CAMPAIGN_PLAN"
```

The plan retains both canonical native roster pins and the existing
stack consolidation plan commitment. Independently retain the
returned plan pin.

```bash
source_args=(
  --plan "$NEW_SOURCE_CAMPAIGN_PLAN" --plan-sha256 "$SOURCE_CAMPAIGN_PLAN_PIN"
  --previous-repository "$ORIGINAL_176_LOCAL_REPOSITORY"
  --current-repository "$ORIGINAL_181_LOCAL_REPOSITORY"
  --confirm-private-custody
)
python -m tools.issue160_native_source_campaign capture \
  "${source_args[@]}" --output "$NEW_SOURCE_CAMPAIGN_REPORT"
```

The canonical native merge identity validator checks the exact
checkout object, its tree and ordered base/head parents. For both
candidates, the canonical dependency audit reads the exact local
main, candidate, fork and proposal trees; native Git resolves unique
merge bases and actual ancestry. Both reports independently
reproduce before the source-free summary is produced. The existing
stack-consolidation gate separately accounts for every ordered
boundary, main drift, extra candidate changes and checkout changes.

The shared proposal comparison requires the exact same historical
branch declaration, actual unique fork, complete path roster and
immutable fork/proposal entries on both sides. Each original path
reference is counted once for its branch, even where multiple
branches propose the same path. The nine before/after state pairs
are counted separately. A changed candidate object that happens to
retain the same classification remains observable via the separate
exact-entry change count. An empty proposal is not an implicit
review pass.

The summary contains exact commitments, branch identifiers, counts
and graph observations, but no original paths, source text, PR titles
or raw native audit rows. The full source audit and stack reports can
be regenerated by the existing canonical tools from the original
plans. A source-free summary is not a replacement for independently
reviewing those detailed results.

Verify with action `verify`, the same arguments, the retained
`--report` and independently retained `--report-sha256`, and a fresh
output. Retain all original inputs in approved custody.

### Actual native result, 4 December 2026

The original native job
[47312218977 / 144970167060](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47312218977/job/144970167060)
passed; the original focused suite exposed a synthetic fixture alias
that let one test mutate both supposed independent rosters.
The fixture was corrected, not the scope assertion. Replacement
[47312372818](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47312372818)
passed both focused environments and the native job. The source
and master traceability extension run
[47313073530](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47313073530)
passed both focused environments and native replay.

| Native commitment | Exact SHA-256 |
| --- | --- |
| Campaign plan | `5455381a847c7fe27f7796335af1b5b8877588b7ec797cfc3b3d53677f543fdc` |
| Campaign report | `cb766c8fb5b11f969f7e28e9c855d91021d17fe73388f4d94458581d45dc415e` |
| #176 source roster | `8c9246f4a0f5cab8ce40a8c35f77162c9c9ecf13cc5f59ab29b415a07d1f030a` |
| #176 native audit | `f0198066f0c240b9bd97d0b674917f4aeebe407bec6cde5dd3fbe9e1a3eb24e0` |
| #181 source roster | `5a2f4fc5c4369762d2771d97332780ce24260abb4e62ce2355c3e7dd077aa7ff` |
| #181 native audit | `354ca4e316173c1834644560c4d8b7e8c5c3e16f04620e078c4fe8786f0d2f53` |
| Stack plan | `0f7a499622eade2b56124774720b78885d46ee8f35678cff19b7894239099ac8` |
| Stack report | `be9c4615c7413a511119ae330a50703077ede51c98472d20b6b1e4c59e78707a` |

| Native source denominator | #176 | #181 |
| --- | ---: | ---: |
| Complete checkout leaves | 1,357 | 1,394 |
| Declared branches | 12 | 17 |
| Proposal references | 1,858 | 2,609 |
| Distinct proposal paths | 713 | 750 |
| Exact proposal references | 1,842 | 2,592 |
| Matches original fork entry | 0 | 0 |
| Different from fork and proposal | 16 | 17 |
| Distinct differing paths | 12 | 13 |
| Native merge tree equals head tree | Yes | Yes |

The exact complete checkout tree commitments independently reproduce:

- #176: `151592f295a5f30533e734578a663cabcd88a17f4dd52444dd671b1a6a7ed9ee`
- #181: `c8f7d5d2d61ff6ea4bb66e43bbef872e3477d5b151a5846a026c27d35fe0efc9`

The actual native source audit confirms the prior provider-only
observation for #176. All 1,858 shared references have exactly the
same candidate entry in #181. No exact shared reference became
nonmatching, and no existing nonmatching reference became exact.
The 751 additional proposal references come from the five newly
declared stack boundaries; 750 match exactly and one differs.

| Added dependency | References | Exact | Different |
| --- | ---: | ---: | ---: |
| #176 | 721 | 721 | 0 |
| #177 | 6 | 5 | 1 |
| #178 | 9 | 9 | 0 |
| #179 | 7 | 7 | 0 |
| #180 | 8 | 8 | 0 |
| Total | 751 | 750 | 1 |

The #177 difference is
`tools/issue160_private_provider_collection.py`: original blob
`c6642e07f99720c289f339b9940ef1f52ed456b0`, #181 blob
`8693d0f32d66764a0929d0af59871545495293d8`. Line-level inspection
shows the #178 bootstrap extracts shared provider export logic,
and parameterizes the existing private manifest publication and
readback helpers while retaining their previous defaults. This is
a plausible deliberate integration change, not proof of semantic
equivalence. Its independent review remains open along with the
12 earlier differing paths listed in
[ISSUE160_SOURCE_BLOB_AND_COMMIT_PROOF.md](ISSUE160_SOURCE_BLOB_AND_COMMIT_PROOF.md).

Native ancestry confirms all of the declared dependency heads except
#163 are ancestors of their respective candidate checkouts. Native
unique fork checks confirm #162's fork is
`9df77a78eb39ca6b7f3704793588161a52df579b`, rather than the pinned
current main. The #163 backport remains outside candidate ancestry;
the previous exact blob observation of its two backported test
files is retained separately from the native ancestry result.
An ancestor whose source was changed is not automatically equivalent,
and a non-ancestor with matching entries is not automatically lost.

The native stack confirms the pinned main did not move. The five
stack boundaries have 721, 6, 9, 7 and 8 path-change references.
The extra #181 increment adds eight paths. The actual merge
checkout adds no additional path changes beyond the #181 head.
There are 759 transition references across 758 unique navigation
paths; the repeated path is the #177 helper changed by #178.
All 750 net stack paths match the frozen stack tip in the checkout.
The eight additional paths are outside the stack's net change.
These are exact source observations, not functionality or release
approval.

## 2. Master checklist and extended capability replay

Use the original pinned master checklist, mapping and release
capability specification documented in
[ISSUE160_CITATION_COMBINED_TRACEABILITY.md](ISSUE160_CITATION_COMBINED_TRACEABILITY.md).
The independently retained baseline pins must not be generated from
a replacement that happens to make the current run succeed. The
existing canonical citation extension derives the extended 48-row
capability specification without changing any original requirement,
prerequisite, proposed owner or remaining clinical gate.

```bash
python -m tools.issue160_native_traceability_campaign freeze \
  --source-plan-sha256 "$SOURCE_CAMPAIGN_PLAN_PIN" \
  --source-campaign-sha256 "$SOURCE_CAMPAIGN_REPORT_PIN" \
  --checklist-sha256 "$INDEPENDENT_CHECKLIST_PIN" \
  --baseline-mapping-sha256 "$INDEPENDENT_MAPPING_PIN" \
  --baseline-capability-spec-sha256 "$INDEPENDENT_CAPABILITY_PIN" \
  --confirm-private-custody --output "$NEW_TRACEABILITY_PLAN"
```

```bash
trace_args=(
  --plan "$NEW_TRACEABILITY_PLAN" --plan-sha256 "$TRACEABILITY_PLAN_PIN"
  --source-plan "$NEW_SOURCE_CAMPAIGN_PLAN"
  --checklist docs/issue_160_master_checklist.json
  --mapping docs/issue_160_master_requirement_map.json
  --capability-spec docs/issue_160_release_capability_spec.json
  --previous-repository "$ORIGINAL_176_LOCAL_REPOSITORY"
  --current-repository "$ORIGINAL_181_LOCAL_REPOSITORY"
  --confirm-private-custody
)
python -m tools.issue160_native_traceability_campaign capture \
  "${trace_args[@]}" --output "$NEW_TRACEABILITY_REPORT"
```

The native campaign must reproduce its independently retained
prior report pin. The original canonical combined citation source
observation and capability snapshot independently replay on each
candidate and must agree with the exact native source campaign.
The existing canonical master review-order projection computes
direct and transitive review obligations, preserving all checklist
rows, curated capability rows and prerequisite review waves.

The summary contains requirement and capability identifiers and
source presence counts, not source text or original selected paths.
An exact selected-anchor delta is compared against the full native
candidate tree delta, rather than treating an unchanged selected
inventory as an unchanged complete release. The original detailed
master traceability tool remains the canonical way to inspect exact
selected paths, proposed workflows and remaining gate descriptions.

Verify with action `verify`, the same inputs, retained report and
its independent pin. All 98 requirement obligations remain open.

### Actual master source result

The native traceability job in
[47313073530](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47313073530/job/144973085570)
completed and reproduced the report byte-for-byte.

| Commitment | SHA-256 |
| --- | --- |
| Traceability campaign plan | `bbd7448b3ef90f3367d70995cd8ef619d6962d87af23a7ad80384db1dcf49117` |
| Traceability campaign report | `e290fd083c9c8964f326562389117e9f757568610d516576422c3a36b3bce874` |
| Citation extension | `2fde399ab892407af317baf39402433c45ca353dc40555fe42e87d23510e9ad1` |
| Extended map | `ae966c906612e940187f2af4291902277ef1eb005f36120ed5c5a75ee1240cf9` |
| Extended capability specification | `668e9c83f9b962c98fc0682fd48580b8668d806986c049c551efac889a7ec516` |
| #176 master traceability | `806877e643841d50ab346c47d39d032d54cac731673cbaed9538ed465394a179` |
| #181 master traceability | `1db7a5eb09200f8f67f3b05ccec470307f357f44f6b228ae33057daf5c593c62` |

Both exact candidates have:

- All 98 frozen checklist rows represented, including 72
  candidate-anchor rows, 18 external dependencies and eight process
  gates. None is closed.
- All 48 curated capability rows have all selected source anchors
  present; no missing or wrong-type capability row was observed.
- All 412 distinct master-selected source anchors are present,
  corresponding to 3,377 requirement-to-anchor references.
- All 98 checklist rows have selected related anchors. Ninety-seven
  have candidate source changes relative to the pinned main; one
  has selected anchors unchanged from main. This is not a percentage
  of software or clinical maturity.

Between #176 and #181, the complete candidate delta contains 37
paths, all outside the original frozen set of 412 master-selected
anchors. No original selected entry changed, and no selected-anchor
change triggers a direct or propagated review-order change.
Independent review of every requirement and all new unselected
source remains necessary. The original scientific and institutional
gates cannot be closed by this source-only observation.

## 3. Historical original CI archive review

The independently measured original #176 archive byte pins and exact
CI identity are retained in
[issue160/frozen-receipt-176.json](issue160/frozen-receipt-176.json).
The archive digests were measured from six original downloaded
archives during the prior review, not derived from this new
collection. The exact canonical CI plan pin is
`5374ab710ce6d09dd3bbc32fb4f8668233eeee1ddaa59370d61b4f4724148ae5`.
The actual native source audit pin from the successful campaign
is independently retained in the same specification. Original
release identities and private payload contents are not committed.

A separate read-only workflow acquires the original exact attempt
using the existing private provider collector. It retains live
provider-scope blockers (later PRs are not silently included in
the original #176 roster). It checks the original attempt's archived
byte digests before native receipt interpretation. No raw archives
or provider responses are published; the temporary private
directory is removed after the job. The original archived
evidence can be retained separately in an approved institution's
private custody.

For local review use the existing collector with the exact core CI
plan, native source roster and independent pins. After acquiring
the private collection, freeze the historical review plan:

```bash
python -m tools.issue160_native_historical_receipt_review freeze \
  --collection-sha256 "$PRIVATE_COLLECTION_PIN" \
  --core-ci-plan-sha256 "$CORE_CI_PLAN_PIN" \
  --source-roster-sha256 "$SOURCE_ROSTER_PIN" \
  --native-audit-sha256 "$INDEPENDENT_NATIVE_SOURCE_AUDIT_PIN" \
  --archive-pins "$INDEPENDENT_ORIGINAL_ARCHIVE_PINS" \
  --confirm-private-custody --output "$NEW_RECEIPT_REVIEW_PLAN"
```

The archive pin file is the exact six-name map inside the frozen
receipt specification. Missing or changed archive bytes cause
refusal rather than being classified as complete. The independently
retained audit is reproduced on actual native Git objects before
receipt interpretation. The existing canonical original installed,
citation and payload validators observe all six release identity
claims, and the native application and minimized pytest validators
compare exact source and test rosters to the actual Git checkout.

```bash
receipt_args=(
  --plan "$NEW_RECEIPT_REVIEW_PLAN" --plan-sha256 "$RECEIPT_REVIEW_PLAN_PIN"
  --repository "$ORIGINAL_176_LOCAL_REPOSITORY" --collection "$PRIVATE_COLLECTION"
  --ci-plan "$FROZEN_CORE_CI_PLAN" --roster "$FROZEN_SOURCE_ROSTER"
  --confirm-private-custody
)
python -m tools.issue160_native_historical_receipt_review capture \
  "${receipt_args[@]}" --output "$NEW_HISTORICAL_RECEIPT_REPORT"
```

Verify with action `verify`, the same original inputs and separately
retained report pin. Failed required jobs, reported payload mismatch,
missing evidence and inconsistent release claims remain adverse.
Provider scope blockers remain separate from receipt integrity.
The report deliberately does not disclose observed release IDs or
raw test names. It cannot export a release plan: independently
approved release IDs and the original approved wheelhouse bytes
are still required. Self-reported receipt claims cannot be used to
approve themselves.

### Actual historical receipt result

The read-only historical job
[47313812965 / 144975608665](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47313812965/job/144975608665)
passed on 4 December 2026. Both focused Python environments passed.
The original attempt was acquired again and the native report
independently reproduced byte-for-byte before temporary custody
was cleaned up.

| Measured commitment | SHA-256 |
| --- | --- |
| Historical receipt review plan | `1883f27656e802b549bcf262ab4740f280170a932478233136c819a26107d557` |
| Historical receipt review report | `efc3358f8978545f8b49b61a48844d9564ea847311307b3585f72a030e58cdd8` |
| Acquired private collection | `526cefda62c2ae402c108369ea8387651a52326f919bbec09a3fc85e8f3cc9d4` |
| Native release-claim observation | `c4363ac3cbb2bdca135918f66be7089298aec0f74e9dd6a668dc1957a006cd3d` |

The exact six independently retained archive byte pins matched
the original 1,154,239 archive bytes. All six observed native release
identity claims are complete and consistent within their two
profiles; no independent approval of those claims is established.
Both application source receipts and all three minimized pytest
receipts reconciled to the actual original native checkout.
The 544 selected application source paths and 451 tracked test
paths reproduce their previously observed roster commitments.
The original required-job metadata reports success. There were
zero selected receipt-review blockers. Five provider-scope
blockers remain separate from this receipt integrity result.

The original collection commitment is point-in-time: later
provider metadata or an expired artifact may produce an adverse
result or prevent a repeat acquisition. The temporary collection
from this job was not published. An institution must independently
retain original inputs for durable offline replay; this job does
not supply that custody. The native source-audit commitment
does independently reproduce. Inherited authority flags continue
to deny broader native combined acceptance, independent execution,
wheelhouse and source authenticity assertions. The narrow
original-archive and native source-association observations above
do not establish those stronger claims.

## Remaining Stage A obligations

The actual #176 native source audit, #181 native source audit,
stack accounting and frozen master traceability have now run
successfully on the exact Git objects, in addition to the prior
six independently measured #176 CI archive digests. #181 still
requires its own full exact-attempt CI evidence and separate
private original acceptance review. The separate historical receipt review has now passed, including
its own focused tests. Independent release approval and durable
private original collection custody remain open.

The 13 differing #181 source paths remain explicit review
obligations. All branch-level, semantic, scientific, clinical,
security, hospital IT and external governance gates remain open.
Do not merge or supersede any original PR solely on exact source
equality, ancestry, CI success or a present source anchor.
The locked physician-validation programme is unchanged.
