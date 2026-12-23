# Citation applicability qualification — issue #160, §6

This research workflow extends the existing citation support scorer. It does
not certify a clinical answer, qualify a model for deployment, authenticate
clinicians or prove that a source is medically correct.

## Single-response qualification

Use `python -m caeval.citation_applicability_cli`.

1. Prepare a private JSON specification with the exact response text, atomic
   citation pack, source metadata, clinical scope, four distinct declared
   reviewers and one distinct coordinator. The source metadata identifies
   source version, effective date, exclusive expiry date (or null), retrieval
   date, source text SHA-256 and provenance SHA-256.
2. Partition the entire response into ordered contiguous Unicode code-point
   spans. Map every atomic claim to an exact nonoverlapping text span. This
   ensures textual accounting, not completeness of clinical claim extraction.
3. Freeze: `freeze --spec spec.json --out plan.json`. Retain the emitted plan
   SHA-256 independently, not merely in the same folder.
4. Issue each reviewer a separate packet using `packet --plan plan.json
   --plan-pin PIN --reviewer REVIEWER --out packet.json`. Coverage reviewers
   independently assess all response segments, with whole-response context.
   Source reviewers independently assess each current cited source against
   its claim, including semantic support and eight applicability axes:
   population, indication, setting, timing, contraindications, treatment
   phase, exceptions and jurisdiction.
5. For each reviewer, collect a complete row inventory and submit with
   `submit --plan plan.json --plan-pin PIN --reviewer REVIEWER
   --packet-pin PACKET_PIN --rows rows.json --out submission.json`.
   Every review decision has a declared basis digest. Supporting or
   contradicting semantic judgments require a verbatim source span.
6. Generate a report with `report --plan plan.json --plan-pin PIN
   --submission submission.json --out report.json`. Repeat the
   submission argument for each available reviewer. Retain the report pin.
7. Replay using `verify --plan plan.json --plan-pin PIN --submission
   submission.json --report report.json --report-pin REPORT_PIN`,
   providing the exact submission roster.

A missing, superseded, expired or not-yet-effective source remains a
deterministic gap. A supporting citation does not cancel another adverse
citation. Two agreeing source reviewers are required for each semantic and
applicability judgment. Disagreement or missing review remains unresolved.
The legacy canonical atomic score is separately identified; it does not
include the new temporal or scope checks. No aggregate score is clinical
validation. A response with no mapped claims is not vacuously supported.

## Matched cohort replay

Use `python -m caeval.citation_applicability_cohort_cli`.

- `design --spec cohort.json --out design.json`: freeze two to five named
  target identities, one to 500 planned units, declared grouping, scope,
  source-policy commitment and protocol commitment before observing outputs.
- `inventory --design design.json --design-pin PIN --cells cells.json
  --out inventory.json`: freeze the complete arm/unit collection roster.
  Each available cell binds a unique response plan pin; unavailable cells
  retain a reason and basis. Missing inventory entries are refused.
- `report --design design.json --design-pin PIN --inventory inventory.json
  --inventory-pin INVENTORY_PIN --evidence evidence.json --out cohort-report.json`:
  independently replay the supplied child plans, exact submissions and
  report pins against the matched scope and target identity. Missing child
  artifacts are reported as unavailable review, not zero errors.
- `verify` takes the same arguments as report, except `--out` is replaced
  with `--report cohort-report.json --report-pin REPORT_PIN`.

The synthetic test fixtures show the complete JSON shapes. Cohort outputs
include planned cell counts, declared group counts, descriptive status
transitions, per-arm counts and replay completeness. Group membership is
not verified patient identity; no population inference, ranking, or
causal comparison is justified.

## Operational boundaries

Use approved offline custody with access control, private directories and
independently retained pins. The CLIs use bounded duplicate-rejecting JSON
reads and exclusive publication; they do not supply encryption, identity
verification, safe untrusted multi-user directory traversal or an
institutional authorization boundary. Keep raw clinical content out of
public repositories and public CI; all committed fixtures are synthetic.
Large studies must be broken into explicitly planned, nonoverlapping
research cohorts within the file and roster limits. The cohort CLI reads
its child-artifact inventory as a single bounded JSON file.

No changes to the existing shared CLI, canonical scorer, or clinical
claim maturity rules are required for this standalone experimental
increment. Run the existing full CI and the new citation applicability
test modules before integration. Actual reviewer qualification, source
provenance checks, product integration and independent clinical studies
remain separate milestones.
