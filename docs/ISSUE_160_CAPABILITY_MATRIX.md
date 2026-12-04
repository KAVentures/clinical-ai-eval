# Issue #160 capability matrix and remaining acceptance gates

This is a source inventory, not a completion score. It records selected
actual source/test paths in the complete Git trees of main
`88e7f2de627aad739d1855ec012e1fdc2d76861c`, integration PR #161 `9df77a78eb39ca6b7f3704793588161a52df579b`, and the protected
PR #162 candidate tree `9854eb0f39c4a88272d2d4983e820f35779118d5` immediately before this inventory
was added. The machine-readable companion contains the exact blob
identities of every selected path. No test is marked passing merely
because the test exists. Main is not assumed clinically validated;
both PRs are pending integration. Proposed owner roles are not
assignments to named people.

| Stage | Requirement | Capability | Source footprint | Next gate |
| --- | --- | --- | --- | --- |
| A | §12 A / consolidation | native integration baseline | 0 main, 6 #161-only, 0 #162-only | Merge reconciled #161 only after full checks; then rebase/reconcile #162 and run release acceptance. |
| B | §2 / intended use and claim | native scope and claim authority | 6 main, 0 #161-only, 0 #162-only | Extend canonical graph and signed role/identity provenance; verify no alternate claim authority. |
| B | §2 / evidence and scope association | research handoff metadata | 2 main, 0 #161-only, 5 #162-only | Mount read-only route after #161, integrate upload/worker custody, retention and signed native governance. Metadata is never a suite pass. |
| B | §2 / offline reproduction | native and protected replay | 1 main, 0 #161-only, 5 #162-only | Execute all native-method acceptance fixtures, verify runtime locks, authorized publication and browser/agent parity. |
| C | §3 / physician study | qualification methodology and independent study dependency | 4 main, 0 #161-only, 3 #162-only | Existing external physician-validation programme must be separately locked, executed and reported; no completed study asserted. |
| C | §3 / shared evaluator errors | joint and paired evaluator qualification | 0 main, 0 #161-only, 6 #162-only | Qualify actual evaluator versions and assess blinded independent cases, provider bias, calibration and reference accuracy. |
| C | §3 / subgroup and leakage | protected holdout and subgroup screening | 0 main, 0 #161-only, 4 #162-only | Use independently governed linkage, unseen targets, actual exposure history, and representative site/subgroup cohorts. |
| D | §4 / representative risk | protected fixed-frame probability audit | 0 main, 0 #161-only, 6 #162-only | Integrate native governed reviewer queue and representative independently labelled clinical frame. |
| D | §4 / rare event design | exact allocation and design power | 0 main, 0 #161-only, 4 #162-only | Independently choose clinically justified margins, feasible sample sizes and realistic event/cluster assumptions. |
| D | §4 / sequential and model assisted | protected repeated looks and auxiliary prediction | 0 main, 0 #161-only, 5 #162-only | Independent statistical review, full simulation suite, prospective locks and no adaptive unregistered stopping. |
| D | §4 / bias and transport | reference-error and transport sensitivity | 0 main, 0 #161-only, 3 #162-only | Validate assumptions externally; compare against native clinical statistics and do not infer generalization from conjectured caps. |
| D | §5 / review budget and workload | selection benchmark and measured randomized trial | 0 main, 0 #161-only, 8 #162-only | Run independent physician workload study with real review time, overhead, utility and residual harms; integrate native queue/expertise/override. |
| E | §6 / family coverage | native hazard, test family and validity contracts | 6 main, 0 #161-only, 0 #162-only | Audit every runnable family end to end; complete clinician-reviewed hazard ontology and approved source-specific packs. |
| E | §6 / challenge qualification | separate construct and paired response research | 0 main, 0 #161-only, 5 #162-only | Connect exact native casepacks and source artifacts; independent reviewers and untouched clinical challenges remain required. |
| E | §7 / responsibility contracts | synthetic responsibility rehearsal | 0 main, 0 #161-only, 3 #162-only | Map to canonical safety case, approved enforced workflow, human-factors evidence and externally signed committee decisions. |
| F | §8 / version identity and retest | native retest and protected change impact | 3 main, 0 #161-only, 6 #162-only | Integrate native change triggers and dependency invalidation; execute fresh cases and compare actual savings vs full requalification. |
| F | §8 / external replication | locked external cohorts | 0 main, 0 #161-only, 3 #162-only | Actual untouched independent hospitals, versions, verified source linkage and site-specific results; no generalization yet. |
| G | §9 / shadow study | prospective protocol, journal and delayed outcomes | 2 main, 0 #161-only, 8 #162-only | Connect approved real feed, native authenticated references, monitor controls and actual outcome governance; no causal claim. |
| G | §9 / human assistance | native assisted-study path | 0 main, 9 #161-only, 0 #162-only | Reconcile #161, execute approved assisted study and validate clinical endpoints/utility and human factors. |
| G | §9 / monitor and incident delivery | native monitoring and operational pipeline | 4 main, 11 #161-only, 0 #162-only | Reconcile #161; run durable outbox, outage, restore, signed acknowledgement and real clinical continuity acceptance. |
| G | §9 / structured feeds | native FHIR readiness | 3 main, 0 #161-only, 0 #162-only | Actual consent, patient linkage, version, units/timestamps, provenance and approved feed integration; synthetic readiness is not production. |
| H | §10 / native browser and identity | institution access and native release | 6 main, 2 #161-only, 0 #162-only | Mount protected metadata route; add native write custody/role parity, security assessment, real IT pilot and localization. |
| H | §10 / agent interoperability | native scoped CLI/MCP and gateway | 5 main, 6 #161-only, 0 #162-only | Reconcile #161; no unscoped secret-dependent protected package execution; explicitly authorize approved native tool transport. |
| H | §10 / retention and release | native storage and release acceptance | 6 main, 1 #161-only, 0 #162-only | Include new metadata tables in native retention/restore, review SBOM/signing, encryption, key custody, backup and representative load. |
| H | §11 R0–R6 / scientific execution | research infrastructure; actual outcomes external | 6 main, 0 #161-only, 4 #162-only | Execute separately preregistered studies with independent review and external replication; publish negative findings and actual costs. |
| H | §13 / end-to-end software acceptance | partial native and protected fixtures | 0 main, 4 #161-only, 6 #162-only | Run complete combined offline two-candidate lifecycle acceptance; native route, agent parity, signed committee fixture, monitor incident and retest still require integrated drill. |

