from dataclasses import dataclass

from edition.pages import ReadingDirection
from proof.directions import CUTS, FACES, resolve_read_direction, to_physical_cut


@dataclass(frozen=True)
class FoldedHalf:
    folio: int
    cut: str
    slot: str
    pages: tuple[tuple[str, ReadingDirection], ...]


def expand_folded_halves(sheets, paper):
    halves = []
    for sheet in sheets:
        physical_grid = {}
        for row in sheet.faces:
            cut = to_physical_cut(paper, row.face, row.observed)
            reading = resolve_read_direction(paper, row.face, row.ink_direction)
            physical_grid[cut, row.face] = (row.page_id, reading)
        for cut in CUTS:
            slot = f'{sheet.folio}-{cut}'
            pages = tuple(physical_grid[cut, face] for face in FACES)
            halves.append(FoldedHalf(sheet.folio, cut, slot, pages))
    return tuple(halves)
