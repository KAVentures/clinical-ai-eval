# Offline reference and paired-evaluator interface acceptance

The additional test module exercises the public offline CLI and Python
engine on the exact same synthetic audit plan, protected draw, evaluator
screening rosters and primary/adjudication records. All three scientific
outputs (single-evaluator qualification, paired comparison, reference
error sensitivity) and the original protected audit report must reproduce
exact canonical report contents and independent pins. Tipping-point
analysis is also replayed. Six settings cover census, partial sampling,
unknown labels, equal/contrasting screens, abstention and discovery-only
events. No real clinical data or external model invocation is involved.

Independent expected pins are tested separately from malformed or
re-sealed false-authority reports, wrong-method envelopes, foreign draws,
source/reviewer substitution, duplicate reviews and swapped comparison
direction. Complete evaluator rosters and explicit endpoint margins are
required. Invalid JSON, duplicate keys, nonfinite constants, exclusive
output creation and linked paths are tested at the real CLI file boundary.

The file-based CLI is not a transactional evidence store. These tests
verify its present no-overwrite and replay contracts, not safe recovery
from partial power-loss output or clinical validity. No production
behavior, preregistered physician protocol, or #188 candidate is changed.

    python -m pytest -q tests_unit/test_issue160_reference_paired_cli_parity.py
