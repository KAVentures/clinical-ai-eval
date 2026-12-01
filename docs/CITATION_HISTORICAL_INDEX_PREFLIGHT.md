# Historical detached index preflight

Issue #160 §§2, 8. The historical detached pair adapter now checks both
independently pinned index headers against each other. It requires the
same selected receipt roster, unchanged manifest, pre-reference lock,
handoff design and optional source-lineage commitments, and consistent
required-component status. Equal reference attachment commitments
require equal deterministic result and native member commitments.
A reused result commitment cannot point to a different attachment.

The offline CLI applies this check to the second index on its existing
directory descriptor, before opening any member in the second directory.
The first directory has already undergone full transport inspection.
The in-memory entry point applies the same preflight before checking
either member inventory. A successful preflight is not a cache: full
transport validation and native fixed-margin comparison remain required.

Synthetic adversarial tests cover both matched and protected studies,
role-bound hashes, native hashes, canonical byte counts, omitted
components, incompatible attachment/result commitments and independent
pins. No actual provider execution, reviewer authenticity, chronology,
clinical validation, population inference or deployment authorization
is established by this check.