## Integration sequence

1. Reconcile #161 with current main and require full integration CI.
   The protected branch must not bypass or duplicate those native
   services. Preserve old behavior and independently pinned artifacts.
2. Reconcile #162 on that verified baseline. Execute every committed
   protected unit suite, the native replay registry contract tests,
   and the synthetic native handoff acceptance command. In particular,
   a successful isolated mathematical kernel test is not a full native
   module or browser acceptance run.
3. Assign one owner to canonical routing and retention integration.
   Mount the native read-only supplementary metadata adapter; design
   bounded authenticated write custody in the canonical worker and
   native access/CSRF/SSO boundary. The adapter is not mounted here.
   Include new metadata tables in the native retention/restore
   inventory, with an approved source vault outside this metadata store.
4. Compose the full issue #160 §13 offline two-candidate lifecycle
   fixture across existing native and protected interfaces. Test
   browser/CLI/agent parity, native claim ceilings, negative cases,
   interrupted jobs, monitoring/incident delivery and version retest.
5. Execute separately approved clinical validation, actual measured
   physician workload, external replication and prospective studies.
   Negative results, missing endpoints and failed qualification remain
   visible. Software completion cannot establish clinical safety.
6. Obtain independent security, clinical governance, regulatory,
   usability and hospital IT acceptance; publish permitted reproducible
   artifacts and limitations. Keep the master epic open until the
   actual exit gates have been independently evidenced or explicitly
   revised.

The next highest-value development is shared-interface integration,
not additional isolated analysis methods. No real study, release,
patient deployment or clinical authorization has been established by
this matrix.
