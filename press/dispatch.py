from collections import defaultdict
from dataclasses import asdict, dataclass

from press.inspection import select_usable_sheets
from workbench import Problem


@dataclass(frozen=True)
class BindingPackage:
    version: int
    batch_id: str
    plate_id: int
    slots: list[str]
    materials: list[dict]
    joins: list[list[list[list[str]]]]


def _build_join_layers(slots, stock):
    entries = {slot: defaultdict(list) for slot in slots}
    exits = {slot: [] for slot in slots}
    for _, half in stock:
        for direction in half.directions:
            entry, exit_mark = half.marks_in(direction)
            choice = (half.half_id, direction)
            entries[half.slot][entry].append(choice)
            exits[half.slot].append((choice, exit_mark))

    reachable = {choice for choice, _ in exits[slots[0]]}
    joins = []
    for before, after in zip(slots, slots[1:]):
        pairs = []
        next_reachable = set()
        for left, exit_mark in exits[before]:
            for right in entries[after].get(exit_mark, ()):
                pairs.append([list(left), list(right)])
                if left in reachable:
                    next_reachable.add(right)
        joins.append(sorted(pairs))
        reachable = next_reachable
    if not reachable:
        raise Problem('no_complete_assembly', 'The usable cuts do not make a complete booklet', 409)
    return joins


def encode_package(package):
    return asdict(package)


def issue_package(batches, plates, batch_id):
    batch = batches.get(batch_id)
    if batch.package is not None:
        return batch.package
    plate = plates.get(batch.plate_id)
    stock = [(sheet, half) for sheet in select_usable_sheets(batch) for half in sheet.halves]
    slots = [half['slot'] for half in plate.proof['halves']]
    joins = _build_join_layers(slots, stock)
    materials = []
    for sheet, half in sorted(stock, key=lambda item: item[1].half_id):
        materials.append({
            'half_id': half.half_id,
            'batch_id': half.batch_id,
            'plate_id': half.plate_id,
            'sheet_id': half.sheet_id,
            'folio': half.folio,
            'cut': half.cut,
            'slot': half.slot,
            'origin': half.origin,
            'imprint': sheet.imprint,
            'directions': list(half.directions),
        })
    package = BindingPackage(1, batch_id, plate.plate_id, slots, materials, joins)
    return batches.seal(batch_id, encode_package(package))
