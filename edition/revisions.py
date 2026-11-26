import json
from dataclasses import asdict, dataclass

from edition.pages import parse_pages
from edition.sequence import ReadingSequence, build_reading_sequence
from workbench import Problem, json_text


@dataclass(frozen=True)
class Revision:
    revision_id: int
    title: str
    sequence: ReadingSequence


class RevisionStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS revisions (
                revision_id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                pages TEXT NOT NULL
            )
        ''')

    def register(self, title, pages):
        sequence = build_reading_sequence(pages)
        cursor = self.db.execute(
            'INSERT INTO revisions (title, pages) VALUES (?, ?)',
            (title, json_text([asdict(page) for page in sequence.pages])),
        )
        return Revision(cursor.lastrowid, title, sequence)

    def get(self, revision_id):
        row = self.db.execute(
            'SELECT title, pages FROM revisions WHERE revision_id = ?', (revision_id,)
        ).fetchone()
        if row is None:
            raise Problem('unknown_revision', 'No revision with this id', 404)
        pages = parse_pages(json.loads(row['pages']))
        return Revision(revision_id, row['title'], build_reading_sequence(pages))
