from dataclasses import dataclass


@dataclass(frozen=True)
class ReceiptHalf:
    position: int
    half_id: str
    slot: str
    direction: str
    batch_id: str
    plate_id: int
    sheet_id: str
    folio: int
    cut: str
    imprint: str
    origin: str


def snapshot_provenance(received, facts):
    materials = received.by_half()
    halves = []
    for fact in facts:
        source = materials[fact.half_id]
        halves.append(ReceiptHalf(
            position=fact.position,
            half_id=fact.half_id,
            slot=fact.slot,
            direction=fact.direction,
            batch_id=source['batch_id'],
            plate_id=source['plate_id'],
            sheet_id=source['sheet_id'],
            folio=source['folio'],
            cut=source['cut'],
            imprint=source['imprint'],
            origin=source['origin'],
        ))
    return tuple(halves)
