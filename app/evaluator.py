from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from numbers import Number
from typing import Any


# Il benchmark confronta i dati restituiti, non il testo delle query SQL o i loro alias.
# Sono disponibili anche modalità rigorose quando i nomi delle colonne sono vincolanti.
_SUPPORTED_MODES = {
    "unordered_rows",         # Ignora l'ordine delle righe e ammette alias diversi.
    "ordered_rows",           # Rispetta l'ordine delle righe e ammette alias diversi.
    "strict_unordered_rows",  # Ignora l'ordine delle righe, ma richiede gli stessi nomi di colonna.
    "strict_ordered_rows",    # Richiede lo stesso ordine delle righe e gli stessi nomi di colonna.
}


def _numeric(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, Number):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _same_value(left: Any, right: Any, abs_tol: Decimal, rel_tol: Decimal) -> bool:
    left_num = _numeric(left)
    right_num = _numeric(right)
    if left_num is not None and right_num is not None:
        if not left_num.is_finite() or not right_num.is_finite():
            return left_num == right_num
        difference = abs(left_num - right_num)
        tolerance = max(abs_tol, rel_tol * max(abs(left_num), abs(right_num)))
        return difference <= tolerance
    if isinstance(left, (date, datetime)):
        left = left.isoformat()
    if isinstance(right, (date, datetime)):
        right = right.isoformat()
    if type(left) is bool or type(right) is bool:
        return type(left) is type(right) and left == right
    return left == right


def _same_row(
    expected_row: dict[str, Any], actual_row: dict[str, Any],
    strict_columns: bool, abs_tol: Decimal, rel_tol: Decimal,
) -> bool:
    if len(expected_row) != len(actual_row):
        return False

    expected_keys = list(expected_row)
    actual_keys = list(actual_row)
    if strict_columns and set(expected_keys) != set(actual_keys):
        return False

    # Se gli alias differiscono, confronta i valori secondo l'ordine delle colonne nella SELECT.
    # Se i nomi coincidono, usa questi ultimi per evitare dipendenze dall'ordine del dizionario.
    if set(expected_keys) == set(actual_keys):
        pairs = ((expected_row[key], actual_row[key]) for key in expected_keys)
    else:
        pairs = zip(expected_row.values(), actual_row.values())
    return all(_same_value(x, y, abs_tol, rel_tol) for x, y in pairs)


def _unordered_match(expected, actual, strict_columns, abs_tol, rel_tol):
    # L'algoritmo di matching bipartito tiene conto delle righe duplicate, a differenza degli insiemi.
    owner: list[int | None] = [None] * len(actual)

    def assign(e_index: int, visited: set[int]) -> bool:
        for a_index, actual_row in enumerate(actual):
            if a_index in visited or not _same_row(
                expected[e_index], actual_row, strict_columns, abs_tol, rel_tol
            ):
                continue
            visited.add(a_index)
            if owner[a_index] is None or assign(owner[a_index], visited):
                owner[a_index] = e_index
                return True
        return False

    return all(assign(i, set()) for i in range(len(expected)))


def evaluate_result(
    expected: list[dict[str, Any]],
    actual: list[dict[str, Any]],
    comparison_mode: str = "unordered_rows",
    *,
    absolute_tolerance: float = 1e-6,
    relative_tolerance: float = 1e-9,
) -> dict[str, Any]:
    """Compare SELECT results, tolerating harmless aliases and numeric noise.

    Returns a deterministic 0/1 goal fidelity; this is not a probabilistic
    semantic score. Values with different SELECT projection order still differ.
    """
    if comparison_mode not in _SUPPORTED_MODES:
        raise ValueError(f"Modalita' di confronto non supportata: {comparison_mode}")
    if absolute_tolerance < 0 or relative_tolerance < 0:
        raise ValueError("Le tolleranze numeriche devono essere non negative")

    strict_columns = comparison_mode.startswith("strict_")
    ordered = comparison_mode in {"ordered_rows", "strict_ordered_rows"}
    abs_tol, rel_tol = Decimal(str(absolute_tolerance)), Decimal(str(relative_tolerance))

    if len(expected) != len(actual):
        correct, reason = False, "row_count_mismatch"
    elif any(len(x) != len(y) for x, y in zip(expected, actual)) and ordered:
        correct, reason = False, "column_count_mismatch"
    elif ordered:
        correct = all(_same_row(x, y, strict_columns, abs_tol, rel_tol)
                      for x, y in zip(expected, actual))
        reason = "rows_match" if correct else "row_values_mismatch"
    else:
        correct = _unordered_match(expected, actual, strict_columns, abs_tol, rel_tol)
        reason = "rows_match" if correct else "row_values_mismatch"

    return {
        "correct": correct,
        "goal_fidelity": 1.0 if correct else 0.0,
        "expected_count": len(expected),
        "actual_count": len(actual),
        "comparison_mode": comparison_mode,
        "comparison_reason": reason,
        "expected_columns": list(expected[0]) if expected else [],
        "actual_columns": list(actual[0]) if actual else [],
    }
