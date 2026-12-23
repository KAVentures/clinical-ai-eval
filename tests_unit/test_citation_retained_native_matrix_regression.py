"""Regression for tuple-keyed native matrix reconciliation.

The 2026-12-01 Python 3.11 run exposed an internal tuple-keyed Counter
being sent through canonical JSON. The public receipt remains canonical
JSON; only the private integer matrix comparison uses tuple keys.
"""
from collections import Counter

import pytest

from caeval import citation_retained_detached_native_revision_comparison as compare
from caeval import citation_retained_detached_revision_bounds as bounds


def rectangular(counts):
    return Counter({cell: counts.get(cell, 0) for cell in bounds.PAIRS})


def test_sparse_and_rectangular_matrices_with_zero_cells_are_equal():
    sparse = Counter({("adverse", "unknown"): 2})
    compare._same_matrix(sparse, rectangular(sparse), "matrix mismatch")


def test_matrix_order_does_not_change_integer_equality():
    dense = rectangular({("adverse", "adverse"): 3, ("unknown", "nonadverse"): 2})
    compare._same_matrix(dense, Counter(dict(reversed(list(dense.items())))), "matrix mismatch")


def test_matrix_equality_checks_all_cells_not_just_row_and_column_margins():
    left = rectangular({("adverse", "adverse"): 1, ("unknown", "unknown"): 1})
    right = rectangular({("adverse", "unknown"): 1, ("unknown", "adverse"): 1})
    with pytest.raises(ValueError, match="matrix mismatch"):
        compare._same_matrix(left, right, "matrix mismatch")


def test_matrix_counter_unknown_coordinate_is_refused():
    with pytest.raises(ValueError, match="coordinate roster"):
        compare._same_matrix(Counter({("other", "other"): 0}), Counter(), "matrix mismatch")


@pytest.mark.parametrize("bad", [True, 1.0, False, 0.0])
def test_internal_matrix_equality_requires_exact_integer_cells(bad):
    cell = ("unknown", "unknown")
    with pytest.raises(ValueError, match="matrix mismatch"):
        compare._same_matrix(Counter({cell: bad}), Counter({cell: int(bad)}), "matrix mismatch")
