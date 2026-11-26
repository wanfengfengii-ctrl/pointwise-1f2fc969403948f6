from bind.eligibility import assess_completion
from bind.intake import IntakeStore
from bind.jobs import JobStore
from bind.measurement import MeasurementStore, remaining_readings
from handoff.provenance import snapshot_provenance
from handoff.receipts import ReceiptStore
from workbench import Problem


def close_binding_job(db, job_id):
    jobs = JobStore(db)
    receipts = ReceiptStore(db)
    job = jobs.get(job_id)
    existing = receipts.find_by_job(job_id)
    if existing is not None:
        return existing
    received = IntakeStore(db).get(job.intake_id)
    facts = jobs.list_placements(job_id)
    if received.is_ambiguous:
        measurements = MeasurementStore(db).list(job_id)
        remaining = remaining_readings(received, measurements)
        decision = assess_completion(received, facts, remaining)
    else:
        measurements = None
        decision = assess_completion(received, facts)
    if not decision.allowed:
        raise Problem(decision.code, 'The actual attachments do not make a complete booklet', 409)
    provenance = snapshot_provenance(received, facts)
    jobs.seal(job_id)
    measured = (None if measurements is None else
                [{'half_id': fact.half_id, 'probe_id': fact.probe_id, 'value': fact.value}
                 for fact in measurements])
    return receipts.issue(job, received.batch_id, provenance, measured)
