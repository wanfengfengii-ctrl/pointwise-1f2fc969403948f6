from dataclasses import dataclass

from workbench import Problem


@dataclass(frozen=True)
class SheetRejection:
    sheet_id: str
    reason: str


def make_sheet_rejection(batch, sheet_id, reason):
    if batch.package is not None:
        raise Problem('sealed_batch', 'A sealed batch cannot reject a sheet', 409)
    if all(sheet.sheet_id != sheet_id for sheet in batch.sheets):
        raise Problem('unknown_sheet', 'No sheet with this id in the requested batch', 404)
    if any(rejection.sheet_id == sheet_id for rejection in batch.rejections):
        raise Problem('already_rejected', 'This sheet already has a rejection', 409)
    return SheetRejection(sheet_id, reason)


def select_usable_sheets(batch):
    rejected = {entry.sheet_id for entry in batch.rejections}
    return tuple(sheet for sheet in batch.sheets if sheet.sheet_id not in rejected)
