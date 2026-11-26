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
    measurements: tuple[dict, ...] | None = None

    def payload(self):
        value = {
            'receipt_id': self.receipt_id,
            'job_id': self.job_id,
            'intake_id': self.intake_id,
            'batch_id': self.batch_id,
            'halves': [asdict(half) for half in self.halves],
        }
        if self.measurements is not None:
            value['measurements'] = [dict(item) for item in self.measurements]
        return value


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
                snapshot TEXT NOT NULL,
                measurements TEXT
            )
        ''')
        columns = {row['name'] for row in self.db.execute('PRAGMA table_info(receipts)')}
        if 'measurements' not in columns:
            self.db.execute('ALTER TABLE receipts ADD COLUMN measurements TEXT')

    def issue(self, job, batch_id, halves, measurements=None):
        snapshot = json_text([asdict(half) for half in halves])
        stored = None if measurements is None else json_text([dict(item) for item in measurements])
        cursor = self.db.execute('''
            INSERT INTO receipts (job_id, intake_id, batch_id, snapshot, measurements)
            VALUES (?, ?, ?, ?, ?)
        ''', (job.job_id, job.intake_id, batch_id, snapshot, stored))
        return Receipt(cursor.lastrowid, job.job_id, job.intake_id, batch_id, halves,
                       None if measurements is None else tuple(dict(item) for item in measurements))

    @staticmethod
    def _decode(row):
        halves = tuple(ReceiptHalf(**item) for item in json.loads(row['snapshot']))
        measurements = (None if row['measurements'] is None
                        else tuple(json.loads(row['measurements'])))
        return Receipt(row['receipt_id'], row['job_id'], row['intake_id'], row['batch_id'],
                       halves, measurements)

    def get(self, receipt_id):
        row = self.db.execute('SELECT * FROM receipts WHERE receipt_id = ?', (receipt_id,)).fetchone()
        if row is None:
            raise Problem('unknown_receipt', 'No receipt with this id', 404)
        return self._decode(row)

    def find_by_job(self, job_id):
        row = self.db.execute('SELECT * FROM receipts WHERE job_id = ?', (job_id,)).fetchone()
        return None if row is None else self._decode(row)
