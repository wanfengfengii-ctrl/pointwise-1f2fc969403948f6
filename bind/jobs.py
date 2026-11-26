from dataclasses import dataclass

from bind.intake import IntakeStore
from workbench import Problem


@dataclass(frozen=True)
class BindingJob:
    job_id: str
    intake_id: int
    status: str


@dataclass(frozen=True)
class PlacementFact:
    position: int
    half_id: str
    slot: str
    direction: str


class JobStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS binding_jobs (
                job_id TEXT PRIMARY KEY,
                intake_id INTEGER NOT NULL UNIQUE REFERENCES intakes,
                status TEXT NOT NULL CHECK (status IN ('open', 'partial', 'ready', 'sealed'))
            )
        ''')
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS placements (
                job_id TEXT NOT NULL REFERENCES binding_jobs,
                position INTEGER NOT NULL,
                half_id TEXT NOT NULL UNIQUE REFERENCES received_halves,
                slot TEXT NOT NULL,
                direction TEXT NOT NULL CHECK (direction IN ('upright', 'turned')),
                PRIMARY KEY (job_id, position),
                UNIQUE (job_id, slot)
            )
        ''')

    def open_job(self, job_id, intake_id):
        existing = self.db.execute('SELECT * FROM binding_jobs WHERE job_id = ?', (job_id,)).fetchone()
        if existing is not None:
            if existing['intake_id'] != intake_id:
                raise Problem('job_conflict', 'This job is bound to a different intake', 409)
            return BindingJob(**dict(existing))
        IntakeStore(self.db).get(intake_id)
        allocated = self.db.execute('SELECT job_id FROM binding_jobs WHERE intake_id = ?', (intake_id,)).fetchone()
        if allocated is not None:
            raise Problem('intake_in_use', 'The intake already supplies a job', 409)
        self.db.execute("INSERT INTO binding_jobs VALUES (?, ?, 'open')", (job_id, intake_id))
        return self.get(job_id)

    def get(self, job_id):
        row = self.db.execute('SELECT * FROM binding_jobs WHERE job_id = ?', (job_id,)).fetchone()
        if row is None:
            raise Problem('unknown_job', 'No binding job with this id', 404)
        return BindingJob(**dict(row))

    def list_placements(self, job_id):
        rows = self.db.execute('''
            SELECT position, half_id, slot, direction
              FROM placements WHERE job_id = ? ORDER BY position
        ''', (job_id,))
        return tuple(PlacementFact(**dict(row)) for row in rows)

    def append_placement(self, job, fact, *, complete):
        self.db.execute('INSERT INTO placements VALUES (?, ?, ?, ?, ?)',
                        (job.job_id, fact.position, fact.half_id, fact.slot, fact.direction))
        status = 'ready' if complete else 'partial'
        self.db.execute('UPDATE binding_jobs SET status = ? WHERE job_id = ?', (status, job.job_id))
        return BindingJob(job.job_id, job.intake_id, status)

    def seal(self, job_id):
        updated = self.db.execute("UPDATE binding_jobs SET status = 'sealed' WHERE job_id = ? AND status = 'ready'",
                                  (job_id,)).rowcount
        if updated != 1:
            raise Problem('job_not_ready', 'This job has not reached the ready state', 409)
