# Offline protected research replay workbench

Issue #160 §§2, 10, 11 R6 and 13 require an independently
reproducible research programme, not just individual analyses.
This workbench is a restricted offline coordinator over the
existing protected research analyzers. The native institutional
services remain the canonical clinical claim, evidence and
authorization system. No new clinical claim ledger, scoring
engine, web endpoint, clinical execution or deployment authority
is implemented here.

## 1. Supported computations

The closed versioned registry exposes 21 canonical analysis
methods through one exact input format. Each method delegates
to its original analyzer and preserves that analyzer's entire
result envelope. It never replaces individual scientific
calculations with a generic score. Inspect the machine-readable
method inventory:

    python -m caeval.oversight_replay_cli registry --output registry.json

The registry includes fixed and sequential audits, model-assisted
probability auditing, reference-error and transport sensitivity,
evaluator and subgroup qualification, paired evaluator comparisons,
multiple-endpoint families, common-mode evaluator panels and
paired panel contrasts, external cohort replication, randomized
workload studies, construct-qualified challenges, prospective
shadow outcome/screening/signal reports, change-impact and retest
tracking, synthetic responsibility rehearsals and fixed-reference
policy benchmarks.

Private-key paired-target reference operations and native
authenticated institution services deliberately remain outside
the portable replay registry. Never put private mapping keys,
credentials, raw patient data or restricted source text into this
workbench. The registry does not execute models, external APIs,
arbitrary Python names, commands, plugins or paths.

Every native argument retains its original meaning and validation
rules. In particular, different jobs may have different estimands,
independent units, endpoints and statistical error budgets. The
workbench does not pool these, adjust multiplicity across jobs,
assume independence or infer clinical safety from a completed
calculation. A successful replay can contain a negative,
inconclusive, sparse or assumption-dependent scientific result.

## 2. Freeze the complete programme roster

Create the following JSON specification. All fields are required:

    {
      "batch_id": "research-programme-1",
      "programme_protocol_sha256": "...",
      "runtime_basis_sha256": "...",
      "source_custody_basis_sha256": "...",
      "research_only": true,
      "jobs": [
        {
          "job_id": "fixed-primary",
          "method_id": "fixed_audit",
          "purpose_sha256": "...",
          "scope_basis_sha256": "...",
          "depends_on": []
        },
        {
          "job_id": "reference-error",
          "method_id": "reference_sensitivity",
          "purpose_sha256": "...",
          "scope_basis_sha256": "...",
          "depends_on": ["fixed-primary"]
        }
      ]
    }

Replace every ellipsis with an actual externally governed
64-character lowercase SHA-256 digest. The purpose and scope
commitments bind an independently documented research proposition,
not a verified clinical claim. The runtime basis should identify
the exact source commit, interpreter, dependency lock, platform
and relevant execution environment. The software does not
independently attest that environment. Keep the actual source
and dependency inventory in approved custody.

Dependencies define administrative replay order only: a
dependent job cannot execute until its prerequisites have
recomputed. They do not prove that the two jobs share a
cohort, endpoint, result or scientific assumptions. No result
is passed implicitly into another job, and every native
argument must be independently supplied and pinned.

    python -m caeval.oversight_replay_cli freeze --spec programme.json --output plan.json

The complete job roster is retained, including jobs without
available inputs. Unknown dependencies, self-dependencies and
cycles fail closed. Execution order is a deterministic
topological order with lexicographically ordered ready jobs.
The plan locks the exact registry digest. A registry change
requires a separately versioned compatible runtime or a new
plan; it cannot silently rewrite the old programme.

## 3. Prepare the content-addressed input inventory

The simplest input document is one row per planned job:

    [
      {
        "job_id": "fixed-primary",
        "arguments": {
          "plan": {},
          "expected_plan": "...",
          "receipt": {},
          "expected_draw": "...",
          "reviews": []
        },
        "pending_reason_sha256": null
      },
      {
        "job_id": "reference-error",
        "arguments": null,
        "pending_reason_sha256": "..."
      }
    ]

The empty objects above are illustrative only; substitute
the actual complete native audit and draw envelopes.
Use the registry's exact argument roster for each method.
Do not place local filenames in the argument values in
place of native envelopes. The workbench does not open
arbitrary paths referenced by an input object.

An unsubmitted job explicitly carries a pending reason
commitment and null arguments. A ready job has the full
argument mapping and null pending reason. Every planned job
appears exactly once, including blocked jobs. The workbench
deduplicates identical argument values by their domain-separated
canonical JSON digest:

    python -m caeval.oversight_replay_cli prepare-inputs --plan plan.json --plan-sha256 PLAN --arguments arguments.json --output inputs.json

For more advanced custody integration, object-digest computes
the commitment of one JSON object. The freeze-inputs command
accepts explicit bindings and object inventory:

    python -m caeval.oversight_replay_cli freeze-inputs --plan plan.json --plan-sha256 PLAN --bindings bindings.json --objects objects.json --output inputs.json

Each object row is sha256/value. Each binding row is job_id,
arguments (canonical argument name to object digest), and
pending_reason_sha256. Unreferenced or duplicate objects,
missing object references, incorrect digests and noncanonical
argument rosters are rejected.

The restricted exact JSON format accepts null, booleans,
bounded integers, strings, arrays and objects, not floating
point values. Directly recognizable secret keys such as
api_key, password, private_key_hex and access_token are
rejected. Revealed public-to-the-study random sampling seeds
may be present in native draw receipts; do not confuse them
with private reviewer mapping keys. This screening does not
establish de-identification or comprehensive secret removal.
All data must be independently reviewed for permitted custody.

