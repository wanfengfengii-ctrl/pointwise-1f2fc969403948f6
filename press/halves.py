from dataclasses import dataclass

from workbench import Problem, object_value, text


MOUNT_DIRECTIONS = ('upright', 'turned')


@dataclass(frozen=True)
class PrintedHalf:
    half_id: str
    batch_id: str
    plate_id: int
    sheet_id: str
    folio: int
    cut: str
    slot: str
    origin: str
    marks: tuple[str, str]
    directions: tuple[str, ...]

    def marks_in(self, direction):
        if direction == 'upright':
            return self.marks
        return self.marks[::-1]


def build_printed_halves(plate, batch_id, sheet_id, folio, values):
    slots = plate.slots_at(folio)
    if not slots:
        raise Problem('invalid_sheet', 'The folio does not exist on this frozen plate')
    if not isinstance(values, list) or not 1 <= len(values) <= len(slots):
        raise Problem('invalid_sheet', 'Register one or two actual cuts from the sheet')
    source = {'batch_id': batch_id, 'plate_id': plate.plate_id, 'sheet_id': sheet_id, 'folio': folio}
    halves = []
    seen_cuts = set()
    seen_ids = set()
    for value in values:
        row = object_value(value, 'invalid_sheet')
        for field, expected in source.items():
            if field in row and (type(row[field]) is not type(expected) or row[field] != expected):
                raise Problem('invalid_sheet', f'Half {field} contradicts its parent sheet')
        half_id = text(row.get('half_id'), 'half_id', 'invalid_sheet')
        cut = text(row.get('cut'), 'cut', 'invalid_sheet')
        if cut not in slots or cut in seen_cuts:
            raise Problem('invalid_sheet', 'A physical cut must exist and occur only once on its sheet')
        if 'slot' in row and row['slot'] != slots[cut]:
            raise Problem('invalid_sheet', 'Half slot contradicts its frozen cut')
        if half_id in seen_ids:
            raise Problem('duplicate_material', 'This half id occurs twice', 409)
        origin = text(row.get('origin'), 'origin', 'invalid_sheet')
        marks = row.get('marks')
        if not isinstance(marks, list) or len(marks) != 2:
            raise Problem('invalid_sheet', 'A cut needs two observed join marks')
        previous, following = [text(mark, 'mark', 'invalid_sheet') for mark in marks]
        directions = row.get('directions')
        if (not isinstance(directions, list) or not directions
                or any(direction not in MOUNT_DIRECTIONS for direction in directions)
                or len(set(directions)) != len(directions)):
            raise Problem('invalid_sheet', 'List distinct allowed mounting directions')
        ordered_directions = tuple(direction for direction in MOUNT_DIRECTIONS if direction in directions)
        halves.append(PrintedHalf(half_id, batch_id, plate.plate_id, sheet_id, folio, cut,
                                  slots[cut], origin, (previous, following), ordered_directions))
        seen_cuts.add(cut)
        seen_ids.add(half_id)
    return tuple(sorted(halves, key=lambda half: half.cut))
