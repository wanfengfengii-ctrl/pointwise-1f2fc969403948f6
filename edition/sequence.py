from dataclasses import dataclass

from edition.pages import Page
from workbench import Problem


@dataclass(frozen=True)
class ReadingSequence:
    pages: tuple[Page, ...]


def build_reading_sequence(pages):
    ordered = tuple(sorted(pages, key=lambda page: page.order))
    if not ordered:
        raise Problem('invalid_revision', 'Reading order is empty')
    for earlier, later in zip(ordered, ordered[1:]):
        if earlier.order == later.order:
            raise Problem('invalid_revision', f'Reading order {earlier.order} occurs twice')
    return ReadingSequence(ordered)
