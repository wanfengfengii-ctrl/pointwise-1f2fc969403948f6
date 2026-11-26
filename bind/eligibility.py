"""Decide whether a physical placement keeps a booklet finishable.

A version-1 (determinate) package keeps the original single-chain rule.  A
version-2 (ambiguous) package must keep a measurement strategy alive: after
the placement, under *every* still-possible reading there must be a plan that
only branches on actually observed readings.
"""

from dataclasses import dataclass

from assembly import assess_strategy, can_extend


@dataclass(frozen=True)
class BindingDecision:
    allowed: bool
    complete: bool
    code: str | None = None


def _collect(received, facts):
    """Structural validation shared by both package versions."""
    materials = received.by_half()
    items = []
    used = set()
    for fact in facts:
        if fact.half_id in used:
            return 'duplicate_half', None
        material = materials.get(fact.half_id)
        if material is None:
            return 'unknown_half', None
        if fact.direction not in material['directions']:
            return 'wrong_direction', None
        if fact.slot != material['slot']:
            return 'occupied_slot', None
        used.add(fact.half_id)
        items.append((fact.slot, fact.half_id, fact.direction))
    if len({slot for slot, _, _ in items}) != len(items):
        return 'occupied_slot', None
    return None, items


def _fixed(items):
    return {slot: (half_id, direction) for slot, half_id, direction in items}


def _v1_decision(received, items):
    fixed = _fixed(items)
    if not can_extend(received.snapshot['slots'], received.snapshot['joins'], fixed):
        return BindingDecision(False, False, 'incompatible_assembly')
    return BindingDecision(True, len(fixed) == len(received.snapshot['slots']))


def _v2_join_map(received):
    return [(reading['reading_id'], reading['joins']) for reading in received.readings()]


def _v2_extendable(received, items, remaining):
    slots = received.snapshot['slots']
    fixed = _fixed(items)
    joins = dict(_v2_join_map(received))
    return all(can_extend(slots, joins[reading], fixed) for reading in remaining)


def assess_next_placement(received, facts, proposed, remaining=None):
    code, items = _collect(received, (*facts, proposed))
    if code is not None:
        return BindingDecision(False, False, code)
    if not received.is_ambiguous:
        return _v1_decision(received, items)
    remaining = tuple(remaining if remaining is not None else
                      [reading['reading_id'] for reading in received.readings()])
    if not _v2_extendable(received, items, remaining):
        return BindingDecision(False, False, 'incompatible_assembly')
    if not assess_strategy(received.snapshot['slots'], received.by_half(),
                           received.readings(), received.probes(), frozenset(items), remaining):
        return BindingDecision(False, False, 'incompatible_assembly')
    return BindingDecision(True, len(items) == len(received.snapshot['slots']))


def assess_completion(received, facts, remaining=None):
    code, items = _collect(received, facts)
    if code is not None:
        return BindingDecision(False, False, code)
    if not received.is_ambiguous:
        decision = _v1_decision(received, items)
        if decision.allowed and not decision.complete:
            return BindingDecision(False, False, 'incomplete_assembly')
        return decision
    slots = received.snapshot['slots']
    if len(items) != len(slots):
        return BindingDecision(False, False, 'incomplete_assembly')
    remaining = tuple(remaining if remaining is not None else
                      [reading['reading_id'] for reading in received.readings()])
    if not _v2_extendable(received, items, remaining):
        return BindingDecision(False, False, 'incompatible_assembly')
    return BindingDecision(True, True)
