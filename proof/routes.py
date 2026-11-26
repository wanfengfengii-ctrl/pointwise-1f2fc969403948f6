from dataclasses import asdict

from edition.revisions import RevisionStore
from proof.freeze import PlateStore
from proof.imposition import impose_duplex, layout_options, layout_payload
from workbench import positive_integer, query_id


def handle_layout(db, body):
    revision_id = positive_integer(body.get('revision_id'), 'revision_id', 'bad_layout')
    revision = RevisionStore(db).get(revision_id)
    paper, front, back = layout_options(body)
    sheets = impose_duplex(revision, paper, front, back)
    return layout_payload(revision_id, paper, front, back, sheets)


def handle_freeze_proof(db, body):
    return asdict(PlateStore(db).freeze(body))


def handle_get_plate(db, query):
    return asdict(PlateStore(db).get(query_id(query, numeric=True)))
