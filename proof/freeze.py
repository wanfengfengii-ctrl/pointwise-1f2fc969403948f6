import json
from dataclasses import asdict, dataclass

from edition.revisions import RevisionStore
from proof.check import check_proof
from proof.imposition import layout_options, layout_payload, read_layout
from workbench import Problem, json_text, positive_integer


@dataclass(frozen=True)
class FrozenPlate:
    plate_id: int
    revision_id: int
    layout: dict
    proof: dict

    def slots_at(self, folio):
        return {half['cut']: half['slot'] for half in self.proof['halves'] if half['folio'] == folio}


class PlateStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS plates (
                plate_id INTEGER PRIMARY KEY,
                revision_id INTEGER NOT NULL REFERENCES revisions,
                layout TEXT NOT NULL,
                proof TEXT NOT NULL
            )
        ''')

    def freeze(self, body):
        revision_id = positive_integer(body.get('revision_id'), 'revision_id', 'bad_layout')
        revision = RevisionStore(self.db).get(revision_id)
        paper, front, back = layout_options(body)
        sheets = read_layout(revision, body, front, back)
        result = check_proof(revision.sequence, sheets, paper)
        if not result.accepted:
            raise Problem('proof_conflict', 'The folded sheet disagrees with the revision', 422,
                          [asdict(conflict) for conflict in result.conflicts])
        layout = layout_payload(revision_id, paper, front, back, sheets)
        proof = asdict(result)
        cursor = self.db.execute(
            'INSERT INTO plates (revision_id, layout, proof) VALUES (?, ?, ?)',
            (revision_id, json_text(layout), json_text(proof)),
        )
        return FrozenPlate(cursor.lastrowid, revision_id, layout, proof)

    def get(self, plate_id):
        row = self.db.execute(
            'SELECT revision_id, layout, proof FROM plates WHERE plate_id = ?', (plate_id,)
        ).fetchone()
        if row is None:
            raise Problem('unknown_plate', 'No frozen plate with this id', 404)
        return FrozenPlate(plate_id, row['revision_id'], json.loads(row['layout']), json.loads(row['proof']))
