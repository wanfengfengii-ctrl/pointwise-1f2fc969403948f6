"""On-site probe measurements for an ambiguous booklet.

A measurement filters the candidate readings down to those agreeing with the
observed value.  Measurement only *narrows* candidates; it never itself
authorises a placement.  Refusals leave no state behind.
"""

from dataclasses import dataclass

from assembly import assess_strategy, fixed_map, probe_readable
from bind.jobs import JobStore
from bind.intake import IntakeStore
from workbench import Problem


@dataclass(frozen=True)
class MeasurementFact:
    position: int
    half_id: str
    probe_id: str
    value: str


class MeasurementStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS measurements (
                job_id TEXT NOT NULL REFERENCES binding_jobs,
                position INTEGER NOT NULL,
                half_id TEXT NOT NULL,
                probe_id TEXT NOT NULL,
                value TEXT NOT NULL,
                PRIMARY KEY (job_id, position),
                UNIQUE (job_id, probe_id)
            )
        ''')

    def list(self, job_id):
        rows = self.db.execute('''
            SELECT position, half_id, probe_id, value FROM measurements
             WHERE job_id = ? ORDER BY position
        ''', (job_id,))
        return tuple(MeasurementFact(**dict(row)) for row in rows)

    def append(self, job_id, position, half_id, probe_id, value):
        self.db.execute('INSERT INTO measurements VALUES (?, ?, ?, ?, ?)',
                        (job_id, position, half_id, probe_id, value))
        return MeasurementFact(position, half_id, probe_id, value)


def placements_to_items(facts):
    return frozenset((fact.slot, fact.half_id, fact.direction) for fact in facts)


def remaining_readings(received, measurements):
    """Narrow the candidate readings to those agreeing with every observation."""
    remaining = [reading['reading_id'] for reading in received.readings()]
    probes = {probe['probe_id']: probe for probe in received.probes()}
    for fact in measurements:
        probe = probes.get(fact.probe_id)
        if probe is None:
            continue
        remaining = [reading for reading in remaining if probe['values'][reading] == fact.value]
    return remaining


def measure(db, job_id, half_id, probe_id, value):
    jobs = JobStore(db)
    store = MeasurementStore(db)
    job = jobs.get(job_id)
    if job.status == 'sealed':
        raise Problem('sealed_job', 'A sealed booklet cannot gain another measurement', 409)
    received = IntakeStore(db).get(job.intake_id)
    if not received.is_ambiguous:
        raise Problem('not_ambiguous', 'A determinate batch takes no measurements', 409)
    probes = {probe['probe_id']: probe for probe in received.probes()}
    probe = probes.get(probe_id)
    if probe is None or probe['half_id'] != half_id:
        raise Problem('unknown_probe', 'No such probe on the named physical cut', 422)
    slots = received.snapshot['slots']
    fixed = fixed_map(placements_to_items(jobs.list_placements(job_id)))
    if not probe_readable(slots, received.by_half(), fixed, probe):
        raise Problem('unreadable_probe', 'The probe is not currently readable', 409)
    facts = store.list(job_id)
    current = remaining_readings(received, facts)
    if value not in {probe['values'][reading] for reading in current}:
        raise Problem('contradictory_value', 'The value contradicts every remaining reading', 409)
    items = placements_to_items(jobs.list_placements(job_id))
    for outcome in {probe['values'][reading] for reading in current}:
        narrowed = [reading for reading in current if probe['values'][reading] == outcome]
        if not assess_strategy(received.snapshot['slots'], received.by_half(), received.readings(),
                               received.probes(), items, narrowed):
            raise Problem('unsafe_measurement', 'A possible reading of this probe cannot be finished', 409)
    prior = next((fact for fact in facts if fact.probe_id == probe_id), None)
    if prior is not None:
        if prior.value != value:
            raise Problem('contradictory_value', 'This probe was already read with another value', 409)
        return jobs.get(job_id), prior
    fact = store.append(job_id, len(facts) + 1, half_id, probe_id, value)
    return jobs.get(job_id), fact