Every printed digest must be independently retained by an
approved custodian; accepting a digest found inside a file
is not independent verification. Hashes are integrity
commitments, not digital signatures or trusted timestamps.

## 4. Replay and inspect results

    python -m caeval.oversight_replay_cli run --plan plan.json --plan-sha256 PLAN --inputs inputs.json --inputs-sha256 INPUTS --output report.json

Each job is reported as one of:

| Status | Meaning |
| --- | --- |
| recomputed | Original canonical analyzer returned and its schema/integrity were checked |
| inputs_pending | Job was declared not ready |
| dependency_not_recomputed | A declared administrative prerequisite did not recompute |
| input_or_computation_rejected | Native analyzer or exact argument validation rejected the computation |
| result_size_limit | Complete result would exceed the batch result budget |

A rejected job includes a generic reason, not a raw exception
message or clinical source text. Unexpected runtime failures
abort the replay rather than manufacture a favorable result.
Even if every job recomputes, no scientific or clinical
success is inferred. Inspect the native full result separately.

Replay a report with:

    python -m caeval.oversight_replay_cli verify-report --plan plan.json --plan-sha256 PLAN --inputs inputs.json --inputs-sha256 INPUTS --report report.json --report-sha256 REPORT

This recomputes every eligible canonical analysis and
checks the entire report, not only its envelope digest.
An internally resealed fabricated favorable report fails.
For precise reproducibility, the runtime and exact installed
source/dependency versions must also be retained independently.

## 5. Portable restricted research package

    python -m caeval.oversight_replay_cli package --plan plan.json --plan-sha256 PLAN --inputs inputs.json --inputs-sha256 INPUTS --output package.json

The package contains the exact plan, full deduplicated
argument inventory, report and their pinned digests.
It is a single bounded JSON document, not a ZIP or
executable archive. It is not suitable for publication
or unrestricted transfer. It does not carry a signature,
trusted timestamp or a verified clinical authorization.

    python -m caeval.oversight_replay_cli verify-package --package package.json --package-sha256 PACKAGE

The separately retained package digest binds all inner pins.
Every eligible analysis is independently recomputed.
A successful verification means the software reproduced the
locked results, not that any underlying assumptions or
source claims are correct.

A custodian can create a restricted metadata-only index:

    python -m caeval.oversight_replay_cli index --package package.json --package-sha256 PACKAGE --output index.json

The index omits raw native inputs and native result payloads.
It still contains opaque study IDs, purpose/scope commitments,
status and result digests and is not publication-safe.
A real public research release needs separately authorized
data minimization, anonymization and review.

## 6. Compare immutable checkpoints

After new inputs become available, create a new input receipt
and package under the same frozen plan. Retain the old package.
The workbench does not rewrite it or imply that earlier evidence
was automatically superseded.

    python -m caeval.oversight_replay_cli compare --previous old-package.json --previous-sha256 OLD --current new-package.json --current-sha256 NEW --output progress.json

Both packages are independently replayed and must bind
the same plan. Every job records unchanged, newly recomputed,
recomputed with replaced inputs, previous computation no
longer available, changed administrative status, or changed
inputs without recomputation. When both argument mappings
exist, changed argument names are listed without raw data.
Identical pinned inputs producing different verified results
are rejected rather than described as improvement.

The caller supplies chronology, which the software does not
verify. This comparison is not version-change qualification,
clinical progress, evidence renewal or a new decision authority.
Use verify-progress with the same two packages and an
independently pinned report to reproduce the comparison.

## 7. Local custody and resource limits

Use an existing, trusted, owner-only directory and owner-only
input files (POSIX mode 0700 and 0600 respectively). Windows
ACL and full directory ancestry protection must be enforced
externally. The local file layer rejects symlinks, multiply
linked inputs, special files, duplicate JSON keys, oversize
inputs and nonfinite numbers. Output publication uses a
flushed private temporary file and an exclusive hardlink in
the same directory; no existing destination is overwritten.
Filesystems without that capability fail closed. A crash or
post-publication fsync failure may require manual recovery.
Never accept a recovered file without independent digest and
replay checks.

The limits are 60 jobs, 600 unique objects, 16 MiB per canonical
object, 64 MiB total canonical input objects, 24 MiB native
result budget and 100 MiB package/file budget, plus structural
node/depth/string/integer limits. Individual native analyzers
have additional limits. This is not a production-scale resource
scheduler, and a bounded input does not imply a bounded
execution time. Run in an approved offline environment
with externally enforced resource and access controls.

The workbench cannot authenticate people, prove timestamp
custody, verify true source lineage, perform independent
clinical review, encrypt records, enforce institutional
retention or safely distribute protected clinical data.
Those responsibilities remain in the native approved
institutional workflow.

## 8. Synthetic acceptance

    python -m caeval.oversight_replay_cli rehearse --output rehearsal.json

The deterministic fixture constructs the actual protected
audit plan, census draw, independent mock reference labels
and reference-error sensitivity protocol. It executes those
native analyzers through the registry and creates two exact
packages. The acceptance checks require native report
recomputation, explicit pending and blocked jobs, replaced
inputs visible in checkpoint comparison and no clinical
authority. The fixture intentionally remains incomplete.
It is software acceptance only, not a simulated hospital
approval or independent clinical validation.

    python -m caeval.oversight_replay_cli verify-rehearsal --report rehearsal.json --report-sha256 REHEARSAL

The unit suite also checks the actual native analyzer
signatures/schema registration, source tampering, malformed
dependency graphs, secret-field screening, orphan inputs,
native rejection, incomplete runs, deterministic order,
checkpoint replacement and file safety. Full repository CI
and institutional integration acceptance remain prerequisites.
