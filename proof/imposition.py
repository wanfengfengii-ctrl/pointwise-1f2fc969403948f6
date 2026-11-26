from dataclasses import asdict, dataclass

from edition.pages import ReadingDirection
from proof.directions import CUTS, FACES, FoldDirection, to_physical_cut
from workbench import Problem, object_value, positive_integer, text


@dataclass(frozen=True)
class FacePlacement:
    face: str
    observed: str
    page_id: str
    ink_direction: ReadingDirection


@dataclass(frozen=True)
class ImposedSheet:
    folio: int
    faces: tuple[FacePlacement, ...]


def impose_duplex(revision, paper, front_direction, back_direction):
    pages = revision.sequence.pages
    if len(pages) % 4:
        raise Problem('bad_layout', 'Duplex layout requires four pages per folio')
    sheets = []
    for first in range(0, len(pages), 4):
        faces = []
        for face_index, face in enumerate(FACES):
            ink_direction = (front_direction, back_direction)[face_index]
            for observed in CUTS:
                cut = to_physical_cut(paper, face, observed)
                page = pages[first + 2 * CUTS.index(cut) + face_index]
                faces.append(FacePlacement(face, observed, page.page_id, ink_direction))
        sheets.append(ImposedSheet(first // 4 + 1, tuple(faces)))
    return tuple(sheets)


def layout_options(body):
    try:
        paper = FoldDirection(body.get('paper'))
        front = ReadingDirection(body.get('front_direction'))
        back = ReadingDirection(body.get('back_direction'))
    except ValueError as error:
        raise Problem('bad_layout', 'Unknown paper type or face direction') from error
    return paper, front, back


def read_layout(revision, body, front_direction, back_direction):
    entries = body.get('sheets')
    page_count = len(revision.sequence.pages)
    if page_count % 4 or not isinstance(entries, list) or len(entries) != page_count // 4:
        raise Problem('bad_layout', 'Each group of four pages needs a full sheet grid')
    by_folio = {}
    expected_grid = [(face, cut) for face in FACES for cut in CUTS]
    declared_directions = dict(zip(FACES, (front_direction, back_direction)))
    for value in entries:
        sheet = object_value(value, 'bad_layout')
        folio = positive_integer(sheet.get('folio'), 'folio', 'bad_layout')
        if folio in by_folio or folio > len(entries):
            raise Problem('bad_layout', 'Invalid or repeated folio number')
        rows = sheet.get('faces')
        if not isinstance(rows, list) or len(rows) != len(expected_grid):
            raise Problem('bad_layout', f'Folio {folio} needs exactly four grid positions')
        grid = {}
        for item in rows:
            row = object_value(item, 'bad_layout')
            face, observed = row.get('face'), row.get('observed')
            key = (face, observed)
            if key not in expected_grid or key in grid:
                raise Problem('bad_layout', f'Invalid or repeated grid position on folio {folio}')
            try:
                direction = ReadingDirection(row.get('ink_direction'))
            except ValueError as error:
                raise Problem('bad_layout', f'Unknown ink direction on folio {folio}') from error
            if direction != declared_directions[face]:
                raise Problem('bad_layout', 'Grid ink direction disagrees with the declared face direction')
            page_id = text(row.get('page_id'), 'page_id', 'bad_layout')
            grid[key] = FacePlacement(face, observed, page_id, direction)
        by_folio[folio] = ImposedSheet(folio, tuple(grid[key] for key in expected_grid))
    return tuple(by_folio[folio] for folio in sorted(by_folio))


def layout_payload(revision_id, paper, front, back, sheets):
    return {
        'revision_id': revision_id,
        'paper': paper,
        'front_direction': front,
        'back_direction': back,
        'sheets': [asdict(sheet) for sheet in sheets],
    }
