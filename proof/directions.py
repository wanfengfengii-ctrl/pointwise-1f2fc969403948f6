from enum import StrEnum

from edition.pages import ReadingDirection
from workbench import Problem


class FoldDirection(StrEnum):
    LONG_EDGE = 'long-edge'
    SHORT_EDGE = 'short-edge'


CUTS = ('left', 'right')
FACES = ('front', 'back')


def to_physical_cut(fold, face, observed):
    if face not in FACES or observed not in CUTS:
        raise Problem('bad_layout', 'Unrecognized face or observed grid position')
    if fold == FoldDirection.LONG_EDGE and face == 'back':
        return 'right' if observed == 'left' else 'left'
    return observed


def resolve_read_direction(fold, face, ink_direction):
    if fold == FoldDirection.LONG_EDGE and face == 'back':
        if ink_direction == ReadingDirection.UPRIGHT:
            return ReadingDirection.TURNED
        return ReadingDirection.UPRIGHT
    return ink_direction
