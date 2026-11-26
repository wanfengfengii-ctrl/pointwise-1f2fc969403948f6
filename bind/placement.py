"""Apply one physical attachment to a booklet."""

from dataclasses import dataclass

from bind.eligibility import assess_next_placement
from bind.intake import IntakeStore
from bind.jobs import BindingJob, JobStore, PlacementFact
from bind.measurement import MeasurementStore, remaining_readings
from workbench import Problem


@dataclass(frozen=True)
class PlacementResult:
    job: BindingJob
    placement: PlacementFact


_PLACEMENT_ERRORS = {
    'duplicate_half': 'The physical half is already attached to this booklet',
    'unknown_half': 'The physical half is not in the specified intake',
    'wrong_direction': 'The material cannot be mounted in this direction',
    'occupied_slot': 'A half is already attached at this position',
    'incompatible_assembly': 'The proposed attachment leaves no complete booklet',
}


def place_half(db, job_id, half_id, direction):
    jobs = JobStore(db)
    job = jobs.get(job_id)
    if job.status == 'sealed':
        raise Problem('sealed_job', 'The physical booklet is already sealed', 409)
    received = IntakeStore(db).get(job.intake_id)
    facts = jobs.list_placements(job_id)
    material = received.by_half().get(half_id)
    if material is None:
        raise Problem('unknown_half', _PLACEMENT_ERRORS['unknown_half'], 409)
    proposed = PlacementFact(len(facts) + 1, half_id, material['slot'], direction)
    remaining = None
    if received.is_ambiguous:
        remaining = remaining_readings(received, MeasurementStore(db).list(job_id))
    decision = assess_next_placement(received, facts, proposed, remaining)
    if not decision.allowed:
        raise Problem(decision.code, _PLACEMENT_ERRORS[decision.code], 409)
    updated = jobs.append_placement(job, proposed, complete=decision.complete)
    return PlacementResult(updated, proposed)
