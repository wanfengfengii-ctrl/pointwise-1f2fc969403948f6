import json
import sqlite3
from dataclasses import asdict, dataclass

from press.halves import PrintedHalf
from press.inspection import SheetRejection, make_sheet_rejection
from press.sheets import PrintedSheet
from workbench import Problem, json_text


@dataclass(frozen=True)
class TrialBatch:
    batch_id: str
    plate_id: int
    sheets: tuple[PrintedSheet, ...]
    rejections: tuple[SheetRejection, ...]
    package: dict | None


class BatchStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS trial_batches (
                batch_id TEXT PRIMARY KEY,
                plate_id INTEGER NOT NULL REFERENCES plates,
                package TEXT
            )
        ''')
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS printed_sheets (
                sheet_id TEXT PRIMARY KEY,
                batch_id TEXT NOT NULL REFERENCES trial_batches,
                folio INTEGER NOT NULL,
                imprint TEXT NOT NULL
            )
        ''')
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS printed_halves (
                half_id TEXT PRIMARY KEY,
                sheet_id TEXT NOT NULL REFERENCES printed_sheets,
                cut TEXT NOT NULL,
                record TEXT NOT NULL,
                UNIQUE (sheet_id, cut)
            )
        ''')
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS sheet_rejections (
                sheet_id TEXT PRIMARY KEY REFERENCES printed_sheets,
                reason TEXT NOT NULL
            )
        ''')
        self.db.execute('CREATE INDEX IF NOT EXISTS sheets_by_batch ON printed_sheets(batch_id)')

    def _header(self, batch_id):
        return self.db.execute(
            'SELECT plate_id, package FROM trial_batches WHERE batch_id = ?', (batch_id,)
        ).fetchone()

    def record_sheet(self, sheet):
        header = self._header(sheet.batch_id)
        if header is not None:
            if header['plate_id'] != sheet.plate_id:
                raise Problem('plate_mismatch', 'The batch is registered to another plate', 409)
            if header['package'] is not None:
                raise Problem('sealed_batch', 'A sealed batch cannot receive another sheet', 409)
        try:
            if header is None:
                self.db.execute('INSERT INTO trial_batches (batch_id, plate_id) VALUES (?, ?)',
                                (sheet.batch_id, sheet.plate_id))
            self.db.execute('INSERT INTO printed_sheets VALUES (?, ?, ?, ?)',
                            (sheet.sheet_id, sheet.batch_id, sheet.folio, sheet.imprint))
            self.db.executemany(
                'INSERT INTO printed_halves VALUES (?, ?, ?, ?)',
                [(half.half_id, sheet.sheet_id, half.cut, json_text(asdict(half))) for half in sheet.halves],
            )
        except sqlite3.IntegrityError as error:
            raise Problem('duplicate_material', 'This paper or half is already registered', 409) from error
        return self.get(sheet.batch_id)

    def reject_sheet(self, batch_id, sheet_id, reason):
        rejection = make_sheet_rejection(self.get(batch_id), sheet_id, reason)
        self.db.execute('INSERT INTO sheet_rejections VALUES (?, ?)', (rejection.sheet_id, rejection.reason))
        return self.get(batch_id)

    def get(self, batch_id):
        header = self._header(batch_id)
        if header is None:
            raise Problem('unknown_batch', 'No trial batch with this id', 404)
        rows = self.db.execute('''
            SELECT s.sheet_id, s.folio, s.imprint, r.reason, h.record
              FROM printed_sheets AS s
              JOIN printed_halves AS h ON h.sheet_id = s.sheet_id
              LEFT JOIN sheet_rejections AS r ON r.sheet_id = s.sheet_id
             WHERE s.batch_id = ?
             ORDER BY s.sheet_id, h.cut
        ''', (batch_id,))
        by_sheet = {}
        rejections = {}
        for row in rows:
            value = json.loads(row['record'])
            value['marks'] = tuple(value['marks'])
            value['directions'] = tuple(value['directions'])
            identifier = row['sheet_id']
            if identifier not in by_sheet:
                by_sheet[identifier] = (row['folio'], row['imprint'], [])
                if row['reason'] is not None:
                    rejections[identifier] = SheetRejection(identifier, row['reason'])
            by_sheet[identifier][2].append(PrintedHalf(**value))
        sheets = tuple(PrintedSheet(sheet_id, batch_id, header['plate_id'], folio, imprint, tuple(halves))
                       for sheet_id, (folio, imprint, halves) in by_sheet.items())
        package = json.loads(header['package']) if header['package'] is not None else None
        return TrialBatch(batch_id, header['plate_id'], sheets, tuple(rejections.values()), package)

    def seal(self, batch_id, package):
        updated = self.db.execute(
            'UPDATE trial_batches SET package = ? WHERE batch_id = ? AND package IS NULL',
            (json_text(package), batch_id),
        ).rowcount
        if updated != 1:
            raise Problem('sealed_batch', 'The batch was already sealed', 409)
        return package
