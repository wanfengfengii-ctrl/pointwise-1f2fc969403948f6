from dataclasses import dataclass

from press.halves import PrintedHalf, build_printed_halves
from workbench import positive_integer, text


@dataclass(frozen=True)
class PrintedSheet:
    sheet_id: str
    batch_id: str
    plate_id: int
    folio: int
    imprint: str
    halves: tuple[PrintedHalf, ...]


def build_printed_sheet(plate, body):
    batch_id = text(body.get('batch_id'), 'batch_id', 'invalid_sheet')
    sheet_id = text(body.get('sheet_id'), 'sheet_id', 'invalid_sheet')
    folio = positive_integer(body.get('folio'), 'folio', 'invalid_sheet')
    imprint = text(body.get('imprint'), 'imprint', 'invalid_sheet')
    halves = build_printed_halves(plate, batch_id, sheet_id, folio, body.get('halves'))
    return PrintedSheet(sheet_id, batch_id, plate.plate_id, folio, imprint, halves)
