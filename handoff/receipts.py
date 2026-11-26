import json
from dataclasses import asdict, dataclass

from handoff.provenance import ReceiptHalf
from workbench import Problem, json_text


@dataclass(frozen=True)
class Receipt:
    receipt_id: int
    job_id: str
    intake_id: int
    batch_id: str
    halves: tuple[ReceiptHalf, ...]


class ReceiptStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS receipts (
                receipt_id INTEGER PRIMARY KEY,
                job_id TEXT NOT NULL UNIQUE REFERENCES binding_jobs,
                intake_id INTEGER NOT NULL REFERENCES intakes,
                batch_id TEXT NOT NULL,
                snapshot TEXT NOT NULL
            )
        ''')

    def issue(self, job, batch_id, halves):
        snapshot = json_text([asdict(half) for half in halves])
        cursor = self.db.execute('''
            INSERT INTO receipts (job_id, intake_id, batch_id, snapshot) VALUES (?, ?, ?, ?)
        ''', (job.job_id, job.intake_id, batch_id, snapshot))
        return Receipt(cursor.lastrowid, job.job_id, job.intake_id, batch_id, halves)

    @staticmethod
    def _decode(row):
        halves = tuple(ReceiptHalf(**item) for item in json.loads(row['snapshot']))
        return Receipt(row['receipt_id'], row['job_id'], row['intake_id'], row['batch_id'], halves)

    def get(self, receipt_id):
        row = self.db.execute('SELECT * FROM receipts WHERE receipt_id = ?', (receipt_id,)).fetchone()
        if row is None:
            raise Problem('unknown_receipt', 'No receipt with this id', 404)
        return self._decode(row)

    def find_by_job(self, job_id):
        row = self.db.execute('SELECT * FROM receipts WHERE job_id = ?', (job_id,)).fetchone()
        return None if row is None else self._decode(row)
