"""Pure physical-assembly and measurement-strategy analysis.

A batch with several candidate back-mark readings can only be bound when the
operator still has a plan that works no matter which of the remaining readings
is the true one.  Measurements reveal a value for one probe; afterwards the
candidate set may shrink.  Placements are committed physically and cannot be
undone, so a placement is only safe when every still-possible reading can
finish from the new state, and the state keeps a plan that branches only on
actually observed measurement values.

The functions here are shared by the press (to decide whether a batch may be
sealed) and by the binding desk (to decide whether a placement or a
measurement is safe).
"""

from collections import defaultdict


def build_joins(slots, materials, marks):
    """Build the per-boundary join layers for one candidate reading.

    ``materials`` maps half id to an entry with ``slot`` and ``directions``.
    ``marks`` maps half id to the upright ``[entry, exit]`` pair.  The result
    has the same shape as the version-1 package ``joins`` member.
    """
    entries = {slot: defaultdict(list) for slot in slots}
    exits = {slot: [] for slot in slots}
    for half_id, material in materials.items():
        entry_mark, exit_mark = marks[half_id]
        for direction in material['directions']:
            if direction == 'upright':
                entry, leave = entry_mark, exit_mark
            else:
                entry, leave = exit_mark, entry_mark
            entries[material['slot']][entry].append((half_id, direction))
            exits[material['slot']].append(((half_id, direction), leave))
    joins = []
    for before, after in zip(slots, slots[1:]):
        pairs = []
        for left, leave in exits[before]:
            for right in entries[after].get(leave, ()):
                pairs.append([list(left), list(right)])
        joins.append(sorted(pairs))
    return joins


def fixed_map(fixed_items):
    return {slot: (half_id, direction) for slot, half_id, direction in fixed_items}


def can_extend(slots, joins, fixed):
    """Whether a complete chain through every boundary is still possible."""
    frontier = None
    for index, pairs in enumerate(joins):
        left_slot, right_slot = slots[index], slots[index + 1]
        following = set()
        for before, after in pairs:
            left, right = tuple(before), tuple(after)
            if frontier is not None and left not in frontier:
                continue
            if left_slot in fixed and fixed[left_slot] != left:
                continue
            if right_slot in fixed and fixed[right_slot] != right:
                continue
            following.add(right)
        if not following:
            return False
        frontier = following
    return bool(frontier)


def has_complete(slots, joins):
    return can_extend(slots, joins, {})


def probe_readable(slots, materials, fixed, probe):
    """A probe may be read only while its slot is empty and reachable."""
    material = materials.get(probe['half_id'])
    if material is None:
        return False
    slot = material['slot']
    if slot in fixed:
        return False
    index = slots.index(slot)
    return index == 0 or slots[index - 1] in fixed


def _placeable(slots, materials, fixed_items):
    used = {half_id for _, half_id, _ in fixed_items}
    empty = tuple(slot for slot in slots if slot not in fixed_map(fixed_items))
    for slot in empty:
        for half_id, material in materials.items():
            if half_id in used or material['slot'] != slot:
                continue
            for direction in material['directions']:
                yield fixed_items | {(slot, half_id, direction)}


def assess_strategy(slots, materials, readings, probes, fixed_items, remaining):
    """Whether a completion plan exists from ``fixed_items`` for all readings.

    ``readings`` is a sequence of objects with ``reading_id`` and ``joins``.
    ``remaining`` names the candidate readings that are still possible.
    Measurements branch adversarially over every value the remaining readings
    predict; placements must be extendable under every remaining reading.
    """
    joins_of = {reading['reading_id']: reading['joins'] for reading in readings}
    remaining = tuple(sorted(set(remaining)))
    memo = {}

    def win(items, rem):
        key = (items, rem)
        cached = memo.get(key)
        if cached is not None:
            return cached
        fixed = fixed_map(items)
        if len(fixed) == len(slots):
            result = all(can_extend(slots, joins_of[reading], fixed) for reading in rem)
            memo[key] = result
            return result
        for probe in probes:
            if not probe_readable(slots, materials, fixed, probe):
                continue
            values = {probe['values'][reading] for reading in rem}
            if len(values) <= 1:
                continue
            if all(win(items, tuple(r for r in rem if probe['values'][r] == value))
                   for value in values):
                memo[key] = True
                return True
        for candidate in _placeable(slots, materials, items):
            if not all(can_extend(slots, joins_of[reading], fixed_map(candidate))
                       for reading in rem):
                continue
            if win(candidate, rem):
                memo[key] = True
                return True
        memo[key] = False
        return False

    return win(frozenset(fixed_items), remaining)
