"""Seal a batch into the immutable binding package.

A batch that carries registered back-mark readings becomes a version-2
ambiguous package: it keeps the physical materials plus every candidate
reading's join layers and the measurable probes.  A batch without such a
registration keeps the original version-1 package.
"""

from assembly import assess_strategy, build_joins, has_complete
from press.backmarks import BackmarkStore
from press.inspection import select_usable_sheets
from workbench import Problem


def _slots(plate):
    return [half['slot'] for half in plate.proof['halves']]


def _materials(stock):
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
    return materials


def _stock_by_half(stock):
    return {half.half_id: {'slot': half.slot, 'directions': list(half.directions)} for _, half in stock}


def _check_ambiguous_scope(stock):
    sheets_per_folio = {}
    for sheet, _half in stock:
        sheets_per_folio.setdefault(sheet.folio, set()).add(sheet.sheet_id)
    if (not 1 <= len(sheets_per_folio) <= 2
            or any(len(ids) > 2 for ids in sheets_per_folio.values())):
        raise Problem('ambiguous_scope', 'An ambiguous batch takes one or two folios with at most two '
                                         'usable sheets each', 409)


def issue_package(batches, plates, batch_id):
    batch = batches.get(batch_id)
    if batch.package is not None:
        return batch.package
    plate = plates.get(batch.plate_id)
    slots = _slots(plate)
    stock = [(sheet, half) for sheet in select_usable_sheets(batch) for half in sheet.halves]
    materials = _materials(stock)
    usable = {entry['half_id'] for entry in materials}
    backmarks = BackmarkStore(batches.db).get(batch_id)
    if backmarks is None:
        joins = build_joins(slots, _stock_by_half(stock),
                            {half.half_id: half.marks for _, half in stock})
        if not has_complete(slots, joins):
            raise Problem('no_complete_assembly', 'The usable cuts do not make a complete booklet', 409)
        package = {'version': 1, 'batch_id': batch_id, 'plate_id': plate.plate_id,
                   'slots': slots, 'materials': materials, 'joins': joins}
        return batches.seal(batch_id, package)

    readings = []
    for reading in backmarks['readings']:
        if not usable.issubset(reading['marks']):
            raise Problem('uncovered_cut', 'A candidate reading does not cover the usable stock', 409)
        marks = {half_id: tuple(reading['marks'][half_id]) for half_id in usable}
        readings.append({'reading_id': reading['reading_id'],
                         'joins': build_joins(slots, _stock_by_half(stock), marks)})
    probes = [probe for probe in backmarks['probes'] if probe['half_id'] in usable]
    _check_ambiguous_scope(stock)
    if not assess_strategy(slots, _stock_by_half(stock), readings, probes, frozenset(),
                           [reading['reading_id'] for reading in readings]):
        raise Problem('incomplete_assembly', 'No measurement plan can finish under every reading', 409)
    package = {'version': 2, 'batch_id': batch_id, 'plate_id': plate.plate_id,
               'slots': slots, 'materials': materials, 'readings': readings, 'probes': probes}
    return batches.seal(batch_id, package)
