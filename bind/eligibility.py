from dataclasses import dataclass


@dataclass(frozen=True)
class BindingDecision:
    allowed: bool
    complete: bool
    code: str | None = None


def can_extend(snapshot, fixed):
    slots = snapshot['slots']
    frontier = None
    for index, pairs in enumerate(snapshot['joins']):
        left_slot, right_slot = slots[index:index + 2]
        next_frontier = set()
        for before, after in pairs:
            left, right = tuple(before), tuple(after)
            if frontier is not None and left not in frontier:
                continue
            if fixed.get(left_slot, left) != left or fixed.get(right_slot, right) != right:
                continue
            next_frontier.add(right)
        if not next_frontier:
            return False
        frontier = next_frontier
    return bool(frontier)


def _assess(received, facts):
    materials = received.by_half()
    fixed = {}
    used = set()
    for fact in facts:
        if fact.half_id in used:
            return BindingDecision(False, False, 'duplicate_half')
        material = materials.get(fact.half_id)
        if material is None:
            return BindingDecision(False, False, 'unknown_half')
        if fact.direction not in material['directions']:
            return BindingDecision(False, False, 'wrong_direction')
        if fact.slot != material['slot'] or fact.slot in fixed:
            return BindingDecision(False, False, 'occupied_slot')
        used.add(fact.half_id)
        fixed[fact.slot] = (fact.half_id, fact.direction)
    if not can_extend(received.snapshot, fixed):
        return BindingDecision(False, False, 'incompatible_assembly')
    return BindingDecision(True, len(fixed) == len(received.snapshot['slots']))


def assess_next_placement(received, facts, proposed):
    return _assess(received, (*facts, proposed))


def assess_completion(received, facts):
    decision = _assess(received, facts)
    if decision.allowed and not decision.complete:
        return BindingDecision(False, False, 'incomplete_assembly')
    return decision
