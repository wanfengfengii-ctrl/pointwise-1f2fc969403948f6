from dataclasses import dataclass
from itertools import zip_longest

from proof.cutting import FoldedHalf, expand_folded_halves


@dataclass(frozen=True)
class ProofConflict:
    position: int
    code: str
    expected: tuple[str, str] | None
    actual: tuple[str, str] | None


@dataclass(frozen=True)
class ProofResult:
    accepted: bool
    read_order: tuple[tuple[str, str], ...]
    halves: tuple[FoldedHalf, ...]
    conflicts: tuple[ProofConflict, ...]


def check_proof(sequence, sheets, paper):
    halves = expand_folded_halves(sheets, paper)
    actual_read = tuple(page for half in halves for page in half.pages)
    expected_read = tuple((page.page_id, page.direction) for page in sequence.pages)
    conflicts = []
    for index, (expected, actual) in enumerate(zip_longest(expected_read, actual_read), start=1):
        if expected == actual:
            continue
        if expected is None or actual is None or expected[0] != actual[0]:
            code = 'page_order'
        else:
            code = 'reading_direction'
        conflicts.append(ProofConflict(index, code, expected, actual))
    return ProofResult(not conflicts, actual_read, halves, tuple(conflicts))
